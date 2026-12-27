# Windows deployment acceptance: implementation proposal

**Status: proposed; not implemented or deployment-accepted.**

This document preserves Copilot's revised proposal supplied by the user. Saving
it does not approve implementation, provisioning, workflow dispatch, or generated
execution. Technical claims and prerequisites below remain subject to review.
The proposal has been preserved without silently changing its scope.

Related documents:

- [Authority deployment design](UACP_AUTHORITY_DEPLOYMENT.md)
- [GitHub Actions testing and historical evidence](GITHUB_ACTIONS_TESTING.md)
- [UACP integration contract](UACP_UMBILICAL.md)
- [Component lifecycle design](UACP_COMPONENT_LIFECYCLE.md)

The proposed `UACP_WINDOWS_ACCEPTANCE.md` will be the operational guide once
implemented. This proposal is the review record; it does not replace that guide
or the authoritative design documents. Record approved deviations and actual
verification evidence during implementation.

---

Revised proposal — no implementation yet

1. Three deployment findings
Branch-only workflow registration. A new manual workflow cannot be assumed directly dispatchable while main remains unchanged. Use the already registered ci.yml as the manual entry point; it calls the new reusable workflow from the same reviewed commit.

Cross-account server authentication. verify_server opens Authority’s process and primary token. Provision only PROCESS_QUERY_LIMITED_INFORMATION and TOKEN_QUERY for configured clients. Do not grant token duplication, assignment, process-handle duplication or debug privileges. These permissions must be demonstrated, not assumed.

Protected interpreter and ancestor requirements. verify_deployment rejects import paths outside the protected installation. Deploy the interpreter and standard library there—not a virtual environment pointing elsewhere. If existing ancestor ownership/ACL checks reject the runner image, report blocked acceptance; do not change broad ancestor permissions or relax preflight.

2. Exact file list
Eight new files
.github\workflows\windows-deployment-acceptance.yml
Reusable workflow containing separate fixture and native-acceptance jobs.

scripts\windows_acceptance\Invoke-UacpWindowsAcceptance.ps1
Administrative coordinator: provisioning, credential handling, native process launches, service management, collection and cleanup.

scripts\windows_acceptance\requirements.lock
Complete Windows/Python dependency pins and approved wheel SHA-256 hashes.

tests\windows_acceptance\native_probe.py
Protected probe executed under actual consumer, reviewer or service identities; performs access checks and native pipe exchanges.

tests\windows_acceptance\native_service_host.py
Clearly identified test-only SCM hosts for controlled response timing and adversarial Validator requests.

tests\windows_acceptance\acceptance_assertions.py
Defines mandatory assertions, validates evidence and produces JSON/JUnit results.

tests\windows_acceptance\test_acceptance_assertions.py
Portable regressions proving missing assertions, wrong identities, missing evidence and failed cleanup cannot produce acceptance.

docs\UACP_WINDOWS_ACCEPTANCE.md
Exact invocation, deployment layout, permissions, checkpoints, assertion matrix and evidence interpretation.

Four existing-file updates
ci.yml: manual inputs and guarded acceptance caller.
README.md: new guide and pending acceptance status.
UACP_AUTHORITY_DEPLOYMENT.md: concrete permissions, launch mechanism and host distinctions.
GITHUB_ACTIONS_TESTING.md: branch-safe dispatch procedure and accurate historical CI evidence.
No production Python, application architecture or diagram changes are proposed.

3. Workflow selection and authorization
Manual inputs
test_stage — choice; default ordinary; permitted values ordinary, windows-acceptance.
reviewed_sha — string; default empty; acceptance requires a full lowercase 40-character SHA.
authorize_runner_provisioning — Boolean; default false; acceptance requires true.
Jobs
Push/pull request: existing six-job ordinary test matrix only; no provisioning.
Manual ordinary: ordinary matrix runs; acceptance caller does not.
Manual acceptance: validate_dispatch runs first, then calls the reusable acceptance workflow. The ordinary matrix does not run.
Reusable workflow: fixtures runs first. native_acceptance proceeds only when fixtures pass; otherwise it emits a blocked report without provisioning.
Acceptance dispatch must verify:

Repository is Alan-VZ/universal-agent-control-plane.
Ref is refs/heads/review/lifecycle-authority-containment.
Provisioning confirmation is true.
reviewed_sha equals the event’s github.sha.
Checkout explicitly uses ref: reviewed_sha, not the branch tip. After checkout, git rev-parse HEAD must match again. Full history permits comparison against baseline 45e7d67ccd60909dc8bac25924b90845fb152c86.

