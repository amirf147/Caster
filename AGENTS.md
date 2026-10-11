<!-- SPDX-License-Identifier: LGPL-2.1 -->
# Caster Workspace Rules & Execution Invariants

## 1. Runtime & Environment Stack
- Python Version: Strictly target Python 3.10 via `py -3.10`. Do not use `py -3.14` or unpinned `python`.
- User Content Path: Always export the local user content directory prior to executing scripts or imports:
  `$env:PYTHONPATH = "$env:LOCALAPPDATA\caster;$PWD"`
- Dragonfly Engine Mocking: Headless test executions must mock Dragonfly engine components or import from `castervoice.lib.ctrl.mgr.rule_manager` without invoking active Dragon speech APIs.

## 2. Test Execution
- Unit Test Runner: Execute pytest through the pinned Python 3.10 binary with explicit module paths:
  `py -3.10 -m pytest tests/lib/ctrl/mgr/test_plugin_manager.py tests/test_taskbar_hud_decoupled.py`
- Avoid Shell Globbing: Do not pass wildcards (`tests/test_*.py`) directly to pytest from PowerShell. Specify directories or explicit file lists.

## 3. Git Remotes & Upstream Safety
- Strict Read-Only Upstream: Remote `upstream` is strictly read-only (`git fetch upstream`).
- Push URL Safety: Remote `upstream` push URL must remain set to `FORBIDDEN_DO_NOT_PUSH`.
- Fork Target: Local branches, commits, and pushes must strictly target `origin`.
