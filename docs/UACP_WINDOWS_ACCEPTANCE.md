# Disposable Windows deployment acceptance

> Historical and isolated runner commands below assume their specified interpreter.
> For local development follow the [project launcher](ENVIRONMENT.md).
> Keep permission-changing tests on authorized disposable runners.

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

## Status

Windows deployment remains unaccepted. The [PR 21 run](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/52055943371)
at 1c525ee recorded 4 passes, 3 failures and 43 blocked. P05-consumer timed
out and Authority exit was unconfirmed. Track next steps in the
[development plan](DEVELOPMENT_PLAN.md).

The earlier PR 18 [run
51606000403](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51606000403)
recorded 7 passes, 3 failures and 40 blocked assertions. P05-reviewer exceeded
the response deadline and Authority shutdown was unconfirmed. PR #18's reader
path was never reached. See the [handoff](PROJECT_HANDOFF.md).

See the [original proposal](UACP_WINDOWS_ACCEPTANCE_PROPOSAL.md) and the [verification checklist](VERIFICATION.md).

## Earlier checkpoints

[Run 51472473599](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51472473599)
passed 41 checks, including P06. N03 challenge replay failed when the controlled
observer reopened its trace. Eight checks were blocked. The precise reason for
the denial remains unknown.

The test Authority now creates one exclusive new trace file before installing
hooks, serializes writes and flushes each line for live gate readers. After
the stop attempt the coordinator retains `controlled-trace.jsonl`, the observed
file descriptor in `controlled-trace-acl.json` and a PID-bound
`controlled-trace-status.json` receipt. A missing or failed receipt prevents
acceptance. Trace bytes, the descriptor and the receipt are collected through
independent guarded operations, so a failed copy does not suppress the
descriptor read. If any required trace artifact is incomplete, cleanup retains
the run-owned scratch root and records its full trace/status paths and retained
disposition. The descriptor describes the file at collection time only. This
change still needs native validation.

An earlier attempt,
[run 51226502985](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51226502985),
failed while waiting for the initial consumer response; cleanup did not complete.
It did confirm configured-client pipe access and the intended pipe permission
readback. The cause of the missing response remains unestablished. The earlier
run histories below are historical, not the latest acceptance result.

An optional P05 Authority stage diagnostic is now available for a separately
authorized future `windows-acceptance` dispatch. It defaults off. When
explicitly selected using `initial_submission_diagnostic: true`, the harness
starts the production Authority host with `--diagnose-initial-submission` and
captures payload-free stage events for the submission, reviewer and Validator
channels. The legacy option and artifact names remain unchanged. Capture ends
after the P05 reviewer probe, or earlier during failure finalization if that
probe is not reached. The option cannot be combined with the four-case
reproduction. Existing repository, review-branch, exact reviewed SHA, fixture,
and runner-provisioning authorization gates still apply; this option does not
authorize or start a run.

The core evidence contains `initial-submission-before-stop.jsonl`,
`initial-submission-after-stop.jsonl`, and
`initial-submission-diagnostic-status.json` when retention succeeds. The
snapshots contain bounded progress events for all three channels, sanitized
exception types and numeric Windows error codes, and shutdown thread locations,
not request payloads or credentials. Missing files, unconfirmed channels,
missing terminal or capture-stop records, dropped events, marker errors, and
truncated shutdown snapshots are reported as incomplete. An incomplete
after-stop record or missing pre-stop snapshot fails the acceptance evidence
checks. A pre-stop snapshot may
legitimately lack shutdown and terminal records. If the after-stop snapshot
cannot be retained, the run-owned state root is retained as incomplete cleanup
to preserve the source evidence, while unrelated resources may be removed.
Events are asynchronous:
missing events do not prove a stage was not reached, and diagnostic scheduling
overhead can affect timing even though the timeouts are unchanged. This
instrumentation has not established a response fix or a native acceptance
result.

The correction under review does not merely extend the trace. Production
overlapped-I/O cancellation no longer performs a blocking
`GetOverlappedResult(..., True)` after a deadline. Pending native buffers,
events, `OVERLAPPED` structures and pipe handles remain owned until cancellation
completion is observed. Per-request SQLite failures are sanitized protocol
refusals rather than listener-wide failures, and rolled-back submissions remove
their owned inventory. First-instance pipe recreation waits for confirmed handle
retirement within a bounded interval. These corrections require ordinary CI
and a separately authorized native acceptance run; diagnostic evidence alone
does not prove them.

Acceptance infrastructure was published at
`48726bbd10df81208e2a2aee7e4c4f45a82881ca`, passed
[ordinary CI 50513517850](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50513517850),
and has since received multiple separately authorized disposable native runs.
**The following runs are historical.** The journal/finalization correction described
below was published at `5300ccdfa27e210df5814b9f96360969a2095688`, but
[ordinary CI 50527639543](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50527639543)
failed all three Windows jobs. The child-module correction and ACL diagnostics
were then published at `78297caa5a5e3f67b524e16079e8ef1e6a595e2e`;
[ordinary CI 50532282966](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50532282966)
resolved the module-loading failures but failed the permission comparison under
both PowerShell runtimes. The filesystem-lifecycle diagnostic extension below was
then tested in later ordinary CI and native runs. Native acceptance remains
blocked; no additional native workflow run is authorized.
Local tests
validate the harness contract and production fixtures, not separate-account
security, launcher privileges, protected roots or cross-account authentication.
The proposal and its feasibility review remain the design record in the original
working directory; this operational guide is not another proposal.

The tested commit and the follow-up described in the historical sections are distinct. The published
commit tested here is `9b35b975b3c24a1296474cd086dab2026ec3aa2c`; local changes
after it have not been tested in hosted CI.
Generated approval, publication and execution remain disabled even if this
external acceptance workflow eventually passes. Pages, AppContainer, real
SkillSpector scans, provider credentials and LM Studio connections are excluded.

## Earlier native run: fixed-ancestor preflight failure

[Run 50588730880](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50588730880)
tested the exact commit `9b35b975b3c24a1296474cd086dab2026ec3aa2c`. The remote
branch was confirmed at that SHA before dispatch.