Absent confirmation or invalid inputs fail dispatch validation. Missing native prerequisites block acceptance.

The confirmation records intent; it grants no permissions. GitHub must independently authorize the caller to dispatch workflows. The workflow token remains contents: read, with no inherited repository secrets or persisted checkout credentials.

4. Runtime, lock and credential launch
Runtime and dependency lock
Use windows-2025, x64, and Python 3.12.10, matching the verified Windows CI runtime. Record the actual image/build because the image label is mutable.

The lock file will contain exact versions and wheel hashes for all transitive runtime, fixture and build dependencies. Initial version inputs come from the successful Windows CI job, including pywin32 312, MCP 2.4.0, Pydantic 2.14.4 and pytest 8.4.2.

During authorized implementation:

Generate and commit the complete lock—no placeholder hashes.
Download with --require-hashes --only-binary=:all:.
Build the UACP wheel from the exact checkout using pinned build tools and no build isolation downloads.
Record that wheel’s hash and install it with the locked dependencies offline.
Run pip check, reconcile installed versions and verify installed production-source hashes.
pip freeze is inventory evidence, not the lock mechanism.

Standard-account launcher
Use a typed Win32 wrapper inside the PowerShell coordinator:

LogonUserW with local accounts, LOGON32_LOGON_INTERACTIVE and the default provider.
CreateProcessAsUserW with the returned primary token.
Explicit executable path, bInheritHandles=FALSE, CREATE_SUSPENDED, CREATE_UNICODE_ENVIRONMENT and headless execution.
No inherited standard handles or loaded user profile.
An explicitly constructed environment containing only Windows/runtime paths and role-specific scratch paths.
Independently verify the child token’s SID/groups/privileges before ResumeThread.
Passwords remain SecureString values in the administrative coordinator. Temporary unmanaged password buffers are zeroed immediately after logon. No password goes into arguments, environment variables, control files or reports.

The API’s coordinator privileges are an unverified runner prerequisite. Missing required privileges—including error 1314—block acceptance. There is no administrator-client fallback or automatic privilege grant.

For service-account ACL probes, the administrator uses DuplicateTokenEx on the running service’s actual primary token. The probe retains that identity’s security attributes; it does not substitute LocalSystem or a fixture SID.

5. Production checkpoint and controlled hosts
First checkpoint: production hosts
Start the unmodified production SCM entry points. Establish installation protection, actual identities, private-record denials, ordinary IPC, production Validator processing and containment.

Service-token probes establish access denials without replacing either production service. A clearly labelled auxiliary SQLite transaction can hold real sidecar files open to test inherited permissions; it is not presented as the production database’s transaction.

Any failure here stops progression. Controlled assertions become blocked; only collection and cleanup continue.

Controlled phase
After the production checkpoint passes:

Authority’s test host installs trace/profile hooks and calls the unchanged production service dispatcher.
Validator’s test host uses its real service identity to send predefined synthetic claims/evidence through native IPC. This tests Authority’s admission rules—not production Validator behavior.
Authority pauses only at:

First response write, after the application operation completed.
Second response chunk, after the first chunk completed.
Entry to the bounded oversized-response fallback.
The administrative coordinator creates named events. Only it can release gates; the relevant service can signal arrival and wait. Consumers/reviewers cannot control these gates.

Each pause is bounded to two seconds. Timeout records failure and releases execution; it does not manufacture a Windows error. Deadline tests use observation only, without pauses.

Record real native calls/errors, completed-operation audit counts and subsequent successful requests on all channels.

Proof of unchanged production code includes:

Source-tree comparison against baseline.
Installed source hashes before and after both phases.
Recorded helper hashes.
Checks that production function/code references were not replaced.
Controlled results support native I/O under controlled scheduling, not an uninstrumented timing reproduction. Fixture-induced integrity failures remain fixture evidence.

6. Acceptance report contract
Each assertion has these fields:

Field	Purpose
Assertion ID	Stable requirement reference
Identity and host used	Expected and independently observed SID; production, token-probe or controlled host
Expected result	Defined before execution
Required evidence	Specific observations and retained references
Outcome	Pass, fail, blocked or not executed
Every assertion starts not executed. Matrix rows expand into explicit per-role/per-operation IDs.

