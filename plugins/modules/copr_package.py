#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: copr_package
short_description: Register SCM packages in COPR, trigger builds, and watch build progress
description:
  - Registers or updates an SCM package in a COPR project with
    C(srpm_build_method=make_srpm), C(subdirectory=packages/<package>), and
    C(webhook_rebuild=true).
  - Optionally triggers a build (C(state=built) or C(state=watched)) and polls
    build and chroot statuses, failing fast if any chroot enters C(failed).
  - Supports check mode with before/after diffs.
options:
  owner:
    description: COPR owner / FAS username.
    type: str
    required: true
  project:
    description: COPR project name.
    type: str
    required: true
  package:
    description: Package name in COPR and under C(packages/<package>).
    type: str
    required: true
  clone_url:
    description: Git repository clone URL for SCM registration/updates.
    type: str
    required: false
    default: ""
  subdir:
    description: Repository subdirectory containing the spec (defaults to C(packages/<package>)).
    type: str
    required: false
    default: ""
  spec:
    description: Spec file name relative to C(subdir) (defaults to C(<package>.spec)).
    type: str
    required: false
    default: ""
  committish:
    description: Optional Git branch, tag, or commit hash.
    type: str
    required: false
    default: ""
  scm_type:
    description: SCM type for COPR SCM source.
    type: str
    required: false
    default: git
  srpm_build_method:
    description: COPR SRPM build method.
    type: str
    required: false
    default: make_srpm
  webhook_rebuild:
    description: Enable automatic webhook rebuilds.
    type: bool
    required: false
    default: true
  state:
    description: Desired package state (C(present), C(built), or C(watched)).
    type: str
    choices:
      - present
      - built
      - watched
    required: false
    default: present
  watch:
    description: Wait for triggered build to finish and fail fast on chroot failure.
    type: bool
    required: false
    default: false
  interval:
    description: Polling interval in seconds when watching builds.
    type: int
    required: false
    default: 90
  config_file:
    description: Path to COPR client config file (defaults to C(~/.config/copr)).
    type: path
    required: false
    default: ""
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Register SCM package in COPR
  syncopated.rpmbuilder.copr_package:
    owner: myuser
    project: my-packages
    package: ripgrep
    clone_url: https://github.com/myuser/fedora-packages.git

- name: Trigger build and watch until completion
  syncopated.rpmbuilder.copr_package:
    owner: myuser
    project: my-packages
    package: ripgrep
    state: built
    watch: true
    interval: 90
"""

RETURN = r"""
changed:
  description: Whether the package was created/updated or a build was triggered.
  type: bool
  returned: always
package_id:
  description: COPR package ID if known.
  type: int
  returned: always
build_ids:
  description: List of triggered/watched build IDs.
  type: list
  elements: int
  returned: always
build_status:
  description: Final build status (C(none), C(planned), C(submitted), or COPR state).
  type: str
  returned: always
chroot_results:
  description: Mapping of build ID string to per-chroot state dict.
  type: dict
  returned: always
diff:
  description: Before/after package configuration mapping.
  type: dict
  returned: always