| Evidence | Observed result |
| --- | --- |
| Runner | Windows Server 2025, image `20261213.340.1`; Python 3.12.10; PowerShell 7 executable path recorded, full version not captured |
| Fixture job | 288 passed, zero failed/errors/skips; fixture evidence only |
| First native failure | `P01-install`; configuration publication/protection completed, then configuration preflight failed with `Protected path has an unauthorized owner` |
| Failure localization | `load_config()` checks the configuration and its parents before `verify_deployment()`. The first rejected parent is `C:\`: `C:\ProgramData` is SYSTEM-owned, then `C:\` is TrustedInstaller-owned. The error omitted the path; this location is cross-referenced from source order and the retained owner/DACL snapshot. |
| Later fixed ancestor | `verify_deployment()` also checks `C:\Program Files`, whose snapshot shows TrustedInstaller ownership and a direct Full-Control ACE. It was not reached during this failed preflight. |
| Mandatory observations | 1 failed (`P01-install`), 46 blocked (25 production, 12 token-probe, 9 controlled-native), 3 passed cleanup checks |
| Production checkpoint | Not passed; the final index was ineligible and generated operations remained disabled |
| Cleanup | No errors; both services, all five temporary accounts and all four roots absent; no processes remained |
| Writer diagnostics | No `Write-UacpJson` refusal occurred, so the destination/directory/SID/mask/flags refusal diagnostic was not emitted |

Uploaded evidence:

- [Fixture results, artifact
  17351150610](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50588730880/artifacts/17351150610),
  SHA-256 `0616b8f4aa7007c53765407370ac2a46ad414598de44374d0839b169813ce91f`
- [Core evidence, artifact
  17350629081](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50588730880/artifacts/17350629081),
  SHA-256 `8105c6be805595bd2e2dee5d850246b65d09dd847d59788682352931d5c404cb`
- [Final index, artifact
  17350987204](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50588730880/artifacts/17350987204),
  SHA-256 `bb4b9c6e7be431df1b548dfc06a98ef0d36503fa7fc38129261550204d1b722b`

The configuration owner and protected DACL, plus the direct and `OICIIO`
StateRoot Authority grants, are present in the deployment snapshot. This supports
that the earlier publication-order correction worked in the coordinator; the
failure is a separate Windows-ancestor preflight issue, not a writer refusal.
The final index remains ineligible and explicitly keeps generated operations
disabled. The local exact-path policy correction below has synthetic regression
coverage only; no later native run or hosted CI has tested it.

## Local fixed-ancestor policy validation: not deployment evidence

The following checks ran in the isolated worktree based on
`9b35b975b3c24a1296474cd086dab2026ec3aa2c` before publication; these local
checks do not establish hosted CI or native acceptance.

| Check | Result |
| --- | --- |
| `python -m pytest tests\test_authority_windows.py` | 56 passed |
| `python -m pytest tests\test_authority.py tests\test_authority_windows.py` | 97 passed |
| Established focused selection (`test_authority.py`, `test_authority_windows.py`, `test_component_lifecycle.py`, `test_diagrams.py`, `test_acceptance_assertions.py`) | 217 passed, 51 skipped, 40 failed, 1 teardown error |
| Ruff on changed Python files | Passed |
| Python AST syntax checks and `git diff --check` | Passed |

All 40 failures were in the unchanged PowerShell acceptance test file. The
captured first failure shows the writer refusing a temporary parent with an
inherited local-user mutation grant; this is a local ACL limitation, not a
failure in the new Python ancestor-policy tests. One teardown error reported
missing retained evidence after those failures. In this earlier focused run,
Windows PowerShell 5.1 was available but PowerShell 7 was not discovered on
`PATH`, so the PowerShell selection covered only 5.1. Independent review
subsequently verified the bundled PowerShell 7.7.0 runtime. The focused pytest
runs also emitted the already-observed temporary-tree cleanup warning
(`WinError 5`). These results do not relax any native gate.

### Independent two-runtime local review

Independent review separately reported 97 Authority/Windows tests passed. Its
established focused suite, with both PowerShell runtimes available, recorded
228 passed, 80 failed, zero skipped and zero teardown errors. All 80 failures
were in the unchanged PowerShell acceptance module. The retained
`uacp-fixed-ancestor-focused-review.xml` report records 308 cases and these
outcomes; its SHA-256 is
`d850b056d4e9e9b6bc7621c349ebb6f9300bf55246de1871a9090b22a6dc29fa`.
The retained PowerShell records include refusals of inherited mutation grants
on temporary test parents, alongside owner-setting permission prerequisites.
Neither observation justifies relaxing the writer's checks.

### Subsequent standalone PowerShell 7.6.6 selection

The standalone PowerShell MSI was then installed and verified at
`C:\Program Files\PowerShell\7\pwsh.exe`; `PSVersionTable` reported version
`7.6.6`, edition `Core`, and the running process path was
`C:\Program Files\PowerShell\7\pwsh.exe`. The test process resolved `pwsh` to
that exact executable by prepending its directory to `PATH`. Windows PowerShell
5.1 was not selected in this run.

```powershell
$env:PATH = 'C:\Program Files\PowerShell\7;' + $env:PATH
$env:PYTHONPATH = (Resolve-Path .\src).Path
python -m pytest --collect-only -q tests\windows_acceptance\test_acceptance_assertions.py -k pwsh
python -m pytest -q tests\windows_acceptance\test_acceptance_assertions.py -k pwsh
```

Collection selected 51 tests. The standalone 7.6.6 run had 11 passes and 40
failures. The output confirms child processes used the 7.6.6 executable. The
first and multiple later failures report the writer refusing temporary
directories with an inherited local-user mutation grant; other failures include
dependent evidence-retention assertions after child failures. This is a local
test-environment result, not native deployment acceptance. Earlier bundled
PowerShell 7.7.0 results recorded below remain historical and are not attributed
to this standalone 7.6.6 run.

## Earlier native run: writer publication refusal

[Run 50577883333](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50577883333)
tested the exact reviewed SHA `8952b57830ebc1a908f35c210dd5369c59436026`.
It ran on Windows Server 2025 Datacenter, build `10.0.26100`, image
`windows-2025-vs2026` version `20261213.340.1`, with fixture Python 3.12.10 and
PowerShell 7 (the exact PowerShell patch version was not captured).

| Evidence | Observed result |
| --- | --- |
| Fixture job | 283 passed, zero failed/errors/skips; fixture evidence only |
| First native failure | `P01-install`; `Write-UacpJson` failed during `support_checks` with `Untrusted directory mutation grant`; `publication_state=not_published`, `api_succeeded=false` |
| Mandatory observations | 1 failed (`P01-install`), 46 blocked downstream production/controlled-native checks, 3 passed cleanup checks (`C01-services`, `C02-processes`, `C03-resources`) |
| Production checkpoint | Not passed; the final index was ineligible and generated operations remained disabled |
| Cleanup | No errors; both services stopped and absent, all five temporary accounts absent, and all four created roots absent |

Uploaded evidence:

- [Fixture results, artifact
  17346661051](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50577883333/artifacts/17346661051),
  SHA-256 `44ded4aa27cdf770b37686950f359f3ad6dfa63b94c0168c8c03e17be9793407`
- [Core evidence, artifact
  17346571711](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50577883333/artifacts/17346571711),
  SHA-256 `5cbee1de709bc666be5510f2dbb7e802be98cbf31d366e8da7af18b04587d87c`
- [Final index, artifact
  17345699715](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50577883333/artifacts/17345699715),
  SHA-256 `b6922f757747d8234a257a3f0beef1e741cf344655dc26194231ee2af69f94d5`

The source provides a plausible setup-order explanation: StateRoot receives the
Authority service's existing mutation ACE before `authority.json` is written,
while the publication helper intentionally rejects mutation ACEs for identities
outside the coordinator/SYSTEM/Administrators trust set. The hosted exception
retained neither the checked destination path nor the offending ACE, so this is
not a conclusive localization. The ordering correction was later published at
`9b35b975b3c24a1296474cd086dab2026ec3aa2c`, passed ordinary CI 50587891955 and
allowed the next native run to publish/protect the configuration before failing
at a separate ancestor preflight check (see the latest-run section above). The
writer trust set and StateRoot permissions were not broadened. Local structural
ACE checks do not prove effective service-token read access or service startup;
those remain native acceptance work.

## Failed native attempt: 2026-12-19

| Item | Observed result |
| --- | --- |
| Run | [50514202658](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50514202658), attempt 1, `workflow_dispatch` |
| Exact SHA | `48726bbd10df81208e2a2aee7e4c4f45a82881ca` |
| Actual image/runtime | Windows Server 2025, `windows-2025-vs2026` image `20261213.340.1`; fixture/coordinator CPython 3.12.10 |
| Fixtures | 166 passed, zero failures/errors/skips; not deployment evidence |
| First failure | Journal replacement: `File.Replace(..., $null)` raised an empty backup-path error |
| Deployment progress | Initial installation directory created; protected Python, temporary accounts and services not reached |
| Native evidence | Production checkpoint, cross-account probes and controlled scheduling not reached; no retained outcomes for the 50 mandatory assertions |
| Cleanup | Entered, but the repeated journal error prevented retained cleanup/observation reports; removal is unverified |
| Finalization | Missing observations/report refused validation; fixture/core/index uploads succeeded; final index was ineligible and the final gate failed |

Retained [fixture
results](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50514202658/artifacts/17320890044),
[failure evidence](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50514202658/artifacts/17319559088)
and [ineligible
index](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50514202658/artifacts/17320206879)
have seven-day retention. This failure identifies a harness defect, not a broken
production authorization boundary. The native prerequisites below remain
unestablished; do not rerun the unchanged commit or infer successful cleanup.

The local correction passes an explicit .NET null string (`[NullString]::Value`)
to atomic replacement. Failed writes attempt deletion only of their own
temporary file and preserve the original exception. Final journal, cleanup and
observation retention are attempted independently; retention failures remain
visible and fail acceptance. These local changes do not establish deployment
acceptance or authorize another native cloud run.

## Failed ordinary CI after the journal correction

[Run 50527639543](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50527639543)
tested exactly `5300ccdfa27e210df5814b9f96360969a2095688`.

| Platform | Actual Python | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- |
| Windows | 3.10.11 | 233 | 3 | 0 |
| Windows | 3.12.10 | 233 | 3 | 0 |
| Windows | 3.13.17 | 233 | 3 | 0 |
| Ubuntu | 3.10.22 | 220 | 0 | 16 |
| Ubuntu | 3.12.16 | 220 | 0 | 16 |
| Ubuntu | 3.13.18 | 220 | 0 | 16 |

Each Ubuntu job skipped four existing Windows-only tests and twelve Windows helper
cases. Each 3.10 job reported one warning; each 3.13 job reported 117 deprecation
warnings. `validate_dispatch` passed; `windows_acceptance` was skipped.

All Windows jobs failed the same three helper cases:

- Windows PowerShell 5.1 creation/replacement could not load the standard
  `Get-Acl` module.
- Windows PowerShell 5.1 successful-finalization fixture could not find
  `Get-FileHash`.
- PowerShell 7 creation/replacement failed the existing descriptor-preservation
  comparison. Before/after descriptors were not retained, so the cause is unknown.

The first two failures are consistent with the independently reproduced inherited
mixed-version `PSModulePath` problem. The third is distinct: do not infer harmless
bookkeeping, an effective permission change or a product defect without evidence.
This cloud result supersedes any recommendation to proceed from local passes
directly to native acceptance.

The local helper launcher now removes inherited `PSModulePath` case-insensitively
from each child environment, letting that runtime initialize its default module
paths. It checks the standard commands used by the helpers before any writer
runs. Existing user/machine configuration is not repaired or overwritten; an
unavailable required command fails the test rather than becoming a skip.
Contaminated-parent regressions verify real writes and standard commands while
leaving the parent environment unchanged.

ACL diagnostics emit a sanitized `UACP_ACL_DIAGNOSTICS=` JSON record before
descriptor comparison can abort: initial creation and all three replacement
snapshots, raw SDDL/binary descriptors, owner/group SIDs, DACL protection/control
flags and ordered ACE types, masks, SIDs and inheritance flags. Owner/group/DACL
sections are queried; SACL is explicitly not requested. PowerShell, CLR/.NET,
reported OS/kernel-file and filesystem/driver versions accompany the records.
Read-only NTFS format-version queries have a five-second limit; denied or
unavailable queries retain their status/error and never trigger elevation.
No account names, environment dumps or volume serial numbers are emitted.
Capture errors retain partial diagnostics and fail the test.

The existing auto-inheritance-bookkeeping normalization is unchanged; no
additional descriptor differences are ignored. Comparison now checks each
replacement against the initial descriptor. Synthetic comparison faults verify
that owner, group, access-mask and DACL-protection changes still fail after all
four actual snapshots have been captured. Synthetic inputs are labelled and do
not change filesystem permissions.

Local checks on PowerShell 5.1 and bundled 7.7.0 did not reproduce the cloud-only
comparison failure: owner, group, DACL entries and protection stayed unchanged
after each replacement; only the already-understood auto-inherited bookkeeping
changed. NTFS driver version was available, but the on-disk format-version query
returned error 5 (access denied). Neither that missing version nor local passes
establish native deployment acceptance or explain the cloud difference.

At this stage diagnostics were included only in failure output, not retained as
detailed GitHub artifact files. The subsequently approved retention change is
described below. The publication and subsequent ordinary-CI results are
recorded below; do not modify the writer or weaken its permission assertion.

## Ordinary CI with complete ACL diagnostics

[Run 50532282966](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50532282966)
tested exactly `78297caa5a5e3f67b524e16079e8ef1e6a595e2e`.

| Platform | Actual Python | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- |
| Windows | 3.10.11 | 246 | 2 | 0 |
| Windows | 3.12.10 | 246 | 2 | 0 |
| Windows | 3.13.17 | 246 | 2 | 0 |
| Ubuntu | 3.10.22 | 220 | 0 | 28 |
| Ubuntu | 3.12.16 | 220 | 0 | 28 |
| Ubuntu | 3.13.18 | 220 | 0 | 28 |

The Ubuntu skips were four existing Windows-only cases and 24 helper cases.
Each 3.10 job reported one warning; each 3.13 job reported 117 warnings.
Dispatch validation passed; native acceptance was skipped.

Windows PowerShell 5.1.26100.34029 and PowerShell 7.6.11 both reached the unchanged
replacement assertion. Six complete records captured initial creation and all
three replacements. Generation 1 added three explicit full-access allow entries
alongside the three inherited entries, with the same principal/mask sets.
Owner, group, DACL protection and canonical status stayed unchanged.
Auto-inherited metadata changed as well, but that existing normalization does
not ignore the added entries. Generations 2 and 3 retained the six-entry pattern.
This is an ACL-structure change, not evidence that an unauthorized identity
received access. These ordinary inherited temporary files are not the harness's
protected deployment paths.

## Local filesystem-lifecycle investigation

The additional tests use only newly created pytest-owned directories and files:

| Layout | Parent | Destination |
| --- | --- | --- |
| `inherited` | Ordinary inherited ACL | Inheriting file |
| `protected_parent` | Inheritance disabled; existing grants retained explicitly | Inheriting file |
| `protected_file` | Protected parent | Explicitly protected file created before the synthetic parent grant |

The protected layouts reproduce protection/inheritance structure, not exact
production ownership or account identities. Existing runner cleanup rights are
retained, not broadened. Intentional fixture setup changes only DACL sections
through the runtime's .NET filesystem ACL API; it does not request SACL or owner
writes, elevate, or repair the writer's output.

Each layout has three distinct controls: direct `File.Replace`, the actual
uninstrumented writer, and an AST-instrumented test-only copy. Instrumentation
adds four observation statements around replacement and the owner's `Set-Acl`
write. Original command/member-call order, arguments and remaining executable
tokens must match before any fixture runs; argument changes and reordered owner
operations are rejected. Source hashes supplement, not replace, these checks.
Uninstrumented controls have no internal temporary-file or phase observations.

Direct and instrumented controls capture parent, destination and replacement
temporary-file descriptors immediately before replacement, then the resulting
file. Instrumented controls also capture before/after owner persistence. All
available generations, errors and cleanup results are retained before strict
comparisons. An operation failure explicitly blocks later generations; it is
not retried or converted into success.

A synthetic SID receives an inheritable parent grant. After replacement, only
that grant is removed and the parent/child descriptors are captured. Remaining
explicit and inherited ACEs are reported separately. The protected-file control
must initially exclude the parent-only SID. No token exists for the synthetic
SID: these are **ACE-persistence observations, not effective-access tests**.
Persisting grants, descriptor differences, missing captures and cleanup errors
fail the tests. The original replacement assertion and normalization are unchanged.

Cleanup deletes only confirmed case-owned directories, without restoring or
broadening ACLs. Regressions require refusal to delete a pre-existing directory
and explicit failure when owned cleanup is fault-injected.

The original local investigation required disabling pytest output capture to
display successful records:

```powershell
python -m pytest tests\windows_acceptance\test_acceptance_assertions.py -k "acl_lifecycle or acl_instrumentation" -s
```

Records use `UACP_ACL_LIFECYCLE=` and remain ordinary helper evidence, never native
deployment evidence. Independent review accepted this extension for publication
and one ordinary-CI investigation run. Its result and missing successful records
are recorded below; review remains mandatory before another run or repair.

### Local results and limits

Copilot's local focused suite completed with **198 passed and six failed in 70.70 seconds**,
with no skips. The pre-existing 190 focused cases and all eight new negative
instrumentation/ownership-cleanup cases passed. The six new layout cases failed
explicitly under Windows PowerShell 5.1.26100.9818 and bundled PowerShell 7.7.0:

| Observation | Local result |
| --- | --- |
| Direct replacement | All three generations completed in all three layouts under both runtimes |
| Inheriting-file ACEs | Four entries before and after each replacement; no duplication |
| Protected-file ACEs | Three entries before and after each replacement; parent-only SID absent |
| Synthetic grant removal | No explicit or inherited synthetic-SID ACE remained in any of the 18 child results |
| Uninstrumented/instrumented writers | Both reached generation-1 replacement, then failed the unchanged owner-persistence operation |
| Inheriting-file writer error | `The security identifier is not allowed to be the owner of this object.` |
| Protected-file writer error | Missing `SeSecurityPrivilege` at the owner's `Set-Acl` write |
| Later writer generations | Generations 2 and 3 explicitly blocked; no retry or owner substitution |
| Cleanup | All 18 normal case-owned directories removed; injected cleanup failure remained a failing result |

Instrumentation operation/token checks passed on both runtimes. Every captured
direct/instrumented replacement preserved the existing normalized descriptor;
the missing after-owner capture remained an explicit comparison failure.
Parent removal was observed independently even after an owner-write failure.
These results do not establish successful owner-setting equivalence or reproduce
the hosted duplication, and no token-based synthetic-SID access was tested.
Reported OS/kernel and NTFS driver versions are retained in the records; the
read-only on-disk NTFS-version query returned access denied without elevation.
No writer, production, workflow, acceptance requirement or machine setting changed.

### Separate independent local observation

Independent review ran only the new lifecycle/instrumentation cases:
**eight passed, six failed, 93 deselected**. This was not a repetition of the
full focused suite. Its additional inherited-layout probe, retained separately
in `diagnostic.json`, ran under Windows PowerShell 5.1.26100.9818:

- Direct replacement completed all three generations.
- Both writer variants completed all three generations, with no recorded
  operation exception and no blocked later generations.
- The resulting owner remained the original user rather than Administrators.
  The instrumented owner postcondition failed at generations 1, 2 and 3.

The supplied record was inspected and confirms those observations. They differ
from Copilot's exceptions and blocked generations above; do not combine them into
one established cause. A command returning without exception is not proof that
the owner postcondition succeeded. Neither record establishes the cause of the
hosted ACL duplication, successful ownership behavior, or token-based access.
Keep both evidence sets and the existing assertions; no ownership fallback,
descriptor repair, elevation or native dispatch is authorized.

## Ordinary-CI evidence gap and durable retention

[Run 50539003875](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50539003875)
tested exactly `c2882e7147e71c13ae7f553ca95ccba6d29b21f2`.
Every Windows job had **260 passed, two failed, no skips**; every Ubuntu job
had **220 passed, 42 skipped, no failures**. Each Python 3.10 job reported one
warning; each 3.13 job reported 117. Dispatch validation passed and native
acceptance was skipped.

The unchanged original replacement test failed in both Windows runtimes, again
showing generation-1 explicit/inherited duplication. All 14 new diagnostic cases
passed on Windows, including replacement, ownership and synthetic-grant-removal
assertions. However, normal pytest capture hid their successful JSON output:
**zero lifecycle records and zero artifacts were retained**. Their starting ACLs
and operation phases therefore cannot be compared with the failing original.
These passes do not explain or resolve the original failure.

The approved local retention patch writes each subprocess JSON body unchanged
before caller assertions, including nonzero subprocess results. Immutable raw
files and separate per-record metadata live outside filesystem case directories.
`manifest.json` identifies expected **test/runtime/record** combinations, source
and record hashes, subprocess exit codes, missing/duplicate/mismatched identities,
partial observations and retention errors. Valid records survive another record's
parse or write failure. Retention failures remain pytest failures; uploads cannot
override pytest's exit status. Collection completeness is not native acceptance.

Windows ordinary CI uploads **only**
`runner.temp\uacp-ordinary-diagnostics-<run-id>-<attempt>` using an `always()`
step, unique OS/Python/run/attempt names and **three-day retention**. It never
uploads the wider temporary directory or pytest workspace. Missing files fail
upload. These artifacts are separately labelled ordinary diagnostics, not native
deployment evidence. Successful and failed assertions need no `-s` for retention.

The full Windows matrix expects twelve primary records:

| Record | Runtime combinations | Count |
| --- | --- | --- |
| Original uninstrumented replacement test | PowerShell 5.1 and 7 | 2 |
| Untouched-parent direct/instrumented controls | Two modes in each runtime | 4 |
| Existing lifecycle layouts | Three layouts in each runtime | 6 |

Negative and nested-retention fixtures cannot substitute for these identities.
Targeted runs list their selected expected identities separately from the full
twelve-record catalog. Partial records remain available, but are not represented
as complete observations.

The untouched controls use the original directory shape, spaced journal filename,
initial writer creation and three replacement payloads. They perform no parent
ACL, synthetic-grant or owner setup before initial captures. The writer's unused
install/state prefixes keep its owner branch inactive, as in the original test.
The direct control isolates `File.Replace`; the instrumented control preserves
the existing verified writer operations. Added read-only parent/phase captures,
instrumentation and owned-directory cleanup are unavoidable differences from
the untouched original test, which remains the uninstrumented reference.
Existing layouts additionally capture their parent before setup, after protection
where applicable, and after synthetic-grant setup.

Compare initial owner/group, raw control/protection/inheritance flags and ordered
ACE principal/type/mask/inheritance fields first. Then compare parent, destination
and temporary-file descriptors at `before_replace`, `after_replace` and, for the
existing instrumented layouts only, owner persistence. Identify the first differing
generation/phase and reference the unchanged raw files. Parent-ACL setup is a
**possible influence**, not an established explanation. Synthetic ACE persistence
remains separate from effective-access claims.

For local retained evidence, choose a fresh task-owned base and make both runtimes
available on the current process's PATH:

```powershell
$env:UACP_TEST_DIAGNOSTICS_BASE = Join-Path ([IO.Path]::GetTempPath()) ('uacp-ordinary-review-' + [Guid]::NewGuid().ToString('N'))
python -m pytest tests\windows_acceptance\test_acceptance_assertions.py
```

With no GitHub run environment, records are beneath that base in
`uacp-ordinary-diagnostics-local-1`. Without an explicit base, pytest uses a sibling
diagnostic directory under its session temporary root, outside individual cases.
Normal-capture nested pytest regressions verify retention after both passing and
deliberately failing assertions. No writer change, permission normalization change,
native dispatch or production change is part of this patch. Native acceptance
remains blocked; publication and another ordinary run require separate review.

### Retention patch: local validation

The final focused command, with both runtimes available and the isolated worktree's
`src` on process-local `PYTHONPATH`, was:

```powershell
$junitReport = Join-Path $env:UACP_TEST_DIAGNOSTICS_BASE 'focused-results.xml'
python -m pytest tests\test_authority.py tests\test_authority_windows.py tests\test_component_lifecycle.py tests\test_diagrams.py tests\windows_acceptance\test_acceptance_assertions.py --junitxml=$junitReport
```

JUnit records **217 passed, six failed, zero skipped, zero errors** across 223
cases, with a suite duration of **77.701 seconds**. The 19 new retention/control
cases separately passed in **17.80 seconds**. Existing six lifecycle owner cases
remain failures; no assertion or normalization was weakened.

The manifest retained all **twelve distinct primary identities**, plus sixteen
separately identified auxiliary records, with no identity or retention errors.
All primary raw-file hashes were checked. Observation completeness remains false:
the six lifecycle records preserve generation-1 owner-setting exceptions and
blocked later writer generations, separately from the independent no-exception/
retained-original-owner probe recorded earlier.

All four untouched controls completed three replacements and owned cleanup;
their three inherited grants remained unchanged. Only the previously normalized
auto-inherited flag changed (`32772` to `33796`). In the existing inherited layout,
parent setup changed that flag before file creation and added the synthetic grant,
yielding four initial inherited grants. Protected-file controls started with three
explicit grants. Existing layouts also create their initial file directly, unlike
the original writer's initial move; these are observed setup differences, not
proof of the cloud duplication's cause. Direct replacement preserved normalized
descriptors in every local layout. All eighteen normal lifecycle cleanups succeeded,
and no explicit or inherited synthetic SID grant survived parent removal.

The original test/function and normalization were AST-compared with the parent
snapshot and are unchanged. PowerShell 5.1 parsing/ScriptAnalyzer, actionlint,
added local documentation links and whitespace checks passed. The five-file patch
does not change the writer, production, native workflow or acceptance requirements.
No cloud artifacts/upload have yet been exercised for this patch; the hosted
duplication remains unreproduced locally. No publication or dispatch occurred.

### Independent retention-patch review

Independent review ran only the 19 new cases: **18 passed, one failed,
107 deselected**. It did not rerun the full suite; the 217 passes and six
owner-setting failures above remain Copilot's separate full-suite result.

The PowerShell 7.7.0 instrumented untouched-parent control failed during
generation-1 `File.Replace`: `Unable to remove the file to be replaced.`
Its record contains initial creation and `before_replace`, but no completed
replacement or later generations. This is an operation failure, not an observed
ACL-comparison failure. Its cause is unresolved; synchronization, antivirus and
permissions are not established explanations.

The supplied `untouched-pwsh-9241560b85012cde8483061de3c1c83b.json` under the
independent review's `.data/pt-retention-review/uacp-ordinary-diagnostics-local-1`
was inspected without modification. Its raw SHA-256 is
`9fa794db56937d9abaeee0c3e8b252e7d6a4e94f865d2acf9bd3f2011340d88f`.
The manifest records subprocess exit code 1 and incomplete observations, with
no identity or retention errors; owned cleanup succeeded.

Independent review accepted this as a diagnostic patch for publication and one
ordinary-CI evidence run, not a permission correction or native acceptance.
Keep this operation failure separate from hosted ACL duplication and local
owner-setting failures. No skip, repair, assertion weakening or automatic rerun
is justified; native acceptance remains blocked.

<a id="isolated-publication-checkpoint-writer-integration-not-authorized"></a>

## Isolated publication checkpoint (historical; see writer integration below)

This section records the pre-integration helper checkpoint. At that stage,
`Write-UacpJson` did not call `UacpJsonPublication`. The later integration and its
local results are recorded in [Writer integration checkpoint](#writer-integration-checkpoint-local-only).
The helper proofs below remain evidence about the local filesystem mechanism,
not deployment or native acceptance. Production Authority, generated refusals
and native acceptance requirements remain unchanged.

### Native contract and declaration

The helper uses `SetFileInformationByHandle`, class `FileRenameInfo` (3), with
`ReplaceIfExists` true for replacement and false for first creation. The selected
form uses **an absolute UTF-16 destination and NULL `RootDirectory`**, while
independently pinning and validating its parent directory chain. The initial
parent-relative form returned error 87 locally; there is no automatic fallback
or retry. This observation does not identify which argument caused that failure.

Declarations were checked against Windows SDK 10.0.26100.0:
`um\WinBase.h:9112` and `um\minwinbase.h:178`. The four-byte BOOLEAN/DWORD union is
zeroed and set to 0 or 1; filename length is in bytes, excluding the terminator.
On both tested 64-bit runtimes, the root, length and filename offsets are 8, 16
and 20, and the fixed structure size is 24 bytes. The variable buffer includes
the full filename and trailing UTF-16 zero. No extended/POSIX rename options,
cross-volume copy, reboot operation or filesystem transaction is used.

Records obtain access/sharing/creation flags from the actual native constants.
Staging requests read/write, DELETE, READ_CONTROL, WRITE_DAC and WRITE_OWNER;
security queries request only owner, group and DACL. No SACL or token-privilege
enablement is requested. Security is established and verified on an empty,
exclusively created adjacent file before JSON is written, then rechecked after
writing/flushing and before publication. Only the existing auto-inherited
bookkeeping normalization is used; ACE ordering and all other security checks
remain exact.

Native `GetSecurityInfo` and managed `Get-Acl` can expose different ACE ordering
for the same protected file. Records retain both representations: native
before/staged/published security is compared exactly within the native API;
managed before/staged/after snapshots are independently compared exactly.
Neither comparison sorts ACEs or ignores an ordering difference.

### Support and ownership checks

Supported destinations are ordinary JSON files beneath a supplied trusted root
on a local fixed NTFS volume. Reparse/encrypted paths, alternate-stream syntax,
nonregular files and multiple file links are rejected. Directory handles pin the
validated chain without delete sharing. Directory owner/mutation grants must be
trusted: coordinator, SYSTEM or Administrators; OWNER RIGHTS is interpreted only
after verifying that directory's owner. Parent security and destination identity
are rechecked before publication.

The directory-wide `.uacp-json-publication.guard` uses CREATE_NEW, no sharing and
delete-on-close. A publisher closes only its own handle. An existing, stale or
unidentifiable guard is a conflict, never opened, adopted or deleted by the
helper. Concurrent guarded writers fail rather than wait or retry.

These checks are not an ACL transaction or an atomic compare-and-swap against an
independent writer. Stable permissions and exclusion of independent ACL editors
remain trust requirements, including for SYSTEM/Administrators. The helper does
not protect against a hostile administrator.

### Outcomes, characterization and retained evidence

The proof covers untouched/inherited/protected layouts, first creation,
synthetic parent-grant removal, locked destinations, conflicting and stale
guards, reparse/multiple-link/unsupported paths, insufficient permissions,
post-publication security interference and indeterminate destination observation.
Interference is performed only by test code between real helper calls; there is
no operational fault switch. Restrictive-fixture cleanup restores only the
captured DACL of its newly created case directory.

API success and publication observation are separate. Records distinguish
`not_published`, `published` and `indeterminate`, retaining API success even when
a later test-only move makes the current destination indeterminate. Failed
verification never reports successful completion or repairs/deletes the
published destination. Owned staged files and guard/handle disposal are
accounted for explicitly; cleanup failures remain errors.

Raw `File.Replace` controls have a separate platform-characterization test.
It accepts preservation or only the two observed three-inherited-allow
duplication orderings: the explicit ACEs must match exact binary type, SID, mask,
flags and multiplicity, and the original inherited ACE sequence must remain
unchanged. The recognized explicit sequences are SYSTEM/Administrators/OWNER
RIGHTS or OWNER RIGHTS/SYSTEM/Administrators; no other reordering is accepted.
Owner/group/protection must remain unchanged, and later generations must not
grow the ACL. Unknown variations, operation failures, missing or malformed
records fail. Separate assessment files reference immutable records and hashes;
recognized duplication still reports a failed permission comparison and is
**not native acceptance**. Writer security assertions remain mandatory and
strict. Setup-modified raw controls still require their observed preservation.

`UACP_NATIVE_PROOF=` records join the identity-aware ordinary diagnostic manifest.
At this checkpoint, the full expectation was 40 primary identities: the original
twelve (raw and writer untouched controls explicitly separated), plus 28
native-checkpoint test/runtime/scenario identities. Normal-capture nested pytest
runs have explicit
child cwd/config/root/confcut boundaries and only the required fixture plugin.
Inherited pytest options/plugins do not control their targets.

### Local checkpoint validation

The focused checkpoint selection passed **49 cases**: 28 native proofs, twelve
normal-capture nested probes, two raw characterizations and seven exact-ACE
variation checks. The broader local command documented above then produced
**260 passed, six failed, zero skipped/errors** across 266 cases in 174.72 seconds.
All 28 native proofs passed with the final native implementation. The six
unchanged-writer lifecycle cases still failed at owner setting; neither their
assertions nor the original writer were changed. Original/untouched writer
controls and raw characterization passed locally, not reproducing hosted
duplication.

The final relocation of nested evidence into the durable diagnostic directory
and stronger binary-ACE mutation inputs were separately validated: **19 passed,
150 deselected** in 33.31 seconds. The broader suite preceded those test-only
changes; the native helper and writer did not change afterward.

Both runtimes used the compiled Windows SDK ABI: a separate native C++ probe
confirmed pointer size 8, root/length/name offsets 8/16/20, structure size 24,
union size 4 and information class 3. PowerShell parsing/ScriptAnalyzer, unchanged
writer AST comparison and whitespace checks passed.

Native locked-destination and create-permission failures reported code 5;
conflicting/stale guards reported 80. Every proof accounted for its owned file
handles, removed its owned temporary/guard resources and reported no cleanup
errors. Stale guards remained intact. Security interference retained
`published`/API success despite verification failure; test-only movement retained
API success while current destination observation became `indeterminate`.
All synthetic parent-removal observations had no remaining synthetic ACE.
Logical file-handle disposal is recorded, not a process-wide handle census.

At the time of this isolated checkpoint, the full manifest retained all forty
primary identities without retention or identity errors, including the six
partial unchanged-writer records. Twelve
separate nested datasets retain their context, source/raw hashes and child
manifests outside parent case directories. Raw observations remain immutable.

This establishes behavior only for the recorded local runtimes and NTFS
environment. It does not prove hosted behavior, an Administrators ownership
transition, a changed-group assignment or the then-unimplemented application
correction.
SACL, timestamps and alternate-stream metadata preservation are not proved by
this content/owner/group/DACL checkpoint. Review the retained results
before connecting this helper to the writer; that connection is documented
below. Local validation did not publish, dispatch, provision or elevate; native
acceptance remains blocked.

### Independent normal-user checkpoint review

Independent review ran against the checkpoint before publication. A restricted
environment produced **22 passed, 27 failed**. A separate normal-user process in
a fresh temporary directory produced **23 passed, 26 failed**. The second run's
manifest had no identity or retention errors; that validates evidence retention,
not the native operations.

The failing positive and negative scenarios stopped during directory trust checks
in `Prepare`, before their intended native operation. Their records report
`not_published` and no publication attempt. They therefore do not establish the
absolute-name rename, pre-content staging permissions, inherited replacement,
synthetic-grant removal, conflict paths or post-publication outcome. Do not count
these cases as successful native proofs, infer an ACL defect from them, or broaden
the helper's trust policy to make the review environment pass.

This independent result is separate from the Copilot local proof above and must
remain visible alongside the hosted investigation. It was an investigation
checkpoint, not an application correction. The writer integration documented
below supersedes its disconnected-writer status; native acceptance remains
blocked.

## Writer integration checkpoint (local only)

The coordinator's `Write-UacpJson` now uses the same embedded
`UacpJsonPublication` implementation exercised by the proof tests. The writer
continues to serialize JSON with `ConvertTo-Json`, writes UTF-8 without a BOM,
and honors `ShouldProcess`. Managed destinations below `InstallRoot` or
`StateRoot` require the Administrators owner SID; evidence destinations below
`EvidenceRoot` preserve their existing owner. Unsupported paths fail closed,
with no `File.Replace` fallback.

The writer reports `not_published`, `published` or `indeterminate`, together
with the phase and native API outcome. It preserves the original failure and
reports cleanup errors separately. A published destination is never repaired,
rolled back or deleted after verification failure. Final evidence can be saved
after an early authorization/preflight refusal: if the native type has not yet
been loaded, the writer compiles the trusted embedded declaration on its first
call. Finalization then uses the helper's native filesystem APIs to retain
evidence; it does not provision accounts or services. A compilation or write
failure remains explicit and may prevent evidence retention.

Integration tests extract the actual coordinator writer and native source.
Controlled interference is injected only into a test-extracted writer copy.
Coverage records staged-security refusal before payload bytes are written,
post-publication verification failure, indeterminate publication, finalization
after a writer failure, early finalization before native type initialization,
and the managed Administrators-owner requirement. The test records the actual
owner before and after; it does not claim an ownership transition unless the
observed SIDs differ. Raw `File.Replace` characterization remains separate from
the mandatory writer security regression.

### Local integration validation and limitations

The PowerShell-focused selection was run separately under Windows PowerShell
**5.1.26100.9818** and bundled PowerShell **7.7.0**: **51 tests per runtime,
45 passed, six failed, zero skipped**. The wider focused regression suite covering
Authority, Windows Authority, component lifecycle, diagrams and acceptance
assertions completed with **276 passed, 12 failed, zero skipped**. Its 12 failures
are the six per-runtime cases listed below; no other failure was reported.

The reordered setup test now extracts and calls the coordinator's
`Set-UacpProtection` helper to establish the same protected `O:BA G:BA`
administrative-only StateRoot descriptor, then checks its owner, group, protection
flag and exact ACEs before calling `Write-UacpJson`. It protects the configuration
with its intended reader ACEs, applies the StateRoot ACL including both direct
Authority mutation and `OICIIO` descendants-only mutation ACEs, and compares the
configuration's complete descriptor and contents before and after that change.
These synthetic descriptors establish structure and persistence, not effective
service-token access.

| Failing test(s) | Reached phase | Result |
| --- | --- | --- |
| Native helper `required_owner` proof | `Prepare` / `stage` | `SetSecurityInfo staged file`, Win32 1307; no publication |
| Integrated writer `managed_owner` | `Prepare` / `stage` | Win32 1307; `not_published`, destination JSON/security unchanged, no temporary file or owner transition |
| Reordered StateRoot setup `state_acl_reorder` | Fixture phase `protecting_administrative_state_root`, before writer invocation | Both runtimes refused setting the Administrators owner with “The security identifier is not allowed to be the owner of this object.” No writer call or publication occurred; this environment did not record a native error code |
| Lifecycle writer cases: `inherited`, `protected_parent`, `protected_file` | Generation 1, `Prepare` / `stage` | Both uninstrumented and instrumented writer calls refused Administrators ownership; the raw direct-replacement control completed all three generations |

The reordered-fixture failures are setup-owner refusals, not writer failures;
the writer was never invoked. The required-owner, managed-owner and lifecycle
failures are owner-setting prerequisites, not directory-trust refusals: their
records show the writer cases reached stage setup after support checks, guard
acquisition and destination observation. The separate staged-security fault
tests also reached `stage` and confirmed an empty staged file, unchanged
destination and no payload before security was established. Deliberate
unsupported-path, reparse-point, multiple-link, insufficient-permission and
locked-destination controls reached their respective support, guard or rename
checks and passed their refusal assertions. No trust-policy broadening or
permission change was made.

The other focused paths passed, including early finalization, post-publication
verification/indeterminate outcomes, the actual spaced-path JSON writer and
strict raw characterization. Raw `File.Replace` preserved the observed DACL
through generations 1–3 under both runtimes; this is platform characterization,
not evidence that the raw API satisfies the corrected writer contract. The
untouched-parent instrumentation test was updated to check the writer's
prepare/seal/publish/verify phases and passed on both runtimes.
The separate runtime-independent raw ACE variation selection passed all eight
cases.

Each runtime's ordinary diagnostic manifest has complete identities and no
retention errors, but reports incomplete observations because the owner-setting
failures stop those records before publication. All six nested-pytest records per
runtime have complete identities and observations with no retention errors.
No managed-owner success was observed; the success path remains unverified.
The prior full Windows diagnostic expectation was 56 primary identities; the two
new writer scenarios add four identities (one per scenario/runtime), making the
current expected total 60.

These are local focused checks only. They do not establish hosted-runner
behavior, production deployment acceptance or the success of the managed-owner
path. No writer rollback/repair, provisioning, elevation, workflow dispatch or
native acceptance was performed. Native acceptance remains blocked.

## Response timeout and bounded cleanup

Full acceptance run [51226502985](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51226502985)
connected and sent the submission, but timed out waiting for a response. Its
retained evidence does not establish whether the Authority read or processed
that request. The service stop then blocked before the coordinator's explicit
wait; the final cleanup and acceptance reports were not produced.

The coordinator now requests nonblocking service stops and shares a 30-second
deadline between SCM stop confirmation and a wait on a retained process handle.
An SCM stopped state alone, including a zero PID without a witnessed process,
does not prove process exit. If service or launched-child exit is unconfirmed,
the coordinator retains run-owned services, accounts and roots, identifies
their ownership in cleanup evidence, and reports cleanup as incomplete.
The original failure remains separate from cleanup errors. These changes do
not identify the response timeout cause or establish native acceptance.

## Files and responsibilities

| File | Responsibility |
| --- | --- |
| [CI entry](../.github/workflows/ci.yml) | Ordinary six-job matrix by default; validates explicit manual acceptance inputs |
| [Reusable workflow](../.github/workflows/windows-deployment-acceptance.yml) | Same-commit fixture/native jobs and failure-closed artifact finalization |
| [Coordinator](../scripts/windows_acceptance/Invoke-UacpWindowsAcceptance.ps1) | Explicit runner-only provisioning, native account launcher, SCM management, journal and cleanup |
| [Dependency lock](../scripts/windows_acceptance/requirements.lock) | 48 exact runtime, fixture, bootstrap and build pins with verified wheel SHA-256 hashes |
| [Native probe](../tests/windows_acceptance/native_probe.py) | Real-token file/SCM checks, authenticated IPC and synthetic protocol cases |
| [Test SCM hosts](../tests/windows_acceptance/native_service_host.py) | Unchanged Authority dispatcher with trace gates; controlled Validator admission requests |
| [Assertion validator](../tests/windows_acceptance/acceptance_assertions.py) | Stable mandatory IDs, identity/host/evidence validation, JSON/JUnit and final upload gate |
| [Harness tests](../tests/windows_acceptance/test_acceptance_assertions.py) | Portable contract/deadline fixtures and executable Windows PowerShell helper regressions; never deployment evidence |

## Selection and authorization

The existing registered CI is the manual entry. A branch-only reusable workflow
is not independently dispatchable. Local `uses:
./.github/workflows/windows-deployment-acceptance.yml` resolves from the same
commit as its caller. Checkout uses the supplied SHA, not a moving branch tip.

| Input | Default | Acceptance requirement |
| --- | --- | --- |
| `test_stage` | `ordinary` | Choice `windows-acceptance`; other permitted value is `ordinary` |
| `reviewed_sha` | Empty | Lowercase 40-character SHA equal to event SHA and checked-out HEAD |
| `authorize_runner_provisioning` | `false` | Explicit `true`; records intent, not GitHub authorization |

Push/PR events and manual ordinary runs execute ordinary CI only. Acceptance
requires the exact repository and `review/lifecycle-authority-containment` branch.
Invalid manual authorization fails validation. The native job emits blocked
evidence without provisioning when its fixture prerequisite fails.
No secrets are inherited; `contents: read` and non-persisted checkout credentials
remain in effect. GitHub separately requires dispatch permission.

Only after independent review, publication and **separate dispatch authorization**:

```powershell
$reviewedSha = 'REPLACE_WITH_REVIEWED_40_CHARACTER_SHA'
@{
    test_stage = 'windows-acceptance'
    reviewed_sha = $reviewedSha
    authorize_runner_provisioning = $true
} | ConvertTo-Json -Compress |
    gh workflow run ci.yml --repo Alan-VZ/universal-agent-control-plane `
        --ref review/lifecycle-authority-containment --json
```

