# Repository Agent Instructions

## Task-owned temporary cleanup

- Task work must not recursively clean a broad temp root or unrelated UACP folders.
- Delete only an explicit, reviewed list of task-owned paths. Record every full
  path, disposition, and deletion/error result.
- Before deletion, preserve required evidence in one documented review location.
- Never delete or force removal of evidence tied to an active process or of
  access-denied nested state.
- Do not change ownership or ACLs to make cleanup possible.
- Successful local test runs remove only their own diagnostic directory after
  result capture.
- Failed local runs retain one bounded diagnostic directory and manifest.
- Ordinary CI retains its diagnostic directory until the existing artifact-upload
  step; the runner cleanup remains responsible after upload.
- Native acceptance retains and cleans run-owned services, accounts, roots, and
  evidence according to the explicit native lifecycle. Never infer native cleanup
  from a fixture temp directory.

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