"""

import time
from typing import Any, Callable

from ansible.module_utils.basic import AnsibleModule

try:
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils import copr_api
except ImportError:  # pragma: no cover - local pytest / direct execution
    from plugins.module_utils import copr_api

_WATCH_INFLIGHT = copr_api.INFLIGHT_STATES | {"waiting"}


def _build_source_dict(params: dict[str, Any], package: str) -> dict[str, Any]:
    subdir = params.get("subdir") or f"packages/{package}"
    source_dict: dict[str, Any] = {
        "clone_url": params.get("clone_url") or "",
        "subdirectory": subdir,
        "spec": params.get("spec") or f"{package}.spec",
        "source_build_method": params.get("srpm_build_method") or "make_srpm",
        "scm_type": params.get("scm_type") or "git",
    }
    committish = params.get("committish") or ""
    if committish:
        source_dict["committish"] = committish
    return source_dict


def _existing_source_value(existing_src: dict[str, Any], key: str) -> Any:
    if key == "source_build_method" and key not in existing_src:
        return existing_src.get("srpm_build_method")
    return existing_src.get(key)


def _package_needs_update(
    existing: dict[str, Any] | None,
    source_dict: dict[str, Any],
    webhook_rebuild: bool,
) -> bool:
    if existing is None:
        return True
    if existing.get("source_type") != "scm":
        return True
    if bool(existing.get("webhook_rebuild")) != bool(webhook_rebuild):
        return True
    existing_src = copr_api.sanitize_copr_record(existing.get("source_dict") or {})
    return any(_existing_source_value(existing_src, k) != v for k, v in source_dict.items())


def _extract_id(obj: Any) -> int | None:
    if obj is None:
        return None
    if isinstance(obj, dict):
        val = obj.get("id")
    else:
        val = getattr(obj, "id", None)
    return int(val) if val is not None else None


def watch_builds(
    client: Any,
    build_ids: list[int],
    interval: int = 90,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[str, dict[str, dict[str, str]]]:
    """Poll COPR build and chroot states until finished, failing fast on chroot failure."""
    chroot_results: dict[str, dict[str, str]] = {}
    final_states: dict[int, str] = {}

    while True:
        any_busy = False
        for bid in build_ids:
            build_info = copr_api.sanitize_copr_record(client.build_proxy.get(bid))
            bstate = str(build_info.get("state", "")).lower()
            final_states[bid] = bstate

            chroots = [
                copr_api.sanitize_copr_record(c)
                for c in client.build_chroot_proxy.get_list(build_id=bid)
            ]
            ch_map: dict[str, str] = {}
            for ch in chroots:
                cname = str(ch.get("name", ""))
                cstate = str(ch.get("state", "")).lower()
                ch_map[cname] = cstate
                if cstate == "failed":
                    chroot_results[str(bid)] = ch_map
                    raise copr_api.CoprApiError(
                        f"Fail fast: build {bid} chroot '{cname}' failed"
                    )
            chroot_results[str(bid)] = ch_map
            if bstate in _WATCH_INFLIGHT:
                any_busy = True

        if not any_busy:
            break
        sleep_fn(interval)

    failed_builds = [bid for bid, st in final_states.items() if st != "succeeded"]
    if failed_builds:
        failed_map = {bid: final_states[bid] for bid in failed_builds}
        raise copr_api.CoprApiError(
            f"COPR build(s) did not succeed: {failed_map}"
        )
    return "succeeded", chroot_results


def run_module(
    module: AnsibleModule,
    client: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    params = module.params
    owner = params["owner"]
    project = params["project"]
    package = params["package"]
    clone_url = params.get("clone_url") or ""
    webhook_rebuild = bool(params.get("webhook_rebuild", True))
    state = params.get("state", "present")
    should_build = state in ("built", "watched")
    should_watch = bool(params.get("watch", False)) or state == "watched"
    interval = int(params.get("interval", 90))
    config_file = params.get("config_file") or None

    copr_client = client if client is not None else copr_api.create_copr_client(config_file)
    existing = copr_api.get_package_safe(copr_client, owner, project, package)
    source_dict = _build_source_dict(params, package)

    sync_requested = bool(clone_url) or state == "present"
    if sync_requested and existing is None and not clone_url:
        raise ValueError("clone_url is required when registering a new COPR package")

    pkg_changed = (
        _package_needs_update(existing, source_dict, webhook_rebuild)
        if sync_requested
        else False
    )

    pkg_res: dict[str, Any] | None = None
    if pkg_changed and not module.check_mode:
        api_source_dict = {**source_dict, "webhook_rebuild": webhook_rebuild}
        if existing is None:
            pkg_res = copr_api.sanitize_copr_record(
                copr_client.package_proxy.add(
                    ownername=owner,
                    projectname=project,
                    packagename=package,
                    source_type="scm",
                    source_dict=api_source_dict,
                )
            )
        else:
            pkg_res = copr_api.sanitize_copr_record(
                copr_client.package_proxy.edit(
                    ownername=owner,
                    projectname=project,
                    packagename=package,
                    source_type="scm",
                    source_dict=api_source_dict,
                )
            )

    package_id = _extract_id(pkg_res) or _extract_id(existing)
    build_ids: list[int] = []
    build_status = "none"
    chroot_results: dict[str, dict[str, str]] = {}

    if should_build:
        if module.check_mode:
            build_status = "planned"
        else:
            build_obj = copr_client.package_proxy.build(
                ownername=owner,
                projectname=project,
                packagename=package,
            )
            bid = _extract_id(build_obj)
            if bid is not None:
                build_ids.append(bid)
            if should_watch and build_ids:
                build_status, chroot_results = watch_builds(
                    copr_client,
                    build_ids,
                    interval=interval,
                    sleep_fn=sleep_fn,
                )
            else:
                build_status = "submitted"

    after_cfg = (
        {"source_type": "scm", "source_dict": source_dict, "webhook_rebuild": webhook_rebuild}
        if sync_requested
        else (existing or {})
    )
    return {
        "changed": bool(pkg_changed or should_build),
        "package_id": package_id,
        "build_ids": build_ids,
        "build_status": build_status,
        "chroot_results": chroot_results,
        "diff": {"before": existing or {}, "after": after_cfg},
    }


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "owner": {"type": "str", "required": True},
            "project": {"type": "str", "required": True},
            "package": {"type": "str", "required": True},
            "clone_url": {"type": "str", "required": False, "default": ""},
            "subdir": {"type": "str", "required": False, "default": ""},
            "spec": {"type": "str", "required": False, "default": ""},
            "committish": {"type": "str", "required": False, "default": ""},
            "scm_type": {"type": "str", "required": False, "default": "git"},
            "srpm_build_method": {"type": "str", "required": False, "default": "make_srpm"},
            "webhook_rebuild": {"type": "bool", "required": False, "default": True},
            "state": {
                "type": "str",
                "required": False,
                "default": "present",
                "choices": ["present", "built", "watched"],
            },
            "watch": {"type": "bool", "required": False, "default": False},
            "interval": {"type": "int", "required": False, "default": 90},
            "config_file": {"type": "path", "required": False, "default": ""},
        },
        supports_check_mode=True,
    )
    try:
        result = run_module(module)
    except Exception as exc:  # noqa: BLE001
        module.fail_json(msg=str(exc))
        return
    module.exit_json(**result)


if __name__ == "__main__":
    main()