The failed native run exercised the registered branch input schema and same-commit
reusable caller; this does not establish any native deployment prerequisite.
An API rejection remains a blocker, not permission to merge/register another trigger.
Never run the coordinator on the laptop, including as a substitute for cloud tests.

## Runtime and boundaries

- **Run `50680102999` harness finding:** This attempt tested
  `a4f46bc29f070c8271165d7f34a2ffd2d617cd94` but did not reach P01 or production
  Windows-ancestor verification. Its fixture guard pinned the historical source
  baseline instead of the independently approved ancestor-policy source, so it
  rejected the intended `src` change before tests ran. The native coordinator
  was then refused by fixture failure and attempted finalization before protecting
  the evidence directory. The writer correctly refused the inherited `S-1-3-0`
  mutation grant; no bypass or SID broadening is permitted. Downloaded artifacts
  contain only collection-failure and final-index records. Native observations,
  creation journal, cleanup evidence and P01 were not established. A successful
  corrected harness run will retain the historical baseline and pinned approved
  source revision as separate provenance fields.

- **Run `50687275091` ordinary-CI correction:** This PR CI run did not dispatch
  native acceptance. Ubuntu 3.10/3.12/3.13 failed only when the pinned-inventory
  regression could not find the approved historical commit in a shallow checkout.
  Windows 3.10/3.12/3.13 exposed missing extracted-finalization script state.
  These are test-harness defects, not native deployment observations. Ordinary
  matrix checkouts now obtain full history and explicitly verify the fixed commit;
  extracted PowerShell helpers initialize only required provenance variables
  from coordinator AST assignments. This describes the PR 4 checkpoint.

