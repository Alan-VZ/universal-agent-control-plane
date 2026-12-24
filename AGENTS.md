# Repository Agent Instructions

## Documentation synchronization

Every implementation change must update all directly affected documentation in the same
change. Documentation is part of the definition of done.

Before completing a change:

- update `README.md` when capabilities, setup, commands, endpoints, configuration, or
  repository structure change
- update architecture diagrams when components, data flow, transports, integrations,
  persistence, or trust boundaries change
- update configuration examples when entry points, environment variables, paths, or
  dependencies change
- remove stale claims about planned or implemented behavior
- validate documentation examples against the working implementation
- after modifying `docs/universal-agent-control-plane.html` or `docs/universal-agent-control-plane.svg`, run `python -m pytest tests/test_diagrams.py -q`

Do not report an implementation task as complete while directly related documentation is
stale. If documentation cannot be updated or validated in this change because tooling,
source files, or the runtime environment is missing, stop and report the specific stale
documents and blocker instead of guessing or marking the task complete.

## Temporary files and cleanup

- Before creating temporary files, choose a task-owned directory and its cleanup
  method. Use automatic resource-management helpers where practical.
- Keep generated scratch files outside tracked source directories. Do not create
  temporary working copies without a defined purpose and disposal point.
- Clean up task-owned temporary files after successful work, including on early
  returns and exceptions when the files are not needed for diagnosis.
- On failure, preserve the minimum useful diagnostic evidence in one documented
  location. Remove redundant copies after verifying the retained evidence.
- Tests must clean up their own resources. Configure pytest temporary-output retention
  to keep at most the one most recent failed run
  (`tmp_path_retention_policy = "failed"` and `tmp_path_retention_count = 1`);
  do not rely on manual cleanup or operating-system cleanup as the primary method.
- Never delete shared temporary roots, unrelated project outputs, active worktrees,
  runtime databases, or user files as part of routine cleanup.
- Before recursive deletion, verify the resolved absolute path is within the
  task-owned directory. Do not follow links outside it.
- Do not change permissions or ownership merely to force cleanup.
- At completion, report any retained temporary artifacts, their paths, why they
  remain, and when they can be removed.
