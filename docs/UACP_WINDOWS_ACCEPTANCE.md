# Disposable Windows deployment acceptance

## Status

Acceptance infrastructure is implemented for local review only. **No deployment
workflow has been dispatched and no native deployment is accepted.** Local tests
validate the harness contract and production fixtures, not separate-account
security, launcher privileges, protected roots or cross-account authentication.
The proposal and its feasibility review remain the design record in the original
working directory; this operational guide is not another proposal.

Production Authority, Validator and generated-operation containment code are
unchanged from `45e7d67ccd60909dc8bac25924b90845fb152c86`.
Generated approval, publication and execution remain disabled even if this
external acceptance workflow eventually passes. Pages, AppContainer, real
SkillSpector scans, provider credentials and LM Studio connections are excluded.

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
| [Portable tests](../tests/windows_acceptance/test_acceptance_assertions.py) | Contract rejection and deadline-placement fixtures; never deployment evidence |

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

Server acceptance of the new branch input schema has not been exercised locally.
An API rejection is a blocker, not permission to merge/register another trigger.
Never run the coordinator on the laptop, including as a substitute for cloud tests.

## Runtime and boundaries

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

The typed launcher uses interactive `LogonUserW` and `CreateProcessAsUserW`,
explicit executable/environment, no inherited handles/profile/interactive desktop,
and a suspended-child token query before resume. Existing required privileges
may be enabled by Windows during that API call; no privileges or logon rights are
added. Service-token probes duplicate the actual running service token; they do
not substitute LocalSystem or fixture SIDs.

Configured clients receive only process `0x1000` and primary-token `0x8` query
rights. Query-only cross-account authentication is **unverified**. Client debug
privilege is forbidden. Missing launcher privileges, interactive logon refusal,
native import errors, incompatible ancestor ownership/ACLs or failed server
authentication block acceptance. No fallback or preflight relaxation exists.
The owned fake-server process/token receives consumer query-only access so its
negative assertion must demonstrate an actual SID mismatch, not merely access
denial while querying the server. A sink read timeout or integrity error cannot
stand in for proof of zero candidate bytes.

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
Any mandatory non-pass or missing proof prevents eligibility.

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
actionlint .github\workflows\ci.yml .github\workflows\windows-deployment-acceptance.yml
$tokens = $null; $errors = $null
[System.Management.Automation.Language.Parser]::ParseFile(
    (Resolve-Path scripts\windows_acceptance\Invoke-UacpWindowsAcceptance.ps1).Path,
    [ref]$tokens, [ref]$errors) | Out-Null
if ($errors.Count) { throw ($errors.Message -join '; ') }
Invoke-ScriptAnalyzer -Path scripts\windows_acceptance\Invoke-UacpWindowsAcceptance.ps1
git diff --check
```

These commands do not run the coordinator or provision anything. Local fixture
passes do not settle any of the native gates. If the disposable harness exposes a
production incompatibility, stop that portion and request a separately reviewed
correction; do not modify production code in this milestone.