- **Admission correction:** `Test-UacpExecutionAdmission` is a top-level coordinator
  function and runs before evidence creation or ACL changes. Successful admission
  is required before evidence initialization, and successful initialization is
  required before final evidence writes. Invalid context, including a pre-existing
  caller-supplied evidence directory, cannot reach writer finalization. Regressions
  use fresh PowerShell subprocesses and verify top-level AST scope, nonzero exit,
  unchanged sentinel content/ACLs and no new evidence files.

- **Run `50691532007` cross-platform inventory finding:** All three Windows jobs
  passed 399 tests, but the Ubuntu jobs reached the pinned inventory test and
  failed because `source_snapshot()` imported Windows-only `win32security`.
  Package `.py` inventory collection is now platform-independent and shared by
  native snapshot metadata and the pinned-source regression. It keeps normalized
  `/` keys, `.py` scope, newline normalization and SHA-256 hashes. Ubuntu and
  Windows retain changed/removed/new negative checks, and a fresh subprocess
  refuses Windows-only imports. Native acceptance was blocked at that checkpoint.

- **Native process/token setup findings:** Run `50699513812` passed dispatch and
  342 fixtures and completed P01 installation/source/preflight evidence. Run
  `50718756214` confirmed the process DACL update/readback and then encountered
  `OpenProcessToken(..., 0x60008); winerror=5`. It also confirmed
  `SeDebugPrivilege` was already enabled on the coordinator, so enabling it is not
  the correction. Cleanup retained evidence and removed the services, accounts and
  run roots.

