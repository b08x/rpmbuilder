#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: copr_project
short_description: Create or update a COPR project with discovered Fedora and EPEL chroots
description:
  - Discovers the 3 latest stable Fedora chroots, C(fedora-rawhide), and the
    latest EPEL chroot per target architecture using C(copr.v3).
  - Creates the COPR project if absent or updates chroots and project options
    (C(follow_fedora_branching), C(fedora_review), C(appstream), C(auto_prune),
    C(enable_net)).
  - Supports check mode with structured before/after diffs.
options:
  owner:
    description: COPR owner / FAS username.
    type: str
    required: true
  project:
    description: COPR project name.
    type: str
    required: true
  arches:
    description: Target architectures for chroot discovery.
    type: list
    elements: str
    required: false
    default:
      - x86_64
  options:
    description: Project boolean/scalar options passed to COPR project add/edit.
    type: dict
    required: false
    default:
      follow_fedora_branching: true
      fedora_review: true
      appstream: false
      auto_prune: true
      enable_net: true
  config_file:
    description: Path to COPR client config file (defaults to C(~/.config/copr)).
    type: path
    required: false
    default: ""
  state:
    description: Desired project state.
    type: str
    choices:
      - present
    required: false
    default: present
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Create or update COPR project with x86_64 chroots
  syncopated.rpmbuilder.copr_project:
    owner: myuser
    project: my-packages
    arches:
      - x86_64
    config_file: ~/.config/copr
"""

RETURN = r"""
changed:
  description: Whether the COPR project was created or modified (or would be in check mode).
  type: bool
  returned: always
chroots:
  description: Resulting sorted list of enabled chroots.
  type: list
  elements: str
  returned: always
created:
  description: Whether the project was newly created.
  type: bool
  returned: always
modified:
  description: Whether an existing project was modified.
  type: bool
  returned: always
diff:
  description: Before/after state mapping for diff mode.
  type: dict
  returned: always
"""

from typing import Any

from ansible.module_utils.basic import AnsibleModule

try:
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils import copr_api
except ImportError:  # pragma: no cover - local pytest / direct execution
    from plugins.module_utils import copr_api

DEFAULT_PROJECT_OPTIONS: dict[str, Any] = {
    "follow_fedora_branching": True,
    "fedora_review": True,
    "appstream": False,
    "auto_prune": True,
    "enable_net": True,
}


def run_module(module: AnsibleModule, client: Any | None = None) -> dict[str, Any]:
    owner = module.params["owner"]
    project = module.params["project"]
    arches = module.params["arches"] or ["x86_64"]
    raw_options = module.params.get("options")
    options = dict(DEFAULT_PROJECT_OPTIONS)
    if isinstance(raw_options, dict):
        options.update(raw_options)
    config_file = module.params.get("config_file") or None

    copr_client = client if client is not None else copr_api.create_copr_client(config_file)
    chroots = copr_api.discover_chroots(copr_client, arches=arches)
    plan = copr_api.plan_project_changes(
        copr_client,
        owner=owner,
        project=project,
        chroots=chroots,
        options=options,
    )

    if not module.check_mode:
        if plan["created"]:
            copr_client.project_proxy.add(
                ownername=owner,
                projectname=project,
                chroots=plan["chroots"],
                unlisted_on_hp=False,
                **options,
            )
        elif plan["modified"]:
            copr_client.project_proxy.edit(
                ownername=owner,
                projectname=project,
                chroots=plan["chroots"],
                **options,
            )

    return {
        "changed": plan["changed"],
        "chroots": plan["chroots"],
        "created": plan["created"],
        "modified": plan["modified"],
        "diff": plan["diff"],
    }


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "owner": {"type": "str", "required": True},
            "project": {"type": "str", "required": True},
            "arches": {
                "type": "list",
                "elements": "str",
                "required": False,
                "default": ["x86_64"],
            },
            "options": {
                "type": "dict",
                "required": False,
                "default": dict(DEFAULT_PROJECT_OPTIONS),
            },
            "config_file": {"type": "path", "required": False, "default": ""},
            "state": {
                "type": "str",
                "required": False,
                "default": "present",
                "choices": ["present"],
            },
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
