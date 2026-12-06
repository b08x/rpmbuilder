#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: copr_prune_builds
short_description: Prune older COPR builds while retaining newest finished and all in-flight builds
description:
  - Lists builds for a COPR project via C(copr.v3) (newest-first).
  - Keeps the newest C(keep_per_package) finished builds per package plus all
    in-flight builds (C(running), C(starting), C(pending), C(importing)).
  - Deletes older builds unless running in check mode, where C(would_delete)
    lists the build IDs that would be removed.
options:
  owner:
    description: COPR owner / FAS username.
    type: str
    required: true
  project:
    description: COPR project name.
    type: str
    required: true
  keep_per_package:
    description: Number of newest finished builds to keep per package.
    type: int
    required: false
    default: 1
  config_file:
    description: Path to COPR client config file (defaults to C(~/.config/copr)).
    type: path
    required: false
    default: ""
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Prune old COPR builds keeping newest finished build per package
  syncopated.rpmbuilder.copr_prune_builds:
    owner: myuser
    project: my-packages
    keep_per_package: 1
"""

RETURN = r"""
changed:
  description: Whether any builds were deleted (or would be deleted in check mode).
  type: bool
  returned: always
deleted_build_ids:
  description: List of build IDs deleted during execution.
  type: list
  elements: int
  returned: always
would_delete:
  description: List of build IDs targeted for deletion (populated in check mode and normal mode).
  type: list
  elements: int
  returned: always
kept_build_ids:
  description: List of finished build IDs retained.
  type: list
  elements: int
  returned: always
inflight_build_ids:
  description: List of in-flight build IDs retained.
  type: list
  elements: int
  returned: always
diff:
  description: Before/after build count summary.
  type: dict
  returned: always
"""

from typing import Any

from ansible.module_utils.basic import AnsibleModule

try:
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils import copr_api
except ImportError:  # pragma: no cover - local pytest / direct execution
    from plugins.module_utils import copr_api


def run_module(module: AnsibleModule, client: Any | None = None) -> dict[str, Any]:
    owner = module.params["owner"]
    project = module.params["project"]
    keep_per_package = int(module.params.get("keep_per_package", 1))
    config_file = module.params.get("config_file") or None

    if keep_per_package < 0:
        raise ValueError("keep_per_package must be >= 0")

    copr_client = client if client is not None else copr_api.create_copr_client(config_file)
    raw_builds = copr_client.build_proxy.get_list(ownername=owner, projectname=project)
    builds = [dict(b) for b in raw_builds]
    plan = copr_api.plan_prune_builds(builds, keep_per_package=keep_per_package)

    would_delete = list(plan["deleted_build_ids"])
    deleted_ids: list[int] = []
    failed_deletes: list[dict[str, Any]] = []

    if not module.check_mode:
        for build_id in would_delete:
            try:
                copr_client.build_proxy.delete(build_id)
                deleted_ids.append(build_id)
            except Exception as exc:  # noqa: BLE001
                failed_deletes.append({"id": build_id, "error": str(exc)})

    result: dict[str, Any] = {
        "changed": plan["changed"] if module.check_mode else bool(deleted_ids),
        "deleted_build_ids": deleted_ids,
        "would_delete": would_delete,
        "kept_build_ids": plan["kept_build_ids"],
        "inflight_build_ids": plan["inflight_build_ids"],
        "diff": plan["diff"],
    }
    if failed_deletes:
        result["failed_deletes"] = failed_deletes
    return result


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "owner": {"type": "str", "required": True},
            "project": {"type": "str", "required": True},
            "keep_per_package": {"type": "int", "required": False, "default": 1},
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