- **Local service-owned setup implementation:** The Authority startup code now
  derives fixed recipients from `AuthorityConfig`, establishes only `0x1000`
  process-query and `0x8` token-query ACEs, preserves unrelated entries, verifies
  independent readback, and retains setup evidence under the state root. The
  native harness no longer performs Authority process/token DACL mutation. This
  implementation is fixture-validated locally and has not been committed or
  dispatched as a native run. Source-pin-dependent ordinary-CI checks remain
  pending until the exact production commit is reviewed and approved.

- Runner: `windows-2025`, x64; record its actual mutable image version.
- CPython: official NuGet `python` 3.12.10, complete `tools` tree copied beneath
  `C:\Program Files\UACP\Python`. Archive SHA-256:
  `0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8`.
- The archive layout and all 48 wheel hashes were checked locally. An unprivileged
  local 3.12.10 environment installed this lock offline, passed `pip check` and
  built the project wheel. This is not protected-deployment evidence.
- The workflow builds the project from the exact checkout with locked hatchling
  and no build-isolation downloads, hashes that wheel, and installs offline.
  Bootstrap pip runs with the target interpreter; console wrappers cannot point
  back to the hosted tool cache. No editable deployment or external base library.
- Service launch uses `-I -B`. Unchanged production preflight must accept all
  interpreter/import paths, owners, DACLs, mapped service SIDs and toolchain digest.
  It still reports `deployment_accepted: false`.