ID	Identity / host	Expected result	Required evidence
P01	Administrator / production deployment	Protected installation and preflight pass	Exact SHA, source/import hashes, owners/DACLs, preflight output
P02	All identities / production and token probes	Distinct actual identities; no administrator substitution	Independent token observations and launch receipts
P03	Consumers, reviewers, Validator / native probes	Private reads/modification denied	Existing-file controls, native access-denied errors, unchanged hashes
P04	Application identities / native probes	Code, configuration and SCM modification denied	Actual denied operations and descriptors
P05	Allowed/wrong clients / production IPC	Valid exchanges succeed; wrong roles/owners fail	Native replies, actual caller SIDs, authoritative records
P06	Consumer fake server / production startup	No candidate bytes sent; squatting refused	Byte counts, identity refusal, SCM outcome and successful restart
P07	Production Validator	Processes a job without private-storage access	Bound report, actual Validator SID and independent storage-denial probes
P08	Reviewer/consumer / production	Generated operations remain disabled	Approval refusal, false eligibility, direct-worker refusal without candidate code
N01	Reviewer / controlled Authority	Disconnect recovery without replay	Native error, partial-delivery counts, one committed operation, next-client success
N02	Slow client / observed native I/O	Deadline cancellation completes safely	Wait/cancel/completion/cleanup sequence and subsequent exchanges
N03	Validator/reviewers / native test clients	Wrong/replayed evidence and stale/reused challenges fail	Exact digest comparisons, refusals and unchanged record counts
C01	Coordinator	Owned services stopped within deadline	SCM state plus process-exit observations
C02	Coordinator	Owned probes, handles and gates released	Process/handle receipts; forced termination recorded as failure
C03	Coordinator	Owned services/accounts/test locations removed	Creation journal and verified absence
Any mandatory failure, blocked/not-executed assertion, missing evidence or wrong host/identity fails acceptance. Production, controlled and fixture results never substitute for one another.

7. Cleanup and retained evidence
Use a creation journal before mutations; cleanup targets only resources created by this run. Run cleanup through finally and always() steps.

Retain sanitized JSON/JUnit, checkpoint reports, hashes, ACL evidence, native errors and audit counts for seven days. Require successful evidence upload, then retain a final result index referencing its artifact ID/digest. Upload failure prevents successful acceptance.

Hard cancellation may prevent collection; such a run is not accepted.

Generated operations remain disabled regardless of results. No implementation, tests, provisioning, dispatch or temporary-worktree cleanup occurred during this revision.

---

## Final bounded feasibility check - 2026-12-19 UTC

**Status remains proposed, not implemented or deployment-accepted.** This check
used production source, existing GitHub workflow/run metadata and published
documentation. It did not execute a new workflow, install Python, provision
accounts/services, or exercise native security boundaries. The preserved proposal
above remains the review history; the clarifications below govern its next review.

### Readiness summary

| Point | Evidence and result | Remaining prerequisite |
| --- | --- | --- |
| Branch dispatch and reuse | Existing registered CI dispatched this review branch successfully; same-commit local reuse is documented | New input schema and reusable YAML have not been implemented or dispatched |
| Protected Python | A pinned official Python NuGet distribution provides a concrete installation recipe; proposed versions match successful CI logs | Archive/wheel hashes, relocated imports, native modules and unchanged preflight must be verified |
| Launch and authentication | Required native privileges and access masks are identified | Actual runner launcher privileges and query-only cross-account authentication remain unproven |
| Scheduling | Gates can preserve the existing deadline by using its remaining budget | Controlled traces must demonstrate the intended failure without harness-induced deadline exhaustion |
| Finalization | Completion, cleanup and two artifact uploads have a defined failure-closed order | No report, upload receipt or cleanup assertion has been executed |

**Conditional readiness for implementation review, not readiness for deployment
acceptance.** The three native gates are protected-root preflight, real-account
launch capability and cross-account authentication without client debug privileges.
Failure at any gate stops progression to controlled scheduling. The lock and
workflow fragments also require implementation-time validation before any
separately authorized dispatch.

### 1. Branch dispatch and same-commit resolution

Read-only GitHub queries confirmed:

- Registered workflow: `CI`, ID `347513793`, path `.github/workflows/ci.yml`,
  state `active`.
- [Run 50448789694](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50448789694):
  event `workflow_dispatch`, branch `review/lifecycle-authority-containment`,
  SHA `45e7d67ccd60909dc8bac25924b90845fb152c86`, conclusion `success`.
- This proves dispatch of the existing registered workflow on the review branch.
  It does not prove acceptance of the proposed new inputs or new workflow file.

