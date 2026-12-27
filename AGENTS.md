# Repository Agent Instructions

## Repository ownership and workspace housekeeping

One primary checkout per developer. Use the original universal-agent-control-plane
folder for normal work. The GitHub default branch is the public baseline.
A feature freeze is in effect during consolidation. Preserve existing features
and connections. Defer new capabilities until the owner lifts the freeze.

### Before editing

- Verify the repository root, origin, branch, upstream, HEAD, dirty files and
  worktrees. Confirm the intended PR base and name the agent responsible.
- Prefer a branch in the primary checkout. Do not create permanent copies.
  Only isolate concurrent edits or protect existing work when necessary.
  Register temporary worktrees outside the projects folder with owner, purpose,
  path, base SHA, destination and removal condition. One writer per branch.
- Before switching or consolidating, inventory tracked, untracked and ignored
  work, local-only commits, launch settings, credentials, registry, interpreters
  and data roots. Never print secrets or put machine settings or databases in Git.
- Preserve a verified recovery point for source and local files. Back up live
  SQLite databases with a consistent snapshot and verify restoration separately.
  Never overwrite one database with another or assume matching names mean matching data.

### Shared-resource handshake

Use one private resource register per project, outside Git and the paths being retired.
Record a stable resource ID, canonical path or endpoint, aliases, accountable owner,
each client or agent, access mode, purpose, revision, last confirmation (UTC),
review date, replacement and recovery reference. Never record secrets. Protect
the register itself. Use one coordinator to serialize changes to it.

1. **Request and acknowledge.** Before use, the consumer names the resource and
   requested access. The owner checks dependencies and records agreement.
   Allow multiple readers and one named editor for a file or branch. Use the
   application's transaction rules for live stores. Never bypass access controls.
2. **Change and verify.** Mark the resource pending migration and pause new claims.
   Check settings, links, running jobs, scheduled clients, services and offline users.
   Preserve a tested rollback. Keep the old path working while each consumer verifies
   its replacement, including restart and data access when applicable.
3. **Release.** Each consumer acknowledges release with time and evidence. Record
   handoffs to a successor before the previous owner signs off. Timeouts, silence,
   missing agents, expired reviews and an idle process list never imply release.
4. **Retire.** Zero claims means unshared, not disposable. The owner separately
   confirms no local need, unresolved changes, dependencies or retention obligations.
   Recheck immediately before removal. Unknown ownership or a new claim blocks removal.
   Obtain approval for user data and installed paths. Record the exact disposition,
   time, responsible party and recovery location. Preserve a retirement record.

These are coordination rules, not automatic locks or a deletion service.

### Integration and release checks

- Record each feature and connection with its source revision, disposition,
  target revision and test evidence. Require a reason for omissions. Preserve
  proposals and user assets. Use assets/ for new project artwork.
- Compare tool names, schemas, profiles, skills, provider configuration and data
  locations before and after. Exercise startup, discovery, representative tool
  calls and restart persistence with disposable data. Record unavailable checks.
- Test the combined candidate on Windows and Ubuntu. Keep native deployment gated
  separately. Do not enable generated operations, change live MCP settings,
  move user data or merge to the default branch without authorization.
- Distinguish committed, pushed, merged, released and installed. Verify each
  claimed milestone against its actual SHA. A green branch is not a release.
  Check the public README, images, release metadata and installed version.
- Retire task-owned temporary worktrees only after verifying incorporation or
  recovery, local data, active references and ownership. Never force cleanup.
  Record outstanding paths, reasons, owner and removal conditions in the handoff.

KISS. Leave the workspace cleaner than you found it.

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