Authority and Validator use their distinct `NT SERVICE` identities. Five
disabled-then-explicitly-enabled temporary standard accounts represent consumer,
other consumer, reviewer A (`reviewer`), reviewer B (`reviewer_other`) and
`unconfigured`. Both reviewers are configured for the reviewer channel;
`unconfigured` is absent from every application role and server-query grant.
All five accounts have distinct names/SIDs, role-labelled ownership/cleanup
journal entries and protected per-account scratch directories. The unconfigured
account can read the installed probe/configuration but not Authority-private
records. Passwords are generated as `SecureString`, never placed in arguments,
environments, files or reports.

The typed credential launcher uses `CreateProcessWithLogonW` with a password
only in a cleared secure allocator buffer, local account domain `.`, no profile
logon flag, explicit executable/working-directory/environment, no inherited
handles and a suspended-child token query before resume. The launcher does not
enable privileges or assign account rights. It verifies the suspended child's
SID against the configured role before resume and refuses Administrators
membership or `SeDebugPrivilege`.

Verification failure is never followed by resume. Successful termination and
handle closure remove the partial child from cleanup ownership. If liveness
query, termination or handle closure fails, the PID and retained thread/process
handle state are recorded separately from the original launch or verification
exception. The partial child is then retained for final cleanup to retry; final
evidence explicitly reports a surviving child or an unknown survival outcome
instead of clearing a failed-close handle. Executable fixture tests inject all
native-call outcomes, so they cover this state machine without launching a
credentialed child or changing permissions on the test host.

For private-file checks, a test host invokes the unchanged production Authority
service host and holds an auxiliary SQLite transaction in that same service
process. The controlled Validator host performs the Validator access checks and
later health probes. The coordinator independently checks each host's SID,
stable token groups and privilege attributes against the original production
service token; per-logon SIDs are excluded from that comparison. These hosts
run under the same registered `NT SERVICE` identities, without duplicating
service tokens or enabling privileges. The original production commands are
restored before the fake-endpoint, squatting and restart checks.

The P03 baseline and post-probe checks hash the complete database, inventory
file, WAL and SHM bytes through shared read-only file handles and read-only
mapped views. SQLite's byte-range locks can prevent an ordinary stream from
reading SHM even when the file is opened with compatible sharing. Each capture
reads the fixed file length twice and fails on a changed digest or length;
missing, inaccessible or incompatible files remain explicit failures. The
auxiliary transaction is held without further fixture writes until the probes
finish. These are byte comparisons in that controlled phase, not atomic SQLite
snapshots: concurrent legitimate changes can make the check inconclusive and
fail closed rather than prove unauthorized modification. A matching digest
never substitutes for the actual per-role access-denial checks.

Each service start retains a process-exit handle as soon as its PID is observed.
An exit before a handle can be acquired remains unconfirmed: cleanup retains
dependent resources rather than treating an SCM stopped state or PID zero as
proof. Completed assertions remain unchanged if a later setup step fails; their
unexecuted dependents are blocked.

After each Authority submission-pipe instance is created and before the listener
waits for a client, the service records a read-only security observation for the
owned server handle. The intended descriptor is retained separately from the actual
descriptor returned by Windows. DACL/owner/group observation requests
`OWNER_SECURITY_INFORMATION | GROUP_SECURITY_INFORMATION |
DACL_SECURITY_INFORMATION`; mandatory-label observation requests only
`LABEL_SECURITY_INFORMATION`. The full SACL is not requested, no
`ACCESS_SYSTEM_SECURITY` access is requested, and no privilege is enabled.
The duplex `CreateNamedPipe` handle's generic-read mapping supplies
`READ_CONTROL`, and the existing Authority DACL supplies that access to the
service identity.

The DACL and mandatory-label queries are independent: failure of one does not
discard a successful result from the other. A successful label query with no
returned mandatory-label ACE is retained as unavailable/unknown, not as evidence
of a restrictive label. Query stage, channel, pipe path, requested security
information, Windows error and intent/observed state are retained separately.
Diagnostic query or retention failure is recorded without modifying DACLs,
labels, access masks, identities or privileges, and without replacing the
original listener/startup/connection error. Submission-channel service evidence
is copied into protected final evidence during normal cleanup. The persisted
service record contains `evidence_retention: passed` only when the atomic
replacement completes; a replacement failure is returned separately and is not
described as successfully retained evidence.