[GitHub's manual-run documentation](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)
requires default-branch registration and repository write access. Its CLI route
supports selecting another branch with `--ref`. The future manual entry therefore
remains the registered CI, not direct dispatch of the new branch-only file.
GitHub authorizes the caller; a confirmation input cannot grant that permission.

The proposed input syntax is:

```yaml
on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:
    inputs:
      test_stage:
        type: choice
        options: [ordinary, windows-acceptance]
        default: ordinary
      reviewed_sha:
        type: string
        default: ""
      authorize_runner_provisioning:
        type: boolean
        default: false
```

The existing `test` job retains its matrix and has this guard:

```yaml
if: github.event_name != 'workflow_dispatch' || inputs.test_stage == 'ordinary'
```

The new `validate_dispatch` job runs only for `workflow_dispatch`. For acceptance,
it must fail, not merely skip, unless the repository/ref are exact, confirmation
is true, and `reviewed_sha` matches both `^[0-9a-f]{40}$` and `github.sha`.
For ordinary dispatch, acceptance-specific inputs cannot activate provisioning.
Validation inputs are passed through environment variables, not interpolated
into executable shell text.

The proposed caller-job fragment is:

```yaml
windows_acceptance:
  needs: validate_dispatch
  if: >-
    github.event_name == 'workflow_dispatch' &&
    inputs.test_stage == 'windows-acceptance' &&
    github.repository == 'Alan-VZ/universal-agent-control-plane' &&
    github.ref == 'refs/heads/review/lifecycle-authority-containment' &&
    inputs.authorize_runner_provisioning == true &&
    inputs.reviewed_sha == github.sha
  uses: ./.github/workflows/windows-deployment-acceptance.yml
  with:
    reviewed_sha: ${{ inputs.reviewed_sha }}
    authorize_runner_provisioning: ${{ inputs.authorize_runner_provisioning }}
```

The callee declares `on.workflow_call.inputs.reviewed_sha` as required `string`
and `authorize_runner_provisioning` as required `boolean`, and repeats the
repository/ref/SHA/confirmation checks before any mutation. Neither workflow
inherits secrets; permissions remain `contents: read`.
[Local reusable workflows resolve from the caller's same commit](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows#calling-a-reusable-workflow).
The `uses` path is literal, without a branch suffix or expression.

Both callee jobs check out with `ref: inputs.reviewed_sha`,
`fetch-depth: 0` and `persist-credentials: false`, then require
`git rev-parse HEAD` to equal that SHA. The production source tree must match
baseline `45e7d67ccd60909dc8bac25924b90845fb152c86`.
The callee's native job uses `needs: fixtures` and `if: always()` so a fixture
failure can produce a blocked report; its first guard prevents provisioning
unless `needs.fixtures.result` is `success` and the repeated checks pass.

**Unresolved:** these are proposal fragments, not validated workflow files.
Server acceptance of the new branch input schema awaits an authorized run.
Rejection must remain visible; do not register it through an automatic push
trigger, merge to `main`, or another dispatch mechanism.

### 2. Reproducible protected Python recipe

Replace the unspecified interpreter-copy step with the official x64
[Python NuGet package, version 3.12.10](https://www.nuget.org/packages/python/3.12.10).
[Python documents this distribution for CI/build systems](https://docs.python.org/3.12/using/windows.html#the-nuget-org-packages).
Its versioned archive is:

`https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg`

During authorized implementation, verify and pin the archive SHA-256 before
dispatch. During the runner job, verify that hash before extraction and copy the
package's complete `tools` installation to `C:\Program Files\UACP\Python`.
Do not use a virtual environment, links to the hosted tool cache, an editable
installation, a Store installation, or machine-wide Python registration.

Do not assume this distribution supplies pip. Bootstrap only from a separately
hash-locked pip wheel using the target interpreter; the bootstrap wheel must be
under the installation root. Install locked dependencies and the locally built
UACP wheel offline with that interpreter. This ensures generated console wrappers
target the protected executable rather than an external build interpreter.
No bootstrap, package installation or permission repair occurs during service
startup. Seal code, libraries and dependencies before enabling test actors.

Before service startup, collect target `sys.version`, `sys.executable`,
`sys.prefix`, `sys.base_prefix`, `sys.path`, isolation flags and native import
origins using `-I`. All Python import paths must remain beneath the fixed
installation, exactly as unchanged production preflight requires. Verify native
imports including `win32security`, `win32file`, `servicemanager` and SQLite.
Compute the configured validator toolchain digest from this installed runtime.

The successful Windows 3.12 job `155661947216` recorded Python `3.12.10` and:

| Package | Confirmed version |
| --- | --- |
| pywin32 | 312 |
| mcp / mcp-types | 2.4.0 / 2.4.0 |
| fastapi | 0.168.3 |
| pydantic / pydantic-core | 2.14.4 / 2.50.5 |
| pytest | 8.4.2 |
| uvicorn | 0.58.0 |

The NuGet distribution matches the interpreter version, not a demonstrated
byte-for-byte match to Actions' interpreter. Record its actual archive/executable
hashes and the rolling `windows-2025` image version.

The proposed `requirements.lock` must enumerate every transitive runtime,
fixture and build requirement with `==` pins and real SHA-256 wheel hashes.
Hash-required, wheel-only download and offline installation follow
[pip's all-or-nothing hash checking](https://pip.pypa.io/en/stable/topics/secure-installs/).
Pin build tools before building the project wheel without build-isolation
downloads; record its source SHA and wheel hash in the installation manifest.
Reconcile installed versions and run `pip check`; `pip freeze` alone is not a
lock. No archive, wheel set or lock hashes were downloaded/validated in this check.
Exact pip/build-tool versions are not established by the cited installation
line; they must be explicitly selected and hash-locked before dispatch.

**Unresolved:** actual NuGet layout/native imports after relocation, complete
locked artifacts and root/ancestor security descriptors. If an ancestor is owned
by a principal outside production's allowed set, including a trusted OS owner,
retain the refusal and block acceptance. Do not change `C:\` or
`C:\Program Files` ownership/ACLs to obtain a pass.

### 3. Launcher privileges and authentication permissions

[CreateProcessAsUserW](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessasuserw)
normally needs `SeIncreaseQuotaPrivilege` and may need
`SeAssignPrimaryTokenPrivilege`. Its target primary-token handle requires
`TOKEN_QUERY | TOKEN_DUPLICATE | TOKEN_ASSIGN_PRIMARY`; the API also requires
access to the caller's primary token for duplication/impersonation.
[Interactive LogonUserW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-logonuserw)
requires the account's interactive logon right. Administrative membership alone
does not demonstrate every prerequisite.

The coordinator may temporarily enable only already-held required privileges,
record that action and restore their prior state. It must not add account rights,
change local policy, substitute a caller token, or fall back to another launcher.
Error 1314, a refused logon right or failed identity verification blocks the
production checkpoint. Successful `CreateProcessAsUserW` return is insufficient:
verify the suspended child's actual token, resume it, and require probe completion.

Keep the explicit `bInheritHandles=FALSE`, non-inheritable token/process/thread
handles, zero standard-handle fields, no `STARTF_USESTDHANDLES`, explicit Unicode
environment and noninteractive desktop behavior. Do not alter interactive
desktop permissions or load a user profile. Marshal the `SecureString` password
only into the temporary native logon buffer and zero/free it in `finally`.
Record API errors and handle cleanup without recording credentials.

For server authentication, unchanged code requests:

- `PROCESS_QUERY_LIMITED_INFORMATION` (`0x1000`) on Authority's process;
- `TOKEN_QUERY` (`0x8`) on its primary token.

Explicit administrative provisioning may grant only those masks to configured
client SIDs on the current process/token objects, not on `TokenDefaultDacl`.
Reapply the declared query-only setup after each authorized Authority restart,
before starting Validator/clients; it is not service self-repair. Retain the
object descriptors and verify clients cannot request duplication, assignment,
write/control or process-handle duplication.

[OpenProcessToken's documentation](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-openprocesstoken)
also cautions about different-account/elevated-process access and debug privilege.
Therefore the query-only ACL proposal is **not established as sufficient**.
Allowed clients must authenticate the actual Authority process without
`SeDebugPrivilege`. Failure blocks acceptance; do not grant debug privileges or
weaken server authentication. Any necessary product correction requires separate
review and is outside this document-only check.

### 4. Gates and the production five-second deadlines

Use the unchanged monotonic deadline in `write_frame`; never modify its local
value, replace the clock or restart its five-second budget.

- **First response:** pause at `write_frame` entry before its deadline is created,
  after the application operation completed. This adds controlled response
  latency, not a production deadline extension.
- **Oversized fallback:** pause at the second `write_frame` entry for the bounded
  fallback. The oversized attempt failed before writing or creating a deadline.
- **Partial response:** use a Python line-trace gate in `write_frame`, at
  `remaining = deadline - time.monotonic()` for the second loop offset, before
  that assignment executes. Read the frame's existing deadline. The wait cap is
  the smaller of two seconds and the remaining budget minus a 250 ms scheduling
  margin. If no safe budget remains, do not wait; mark the case blocked by the
  harness. Production then recalculates its remaining timeout after release.

Do not pause at `WindowsSecurity.write` entry or at the subsequent call line:
production has already calculated the relative `remaining` argument there.
Waiting at either point would pass a stale timeout and could extend native I/O
beyond the original deadline. Identify the trace line from the verified function
source/code, not an unchecked hardcoded line number. Install tracing for the
actual listener threads; a hook on the coordinator thread alone proves nothing.

Only the administrator can release gates; the relevant service can signal arrival
and wait. Events have explicit owner/DACLs, unique run/case names and bounded
waits. Client-close coordination is separate from service-release permissions.
Prelaunch/verify the peer before arming a gate to avoid account startup consuming
the wait budget.

Record original deadlines, gate entry/exit times, wait caps, actual native
call/return/error observations, delivered-byte counts and committed-operation
IDs. A gate timeout is a harness failure, not an injected Windows exception.
Budget exhaustion or tracing interference makes the intended assertion blocked;
it cannot be counted as a reproduced product disconnect defect. Do not replay the
application operation to salvage that case.

Deadline cases have no pauses. Observation must establish actual pending I/O,
cancellation request, completion collection and cleanup ordering, not infer those
facts merely from elapsed time or a successful second client.
Production failures remain failures; absence of attributable native evidence
blocks the corresponding claim.

Retain the production checkpoint before reconfiguring either test-only SCM host.
Capture production-source hashes before/after each phase, compare the source tree
with the baseline, and verify expected function/code references were not replaced.
Record helper hashes separately. Instrumented results remain `controlled_native`;
they never populate an uninstrumented production assertion.

### 5. Evidence finalization and final status

Use the following order; no earlier checkpoint alone grants acceptance:

1. Complete tests, assigning every mandatory assertion a terminal outcome.
   Capture sanitized native traces, actual identity observations, source hashes,
   selected audit counts and record digests while services/state still exist.
   Store captured evidence outside locations scheduled for deletion.
2. Run cleanup from the creation journal, even after test failure. Evaluate C01
   (service stop), C02 (process/handle/gate release) and C03 (owned-resource
   removal) separately. Forced termination does not turn a failed graceful-stop
   assertion into a pass.
3. Generate JSON/JUnit after cleanup, using captured evidence and verified cleanup
   outcomes. Missing/duplicate assertion IDs, wrong host/identity, missing proof,
   or any mandatory fail/blocked/not-executed outcome makes acceptance ineligible.
   Report-generation failure must remain a failed job, not an empty passing report.
4. Upload the evidence bundle with `if: always()`, seven-day retention and
   `if-no-files-found: error`. Require successful action outcome and nonempty
   artifact ID/digest. Upload available failure evidence without changing failure
   outcomes.
5. Generate a final result index referencing that immutable evidence artifact,
   the fixture artifact, exact source SHA and assertion/cleanup outcomes. Upload
   the index separately; it does not claim its own artifact ID/hash.
6. Evaluate the final workflow gate only after both required uploads succeed.
   Require passing fixtures, all mandatory native/cleanup assertions, complete
   evidence, and successful evidence/index upload. Publish both upload receipts
   in the final job summary. Any prior failed step remains failed; `always()`
   reporting must not mask it.

The pre-upload report describes assertion eligibility, not final workflow
acceptance. Hard timeout/cancellation, unavailable final evidence, failed cleanup
or either failed upload prevents acceptance, even if production tests passed.
Neither the service's `deployment_accepted` flag nor any generated-operation gate
is changed by an external report.

### Necessary proposal clarifications recorded

- Specify the pinned NuGet distribution instead of an unspecified interpreter copy.
- Treat launcher privileges and query-only cross-account authentication as explicit
  native blockers, not consequences of running an administrator job.
- Make partial-write gates fit the remaining deadline and classify harness
  interference separately.
- Finalize acceptance after verified cleanup and both artifact uploads, with no
  circular artifact receipt or success-shaped failure fallback.

No implementation, commit, push, account/service provisioning, local service
startup, workflow dispatch, or generated-operation re-enablement was performed.
