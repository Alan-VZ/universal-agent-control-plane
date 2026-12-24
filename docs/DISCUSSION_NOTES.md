# universal-agent-control-plane — conversation and handoff notes

## Read this first

This is a summary of the UACP discussion from the original Codex conversation
"Assess Agent Playpen feedback". It is not a verbatim transcript, an authoritative
security specification, or additional authorization. Verify live repository and
Copilot worktree state before continuing; the original checkout contains
unrelated accumulated changes that must be preserved.

## Current work

Finish the Windows Authority deployment/acceptance work before starting a rewrite
or a new project. Copilot implements bounded changes; Codex independently reviews
the actual diffs and evidence. Avoid repeated proposal approvals once the scope
is settled. Distinguish concrete blockers from optional improvements.

Generated approval, publication, and execution remain disabled. Do not merge into
main, dispatch workflows, provision accounts/services, change machine permissions,
enable privileges, or publish changes without applicable user authorization.
Fixture success is not native deployment acceptance.

## Latest verified remote milestone

- Repository: Alan-VZ/universal-agent-control-plane.
- Review branch: review/lifecycle-authority-containment.
- PR 4 merged the acceptance harness corrections; resulting commit:
  97764ff2d16b403a3a06a85334f331d47af9f549.
- PR 5 merged diagnostic reporting; resulting commit:
  eb8d4b8bf06dbb44f671efc5f5afbbd63e3e2499.
- Ordinary CI run 50716928069 passed on that exact resulting commit.
- Diagnostic native run 50718756214 tested eb8d4b8 and failed. Fixtures:
  353 passed. P01 installation, pinned source, and preflight evidence passed.
  Later setup failed; overall acceptance remained false. Cleanup passed.
- The approved production-source pin at this milestone remains
  a4f46bc29f070c8271165d7f34a2ffd2d617cd94. The historical baseline is
  45e7d67ccd60909dc8bac25924b90845fb152c86. These are distinct from the
  tested checkout SHA.

Native diagnostic evidence established that the coordinator opened the Authority
process with 0x61000, modified its DACL with the intended query-only grants, read
back the result, and closed the handle. Opening the Authority primary token with
0x60008 failed with Windows error 5. No token handle was acquired. Coordinator
SeDebugPrivilege was already enabled. Token owner/DACL observations were
unavailable, so do not invent the precise denied ACE. Process and token security
are separate boundaries.

Evidence retained by Copilot is under native-ci-50718756214 in its session files.
Evidence artifact: 17404071164; final index: 17403856793; fixtures: 17403602308.
No unchanged rerun or speculative privilege enablement is the next step.

## Implementation now authorized locally; completion not yet reviewed

The user approved a service-owned startup correction. Copilot's implementation
was still pending at the latest conversation handoff. Obtain the resulting diff
and tests before assuming it exists or works.

Agreed behavior:

- Run setup in the dedicated Authority host after protected deployment and actual
  service-identity verification, before named-pipe listeners start.
- Operate on the host's own process and primary token only. No arbitrary target,
  runtime permission-changing endpoint, privilege enablement, or SYSTEM fallback.
- Derive fixed recipients from existing protected AuthorityConfig validator,
  submitter, and reviewer SID fields for identity-verifying callers. Validate and
  deduplicate. No new configuration field is authorized. Reject unsupported
  privileged recipients; do not grant unconfigured identities.
- Add only process query-limited access 0x1000 and TOKEN_QUERY 0x8. Preserve
  unrelated owner/group/DACL information, avoid duplicate ACE growth, read back
  independently, and refuse listener startup when verification fails.
- Keep intended descriptors separate from observed snapshots. Preserve the
  original error, unavailable diagnostics, retention errors, and handle outcomes.
- Remove coordinator-side process/token DACL mutation from this path; coordinator
  observations must not perform the old mutation again.
- Preserve completed P01 evidence and report later setup failures separately.
  Keep overall acceptance false when setup fails and downstream assertions blocked.
- Retain positive query and negative broad-access tests, restart/idempotence,
  unrelated-ACE preservation, denied self-access, and finalization regressions.