The configured-client pipe ACE now includes `FILE_READ_ATTRIBUTES`, making its
mask `0x100083`; the client request remains `0x100003`. The four-case run
`51215944354` observed denial with the former ACE and successful opens with the
new ACE for the configured consumer, while the unconfigured user was denied.
Its DACL readback failed, so that run is incomplete and is not production
acceptance. This correction still requires full native acceptance.

The client-open diagnostic runs one bounded no-request matrix before the ordinary
P05 production submission check. It tests exactly `0x1`, `0x2`, `0x3` and the real
protocol mask `0x100003` against the existing submission endpoint. Other
`CreateFile` arguments remain unchanged: share mode zero, no security attributes,
`OPEN_EXISTING`, `FILE_FLAG_OVERLAPPED` and no template handle.

Successful client handles are closed immediately with zero application bytes
sent. The unchanged Authority listener observes the resulting peer disconnect.
Before another attempt, the probe calls `WaitNamedPipe` within one absolute
two-second readiness deadline, with each wait capped at 250 ms. Winerror 2 and
231 are retried as transient pipe-absence/busy results during normal listener
recreation. Winerror 121 from one capped wait is also retryable: it means that
individual call expired, not that the overall readiness deadline was exhausted.
None of these retries repeats the `CreateFile` access attempt itself. A
nontransient error returns immediately; exhausting the absolute deadline is
recorded as timeout with the actual transient error history and final real error
retained. This non-consuming readiness result is the recovery condition: it
indicates that Windows reports a server instance pending `ConnectNamedPipe`.
A stable service PID or a sleep alone is not treated as recovery proof.

Each failed open retains its original Win32 error and exact arguments on the
client side; no server PID is claimed for a connection that failed. Close failure,
readiness timeout, listener failure, service PID/state change, or finalization
failure invalidates the sequence. Remaining masks are retained as inconclusive
and are not attempted through an unverified listener state. A later local case
failure preserves earlier independently valid attempts; only the failing case
and unattempted remainder receive that invalidation reason. The entire matrix is
marked inconclusive only for an unlocalized identity or service-context failure
whose case boundary is unknown.

The coordinator retains the exact `share_mode`, `security_attributes`,
`creation_disposition`, `flags`, and `template_handle` recorded by the probe
alongside the desired-access mask. The matrix is diagnostic evidence only and
cannot replace or pass the ordinary P05 production submission check.

The coordinator materializes a new record instead of mutating properties on the
`ConvertFrom-Json` `PSCustomObject`; attempt annotations are materialized the
same way. Service context is valid only when the nonzero Authority PID is
unchanged and state 4 (`SERVICE_RUNNING`) is observed both before and after the
matrix.

The client-open experiment was probe/coordinator-only: it did not itself change
production source, workflow, validator, pin, DACL, label, access mask, identity
or privilege. Server-side `GetNamedPipeClientProcessId` is not required to
interpret denied opens and is deferred unless a later successful connection has
a specific identity-binding ambiguity.

### Four-case pipe reproduction

The separately selected `-FourCaseReproduction` coordinator mode uses the
existing disposable-runner setup, verified credentialed launcher, service
identity, and cleanup. It does not run the production acceptance sequence or
write an acceptance verdict. Its service host creates four distinct first-instance
pipes, all with the same server settings and the discovered Authority and
configured-consumer SIDs:

| Case | Client | Consumer ACE | Client request |
| --- | --- | --- | --- |
| A | Configured consumer | `0x100003` | `0x100003` |
| B | Configured consumer | `0x100083` | `0x100003` |
| C | Configured consumer | `0x100083` | `0x100083` |
| D | Unconfigured user | `0x100083` for configured consumer only | `0x100003` |

A/B/C use one consumer process; D uses a separate verified standard-user
process. Each pipe also has the same `0x1F01FF` Authority service ACE.
The host queries the live DACL and mandatory label independently using
`SE_KERNEL_OBJECT`, matching the production observation that successfully
read back a pipe DACL in native run `50976349864`. The earlier four-case run
used `SE_FILE_OBJECT` and received error 87 for DACL readback; the corrected
four-case readback has not been native-tested. A missing returned label is
recorded as unavailable, not proof that no label applies. No label or privilege
is added. Each client waits
for readiness with the existing bounded helper, calls `CreateFile` at most once,
sends no payload, and closes any acquired handle. The server closes its
handles after the clients; cancellation waits are bounded. The report retains
identities, arguments, errors, close outcomes, and final harness cleanup.
Client progress is retained after each attempt so a later failure does not erase
earlier observations.
Incomplete evidence is not a successful reproduction. Unexpected open results
remain observations, not failures imposed by a predicted outcome.

The coordinator retains a process handle acquired while the diagnostic service
is running and checks that the same SCM PID remains active. Cleanup records a
bounded wait on that handle and its closure. Complete evidence requires a
confirmed exit of that exact process and a closed witness handle. If cancellation
cannot be confirmed, deferred pipe/event closure and the original failure remain
in the report; a later confirmed process exit does not relabel those handles as
explicitly closed, and the reproduction remains incomplete.
The host publishes its closed-phase snapshot before waiting for deferred I/O
completion, and retains the pipe, event, and overlapped objects in its service
callback until completion is collected. Individual waits are bounded, but their
total duration is not: if completion never arrives, the service may remain
alive until the disposable runner is retired. The coordinator's stop and exit
checks remain bounded. If service or diagnostic-child exit is unconfirmed,
cleanup retains run-owned services, accounts, and roots, recording their
identities and disposition rather than forcefully terminating processes or
removing resources they may still use. Such cleanup is incomplete.

The hypothesis that adding `0x80` changes the consumer result, and the
expectation that D is denied, require a separately authorized native run.
Mocked tests cannot establish Windows behavior or UACP acceptance:

```powershell
python -m pytest tests\windows_acceptance\test_pipe_reproduction.py -q
```

For a future, separately authorized GitHub-hosted Windows run, dispatch the
`CI` workflow (`.github/workflows/ci.yml`) with:

- Branch: `review/lifecycle-authority-containment`
- `test_stage`: `four-case-reproduction`
- `reviewed_sha`: the exact 40-character SHA of the reviewed commit selected
  by that dispatch, matching `github.sha`
- `authorize_runner_provisioning`: `true`

The change itself does not authorize or start a run. The caller validates the
repository, branch, authorization, and SHA. The diagnostic job starts only
after the fixtures and their evidence upload succeed; the production acceptance
job, report, index, and gate do not run. On that admitted runner, the diagnostic
step runs:

```powershell
& .\scripts\windows_acceptance\Invoke-UacpWindowsAcceptance.ps1 `
  -ReviewedSha $env:GITHUB_SHA -FixtureResult 'success' `
  -AuthorizeRunnerProvisioning $true `
  -EvidenceRoot (Join-Path $env:RUNNER_TEMP 'uacp-acceptance-evidence') `
  -FourCaseReproduction
if ($LASTEXITCODE -ne 0) { throw 'Four-case reproduction incomplete' }
```

The `windows-four-case-reproduction-<run_id>-<run_attempt>` artifact is uploaded
even on failure and retains the report, security observations, creation journal,
runtime metadata, cleanup evidence, and any initialization or collection failure
record available. The separate `windows-acceptance-fixtures-<run_id>-<run_attempt>`
artifact retains fixture results and runtime metadata. Missing required files
make the diagnostic incomplete. Do not execute this command on a developer
machine.

Configured clients receive only process `0x1000` and primary-token `0x8` query
rights. Query-only cross-account authentication is **unverified**. Client debug
privilege is forbidden. Interactive logon refusal, native import errors,
incompatible ancestor ownership/ACLs or failed server authentication block
acceptance. No privilege enablement, account-right assignment,
SYSTEM fallback or preflight relaxation exists.
The owned fake endpoint configures its own process DACL and primary-token DACL
before it signals readiness. The configured consumer receives only process
`0x1000` and primary-token `0x8` query rights. The coordinator does not open the
endpoint token with administrative DACL rights. The fake process validates that
the added ACEs are exact and direct, that the remaining descriptor is unchanged,
and that its observed SID matches the configured `other` identity. Setup
failures retain the exact before/after descriptors, original exception and close
results, and cannot signal readiness.

P06 still requires the real production consumer to reach server-identity
verification, observe the unexpected `other` SID, reject with the exact
`Named-pipe server has an unexpected Windows identity` reason, and send no
application request. The fake endpoint independently confirms that it received
zero request bytes. A generic access denial, unavailable identity, failed launch,
setup failure, timeout or descriptor error cannot satisfy P06.

For controlled Authority scheduling, the test service host reads
`authority-control.json` through a replacement-compatible Windows file handle.
The reader opens with `GENERIC_READ` and `FILE_SHARE_READ | FILE_SHARE_WRITE |
FILE_SHARE_DELETE`, reads the fixed file length once, requires a complete
bounded JSON object, and closes the handle in `finally`. The observer separately
keys its in-memory snapshot by the file's Windows identity, size and timestamps,
so it does not reopen unchanged control files in background trace callbacks.
Coordinated case publication occurs before a probe starts and idle publication
occurs after target I/O is closed; therefore an observed identity change is read
only after the coordinator's rename has completed, and the handle is closed
before any later publication. A complete stale snapshot remains a valid whole
snapshot and is refreshed on the next identity change rather than retried.
Malformed data and open/read/parse errors remain failures, and the reader
preserves the original exception while retaining any close failure. The
coordinator's protected legacy atomic writer and its exact security/ownership
verification are unchanged. Ordinary Windows regressions reproduce the default
held-reader share conflict and exercise repeated replacements, N01/N02 case
snapshots, deadline expiry, malformed data and handle cleanup.

## Checkpoints and evidence classes

Production-host installation, real identities, private-record/code/configuration/
SCM denial, normal IPC, production Validator evidence, containment, forged-server
and squatting/restart checks must pass before controlled scheduling begins.
This checkpoint also requires cross-reviewer challenge binding and all three
unconfigured-account channel denials.

