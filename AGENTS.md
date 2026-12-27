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
- run the applicable diagram checks after modifying diagram HTML

Do not report an implementation task as complete while directly related documentation is
stale.