This changes production src. The old source pin must not silently become HEAD.
Review the production diff first; later publication must establish an exact
production commit, then update all workflow/harness/validator/test pins to that
reviewed revision without a self-pinning loop. Publication and dispatch remain
separate steps. Pin-dependent checks can be explicitly pending during local work.

## Where the work lives

Original checkout:
C:\Users\alanv\OneDrive\VSC Programs\universal-agent-control-plane

Copilot's previously reviewed isolated checkout:
C:\Users\alanv\.copilot\session-state\b41abbfc-5472-46fb-8e71-335709861b3e\files\harness-correction

Do not assume the original checkout matches the review branch. Confirm the
current branch, HEAD, working diff, and applicable AGENTS.md before reviewing.
Do not stage unrelated editor settings, Pages work, local runtime data, or notes.

## Related documents and future ideas

- [Umbilical integration contract](UACP_UMBILICAL.md): independent consumers.
- [Component lifecycle design](UACP_COMPONENT_LIFECYCLE.md): internal enforcement.
- [Windows acceptance](UACP_WINDOWS_ACCEPTANCE.md) and
  [Actions testing](GITHUB_ACTIONS_TESTING.md): exact evidence and limitations.
- [Remote execution brainstorm](REMOTE_EXECUTION_BRAINSTORM.md): future
  credential audit, reusable testing add-on, local-model/remote-worker ideas,
  and video context. These remain future work.
- Rattle/Rust interest is parked. Finish current UACP work before experiments.
- The separate video-content-agent-interface project has its own discussion
  notes and dedicated Codex chat. Do not start its implementation as part of UACP.

The original mixed conversation remains available; creating this handoff does
not copy its entire history or remove it.

## 2026-12-21 nightly handoff: native pipe denial after descriptor observation

- Review branch: `review/lifecycle-authority-containment`.
- PR #8 merged at:
  `8c3733fb84cf358bbbe81687b63dfe1b53829b60`.
- Approved production source:
  `182d6539279abed6a308f982837dccc115d741f5`.
- Ordinary CI `50975432029`: all six matrix jobs passed.
- Native run `50976349864`: ran once and failed; fixtures reported 399 passed.
- The credentialed consumer launched as the expected standard SID, but its
  submission `CreateFile` failed with error 5 at `stage=connect`,
  `request_sent=False`.
- The live submission-pipe DACL observed on the Authority-owned first-instance
  server handle exactly matched the intended service/consumer/other submitter
  ACEs. Each consumer ACE was `0x100003`.
- The label-only `LABEL_SECURITY_INFORMATION` query returned no mandatory-label
  ACE and recorded `unavailable`. A high/restrictive label is not established;
  do not infer one from the high-integrity service process.
- The decoded server path is
  `\\.\pipe\UACP.Authority.Submission.v1`; the client and server use the same
  shared production constant. No path, channel, requested-mask, or DACL mismatch
  is supported by retained evidence.
- Diagnostic retention succeeded. Cleanup reported no process, service,
  resource, or general errors.
- Native acceptance remains false and generated operations remain disabled.

No concrete production correction is justified by the current evidence. The
bounded next step is a native client-open matrix for desired access `0`, `0x1`,
`0x2`, `0x100000`, and `0x100003`, sending no request bytes, paired with one
Authority-side `GetNamedPipeClientProcessId` observation on the existing server
handle for any successful connection. The client PID query belongs to the
Authority-owned `CreateNamedPipe` handle. It therefore requires a small
diagnostic production `src/` change and pin update, followed by a new separately
authorized native run; it does not require a permission, label, identity,
privilege, route, or access-mask change.

Latest authorization is exhausted. Do not rerun or dispatch automatically.

Evidence is retained in:
`C:\Users\alanv\OneDrive\VSC Programs\universal-agent-control-plane-review`.
Start with:

- `NATIVE-RUN-50976349864.md`
- `native-run-50976349864.log`
- `retained-evidence/native-run-50976349864`
- `NATIVE-RUN-50976349864-PIPE-DENIAL-ANALYSIS.md`

Preserve the original `main` checkout's unrelated dirty state, the active
launcher/pipe-observation worktrees, and all prior retained evidence. No
implementation, merge, push, workflow dispatch, credential launch,
permission/label/privilege change, MCP update, Playpen change, or deletion is
part of this handoff.