| IDs | Requirement / evidence |
| --- | --- |
| P01 | Protected installation, exact source/runtime and unchanged preflight |
| P02 per identity | Independently queried actual token, distinct SID, no administrator substitution |
| P03 per client/service role | Existing database/inventory/auxiliary SQLite WAL+SHM denial and unchanged hashes |
| P04 per role | Code/config modification and native SCM change/stop access denied |
| P05 | Allowed IPC, wrong roles/owners and JSON identity forgery refused |
| P05-cross-reviewer-challenge | Authorized B rejects A's exact valid challenge; no decisions change and A's challenge remains unconsumed; A then records exactly one bound decision |
| P05-unconfigured-submission/reviewer/validator | Separate mandatory checks: native connection access denied before any application bytes are sent |
| P06 | Forged server receives zero bytes; first-instance squatting fails startup; restart succeeds |
| P07 | Production Validator returns bound static evidence without private-storage access |
| P08 | Approval/publication/execution/direct worker refuse |
| N01 normal/partial/fallback | Actual peer disconnect, one committed operation, no replay, all channels recover |
| N02 read/write | Actual pending I/O timeout, cancellation, completion collection and resource cleanup |
| N03 | Wrong/replayed evidence and wrong/stale/reused reviewer challenges refused |
| C01/C02/C03 | Graceful service/process exit; probe/handle/gate release; owned resources removed |

The complete expanded ID catalog is executable in the assertion validator.
Each row records expected result, expected/observed SID, host class, evidence
references and hashes, and outcome `pass`, `fail`, `blocked` or `not executed`.
Valid unexecuted rows retain `blocked` or `not executed` without invented
identity or evidence; malformed supplied proof remains a failure. Any mandatory
non-pass or missing proof prevents eligibility.

For cross-reviewer binding, B first obtains an authenticated report/challenge as
a positive authorization control. A then obtains a fresh challenge. B submits
A's unchanged, otherwise-valid `RequestChanges` request and must receive the
specific challenge-binding refusal, not pipe or token-query access denial.
Read-only administrative transactions retain the exact challenge and complete
candidate decision records before B, after B and after A. The first two snapshots
must be identical. A must subsequently use that same request successfully,
consuming only its original challenge and adding exactly one A-owned decision
without changing earlier decisions or enabling generated operations.

The unconfigured account sends no request on any protected channel: each probe
must observe Windows error 5 during connection authorization. A missing endpoint,
server-token query failure or application-level refusal cannot satisfy these
assertions. Missing new identity bindings or any missing/blocked new assertion
prevents acceptance; configured wrong-role checks are not substitutes.

`production`, `token_probe`, `controlled_native`, `cleanup` and portable fixture
results never substitute for each other. Auxiliary real SQLite sidecar controls
are labelled `auxiliary_native_transaction`, not production database transactions.

## Controlled scheduling and deadlines

First-response/fallback gates pause at `write_frame` entry before its deadline
exists. Partial-response gates pause at the **line before** the second chunk's
`remaining = deadline - time.monotonic()` assignment. Pausing at native-write
entry or its call line would reuse a stale relative timeout and is forbidden.

Each wait is capped at two seconds and, for partial writes, the existing deadline
minus 250 ms scheduling margin. Production recalculates its remaining timeout
after release; no clock, function, code reference or deadline is replaced.
Only the administrator releases a gate; service and peer wait/signal permissions
are distinct. Timeouts or exhausted budgets are harness interference, not
fabricated product disconnects. Operations are never replayed.

Deadline tests observe actual native calls without pauses. Source/helper hashes,
gate timings, native errors and audit counts support controlled evidence only.
Connection-close records check live production function and code references
against the controlled host's pre-instrumentation references. Installation proof
retains owner SIDs and DACLs for protected roots, their ancestors and configuration;
unchanged production preflight still checks the installation descendants.
Production failures remain fatal as defined by unchanged production code.

## Cleanup, artifacts and final status

The coordinator journals ownership before mutation and confirms creation before
cleanup. Pre-existing services/accounts/roots are refused. Cleanup touches only
confirmed run-owned resources, not ancestors, other users or local worktrees.
Both reviewer accounts and the unconfigured account use the same creation,
process/credential cleanup and SID-verified account-removal journal as consumers.
Services stop within 30 seconds, starts within 60, probes within 30; fixture/native
jobs have 10/40-minute limits. Forced termination is a cleanup failure.
Probe limits use native process creation/exit times, not a new 30-second allowance
when the coordinator eventually collects a result. Trace-retention errors remain
visible and fail acceptance without preventing subsequent cleanup attempts.

After resource cleanup, final journal, cleanup JSON and observation JSON writes
have independent error boundaries. Each retention error is appended to the
in-memory journal and cleanup errors and emitted as a warning without replacing
the original coordinator error. Available cleanup/observation reports retain
earlier errors; if observation retention itself fails, its error remains in the
logs and the report is missing. Cleanup assertions require successfully written
and hashed cleanup evidence; missing proof makes them fail, not pass.
Any journal/cleanup error or forced termination keeps the coordinator's nonzero
exit. Missing reports still fail the unchanged workflow's final acceptance gate.

Order: tests and live capture -> cleanup assertions -> JSON/JUnit validation ->
immutable evidence upload -> final index -> index upload -> final workflow gate.
Fixture, evidence and index uploads require valid artifact ID/digest receipts.
Artifacts are sanitized and retained for seven days. A failed cleanup, mandatory
check, report generation or upload prevents acceptance. Hard cancellation may
lose collection and can never be reported as acceptance.

## Local review commands

Use an isolated Windows x64 Python 3.12.10 development environment for the
Windows-specific lock. Ordinary CI on other Python/platforms retains its normal
dependency installation.

```powershell
python -m pip install --require-hashes --only-binary=:all: -r scripts\windows_acceptance\requirements.lock
python -m pip install --no-deps --no-build-isolation .
python -m pip check
python -m pytest tests\test_authority.py tests\test_authority_windows.py tests\test_component_lifecycle.py tests\test_diagrams.py tests\windows_acceptance\test_acceptance_assertions.py
if ($LASTEXITCODE -ne 0) { throw 'Focused validation failed' }
actionlint .github\workflows\ci.yml .github\workflows\windows-deployment-acceptance.yml
$tokens = $null; $errors = $null
[System.Management.Automation.Language.Parser]::ParseFile(
    (Resolve-Path scripts\windows_acceptance\Invoke-UacpWindowsAcceptance.ps1).Path,
    [ref]$tokens, [ref]$errors) | Out-Null
if ($errors.Count) { throw ($errors.Message -join '; ') }
Invoke-ScriptAnalyzer -Path scripts\windows_acceptance\Invoke-UacpWindowsAcceptance.ps1
git diff --check
```

The PowerShell regressions launch `powershell` and `pwsh` when discoverable on
Windows; unavailable runtimes are explicitly skipped. They parse the coordinator
and load only its selected writer/finalization function definitions and final
exit guard. They never execute or dot-source its top-level provisioning code,
compile its native launcher, invoke provisioning APIs or change permissions.
All writes and fault injections are confined to pytest-owned temporary files.
Cases cover contaminated-parent launch, required-command failures, first creation,
repeated atomic replacement, spaced paths, valid
JSON, unchanged owner/group/DACL rules and protection (excluding automatic
inheritance bookkeeping), locked-file failure cleanup, and independent
journal/cleanup/observation retention including preserved errors and nonzero exit.
Successful synthetic finalization remains contract evidence, not native evidence.

## Temporary evidence lifecycle

The pytest temporary path policy retains only failed local runs and retains at
most one failed temp base. The supported pytest settings in `pyproject.toml` are:

```toml
tmp_path_retention_policy = "failed"
tmp_path_retention_count = 1
```

Successful local acceptance-fixture runs remove their
session diagnostic directory after result capture. A failed local run keeps that
bounded diagnostic directory and its manifest for inspection.

When `UACP_TEST_DIAGNOSTICS_BASE` is set for ordinary CI, the diagnostic
directory is retained for the existing artifact-upload step. GitHub Actions runner
cleanup remains responsible for removing runner-owned temporary state after
artifacts are uploaded. The test fixture does not recursively clean unrelated
UACP temp roots or machine directories.

The native coordinator keeps evidence and cleanup in the disposable runner as
separate records. It retains bounded native evidence for artifact upload and
removes run-owned services, accounts and roots during cleanup. Native cleanup
evidence is never inferred from a successful fixture temp directory.

After starting Authority, the native coordinator waits for a bounded
startup-evidence record bound to the current Authority PID. It rejects stale
pre-start evidence, service exit or PID change, malformed or partial evidence,
and timeout before continuing to native setup probes. Optional native
properties are read with strict-mode-safe defaults so a missing observation does
not replace the original startup/setup error.

To run only these harmless helper cases:

```powershell
python -m pytest tests\windows_acceptance\test_acceptance_assertions.py -k powershell
```

Local validation used Windows PowerShell 5.1 and an already accessible bundled
PowerShell 7.7.0. A bundled executable may be made discoverable by adding its
directory to the current validation process's `PATH` only; do not install, copy,
take ownership or change WindowsApps permissions to obtain access. This does not
claim that the failed runner used that exact PowerShell patch version.

Independent verification initially produced 176 passes and two Windows PowerShell
5.1 standard-module loading failures with an inherited mixed PowerShell 7/5.1
`PSModulePath`. Removing that inherited variable for the test process only yielded
**178 passed in 39.64 seconds**, including both runtimes. This historical workaround
did not fix GitHub's test launcher, as the failed ordinary run above demonstrates.
The local launcher correction now resets only each PowerShell child, not the
parent validation process. Do not change machine/user settings or suppress
module-loading failures; record remaining errors and the actual runtimes used.
This local verification still establishes no native deployment boundary.

These commands do not run the coordinator or provision anything. Local fixture
passes do not settle any of the native gates. If the disposable harness exposes a
production incompatibility, stop that portion and request a separately reviewed
correction; do not modify production code in this milestone.

## Development branch safeguards

The offline installer requires one project wheel. The lock builder checks its metadata and filename against pyproject.toml and pins its SHA-256 before installation. Missing, duplicate or mismatched wheels stop setup.
