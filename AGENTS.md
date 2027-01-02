# Repository Agent Instructions

Resolve the project root, approved tools and activity paths before work.
For UACP development follow docs/ENVIRONMENT.md and run
`.\.venv\Scripts\python.exe -I -B scripts/project.py check` on Windows
or `./.venv/bin/python -I -B scripts/project.py check` on POSIX.
Stop and log mismatches. Never fall back to PATH Python or user installs.
Other projects follow their own approved environment declarations.

Local work only. Follow [the mandatory workflow](docs/WORKFLOW.md).
Move approved ideas from To-do to Plan before implementation. Record progress,
failed attempts, blockers and handoffs immediately. Archive verified work in
docs/COMPLETED.md and retain its evidence. Stage and test locally before every
commit. Install the repository hook on fresh clones. Never bypass a failed check.

Read [the development plan](docs/DEVELOPMENT_PLAN.md) before editing. Claim one
open ID and append evidence in the same change. Run
`.\.venv\Scripts\python.exe -I -B scripts/project.py plan --base origin/main` before submission. Keep [enhancements](docs/UACP-TODO.md)
for after release except for documented quick wins. Never start a paid reviewer.

## Bounded work and cost control

- Use verified free or subscription-included capacity for authorized work.
  Stop the affected tool before an overage or when coverage is uncertain.
  Resume only after verifying renewed capacity and current task authorization.
  Never auto-purchase, top up, switch to a paid fallback or retry to probe quota.
- Default budget is $0 beyond the existing subscription across all agents.
  Use local tools or verified included capacity. Stop before any uncertain
  overage, automatic review, runner charge or separately billed API request.
  A token count or a time limit alone cannot guarantee zero additional cost.
- Before editing, locate the controlling plan and record its path and revision.
  Map each requirement to a check. Flag missing plans or deviations to the owner.
  Keep originals and record superseding decisions. Never silently drop a plan.
- For every change, inspect README, changelog, security policy, setup, diagrams,
  commands, configuration, tool schemas, registry instructions, runbooks and
  handoff. Search for old names, versions, paths and defaults. Record changed
  files and why each remaining category is unaffected. Check links, examples
  and behavior against the candidate. Report untested claims explicitly.
- Publish code and documentation together. Verify remote commit and document
  hashes. Distinguish local, pushed, merged, installed and tested revisions.
- Before working, define one outcome, a success check and a stopping point.
  Record the task owner, attempts, reviews and spending allowance in the handoff.
  All agents and sessions share these counts. Check prior work before resuming.
- Do not start paid tools, cloud agents or automated reviews without explicit
  authorization covering that activity and a finite limit. An API key is not consent.
  Respect stricter limits. If cost cannot be bounded within the allowance, stop.
- Batch changes. Run focused checks first, then one ordinary CI submission.
  Allow at most one initial review and one follow-up limited to verified fixes.
  Never request another review just because a commit, pin or comment changed.
- Use a shared spending ceiling and UTC deadline. Prefer provider-reported cost,
  then priced tokens or credits with known rates. Reserve the worst-case cost
  before each paid action. Stop when usage is unknown or the next action could
  exceed the allowance. Time alone cannot authorize spending.
- Set a 15-minute checkpoint by default for active agent work. Stop at the
  checkpoint unless the owner set a different deadline. Stop sooner if a retry
  would repeat the same action without new evidence. Do not reset counts
  by delegating, changing branches, restarting or renaming the task. No automatic
  paid retries. Require separate authorization for each native acceptance run.
- Take small, useful finishing touches while already in the area. First log
  the parent and return point, promote the existing ID or plan a new one,
  then verify and resume. Stay within scope, time and $0 extra cost.
- Record unrelated findings in the backlog. If a new safety issue blocks release,
  hold the release. Do not expand the task to fix it without authorization.
- On success or any limit, stop. Report the revision, checks, outstanding risks,
  attempts and known cost (or unknown). Preserve work. Only the owner can extend
  the scope or allowance explicitly. Do not ask again within an existing allowance.

See [Agent cost controls](docs/AGENT_COST_CONTROLS.md).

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

## Repository ownership and workspace housekeeping

One primary checkout per developer. Use the original universal-agent-control-plane
folder for normal work. The GitHub default branch is the public baseline.
A feature freeze is in effect during consolidation. Preserve existing features
and connections. Allow small finishing touches under the workflow. Defer new capabilities until the owner lifts the freeze.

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
- run the applicable diagram checks after modifying diagram HTML

Do not report an implementation task as complete while directly related documentation is
stale.
