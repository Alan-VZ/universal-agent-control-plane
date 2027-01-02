# Testing UACP on GitHub Actions

> Historical and isolated runner commands below assume their specified interpreter.
> For local development follow the [project launcher](ENVIRONMENT.md).
> Keep permission-changing tests on authorized disposable runners.

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

GitHub Actions gives this public repository disposable Windows and Linux test
machines without running a VM on the developer's laptop. It is suitable for
automated tests and short-lived deployment experiments. It is not a permanent
UACP service host or an interactive remote desktop.

## Verified access and first live run

On 2026-12-19 UTC, the existing GitHub CLI login for `Alan-VZ` successfully:

- Read repository metadata and confirmed that the repository is public and the
  account has `ADMIN` permission.
- Read the committed CI workflow and manually dispatched it on `main`.
- Retrieved job status from GitHub's API.

The local network sandbox initially prevented API access and made `gh auth status`
report an invalid login. Retrying with permitted external network access succeeded;
no credential replacement was needed. A network failure alone is not evidence
that the user's GitHub credential is invalid.

First live test:

- [Run 50441353511](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50441353511)
- Commit: `c770b262154c32d7e1d6056f1fe15d1159c9a6de`
- Workflow: `.github/workflows/ci.yml`; event: `workflow_dispatch`.
- Matrix: Windows and Ubuntu, each with Python 3.10, 3.12 and 3.13.
- Result: **all six jobs passed**, with **58 tests passed per job** (348 test
  executions across six environments, not 348 distinct tests). Python 3.10
  jobs reported one warning each; no failing tests were reported.
- Windows used Server 2025, image `windows-2025-vs2026`, version
  `20261213.340.1`. Ubuntu used image `ubuntu-26.04`, version `20261214.36.1`.
- Full job logs were retrieved successfully. The artifact API returned zero
  artifacts: that historical workflow did not upload separate test reports.

**This run tests committed code, not the current local working directory.** The
authority/lifecycle implementation files were still uncommitted locally at
dispatch. A successful run cannot establish acceptance of those files, service
provisioning, real-account isolation, or restricted worker execution.

### Published Authority correction: ordinary CI only

[Run 50448789694](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50448789694)
manually tested `review/lifecycle-authority-containment` at
`45e7d67ccd60909dc8bac25924b90845fb152c86`.

| Environment | Python | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- |
| Windows | 3.10 / 3.12 / 3.13 | 155 each | 0 | 0 |
| Ubuntu | 3.10 / 3.12 / 3.13 | 151 each | 0 | 4 each |

All six jobs succeeded: 918 passing test executions, no failures and 12 expected
Windows-only skips. The 3.10 jobs had one warning each; 3.13 had 117 deprecation
warnings each. This SHA contains the reviewed Authority/containment corrections,
not the new acceptance infrastructure or separate-account deployment evidence.

## Authorization

| Operation | Access needed |
| --- | --- |
| Browse this public repository and public workflow metadata | Public read access; some log/artifact operations require sign-in |
| Manually run CI | Signed-in account with repository write access and an enabled workflow with `workflow_dispatch` on the default branch |
| Dispatch through a fine-grained token | Repository access plus Actions write permission |
| Change workflow/source files | Repository write access and credential permission to modify the relevant files/workflows; branch protections still apply |
| Provision test accounts/services inside a runner | A reviewed workflow/script using runner privileges; distinct from GitHub repository permissions |
| Provision services on the user's computer | Separate explicit authorization; a cloud test does not authorize local provisioning |

The existing CLI credential was sufficient for this test. Its observed scopes
include `repo` and `workflow`; these are an observation, not a recommendation to
give every future client broad permissions. No token value belongs in this guide,
workflow logs or test artifacts. Prefer repository-scoped, least-privilege access
for a dedicated automation identity.

GitHub documents [manual workflow authorization](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)
and [workflow dispatch API permissions](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event).

## What can be loaded and run

The first live CI run checked out its selected Git commit, set up Python,
installed the project with `python -m pip install -e ".[dev]"`, and executed
`python -m pytest`.
This exercises source checkout, dependency downloads, package installation and
test execution on actual hosted machines.

The published review-branch CI explicitly installs `.[dev,windows-service]`
on Windows and `.[dev]` on other platforms. Windows impersonation fixtures fail,
rather than silently skip, when pywin32 is missing. Run 50441353511 did not test
that workflow correction or the new transport implementation; run 50448789694
did, at the exact SHA above. Neither ordinary run establishes native deployment
acceptance or tests the newly implemented acceptance infrastructure.

Additional reviewed workflows can load repository fixtures and scripts, install
declared dependencies, run PowerShell/Python commands, and upload selected reports
as artifacts. They can start temporary local processes for CLI, MCP, HTTP and
named-pipe integration tests. The runner's `localhost` refers to that cloud
machine: it cannot reach the laptop's LM Studio at `127.0.0.1:1234` or Playpen at
`127.0.0.1:8765` through those addresses.

No model inference is necessary for UACP's authority/transport tests. Large model
downloads, GPU inference, provider keys and paid API calls are outside this test.
No scanner was run by this first workflow. Adding a scanner requires checking
its dependency, network, privacy and provider requirements separately.

For public repositories GitHub currently documents standard Windows runners with
4 CPUs, 16 GB RAM and 14 GB SSD. Standard public-repository runner compute is free;
private repositories, larger runners and storage have separate billing rules.
Do not assume that every GitHub product is free. See the
[hosted runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
and [Actions billing guidance](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

Each ordinary hosted Windows/Linux job gets a fresh VM. Keep required evidence in
logs or deliberately uploaded artifacts; do not depend on the machine surviving
the job. Cache contents are performance aids, not trusted approval evidence.

## Run and inspect the current CI

In the browser, open [CI](https://github.com/Alan-VZ/universal-agent-control-plane/actions/workflows/ci.yml),
choose **Run workflow**, select the intended branch, and run it. Expand each job
and its **Run tests** step to see failures and the pytest summary.

Equivalent PowerShell commands, usable from any directory:

```powershell
gh auth status
gh repo view Alan-VZ/universal-agent-control-plane --json isPrivate,viewerPermission
gh workflow view ci.yml --repo Alan-VZ/universal-agent-control-plane --yaml
gh workflow run ci.yml --repo Alan-VZ/universal-agent-control-plane --ref main
gh run list --repo Alan-VZ/universal-agent-control-plane --workflow ci.yml --event workflow_dispatch --limit 5
```

After identifying the new run ID:

```powershell
gh run view RUN_ID --repo Alan-VZ/universal-agent-control-plane
gh run view RUN_ID --repo Alan-VZ/universal-agent-control-plane --log-failed
gh run view RUN_ID --repo Alan-VZ/universal-agent-control-plane --log
```

Replace `RUN_ID` with the actual number. Check the run's commit SHA before
interpreting its result. To test new local changes, first put the reviewed changes
on a remote branch and run that branch; merely editing files on the laptop does
not change a GitHub job. Do not bundle unrelated working-tree changes into a test
commit. The Pages deployment workflow is separate from CI and is not needed here.

## UACP native acceptance: failed attempt, deployment blocked

Use ordinary CI for regressions. The [Windows acceptance guide](UACP_WINDOWS_ACCEPTANCE.md)
documents the implemented same-commit reusable workflow, real-account coordinator,
native probes, test-only SCM hosts, hashed dependency lock and report contract.
Native run [50680102999](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50680102999)
tested `a4f46bc29f070c8271165d7f34a2ffd2d617cd94` but did not reach P01 or the new
Windows-ancestor policy. It stopped first because the fixture and coordinator source
guards compared the reviewed source against historical baseline
`45e7d67ccd60909dc8bac25924b90845fb152c86`, rejecting the intended ancestor-policy
source change before fixture execution. Native finalization then reached an evidence
directory that had not yet been protected and correctly refused its inherited
`S-1-3-0` mutation ACE. The downloaded evidence contains only collection-failure and
index artifacts; no native observations or cleanup report are available, and cleanup
is not verified by this attempt. The harness correction keeps the historical baseline
separate from a pinned approved production source revision
`a4f46bc29f070c8271165d7f34a2ffd2d617cd94`, initializes and verifies a narrow
task-owned evidence location before early refusals, and retains full PowerShell
runtime metadata. It does not change production Authority policy or authorize a rerun.
The admission helper is top-level and runs before evidence initialization. Final
evidence writes are gated by successful admission and successful initialization;
a failed admission cannot create or modify an evidence directory, including a
pre-existing directory supplied by a caller.
Ordinary-CI run [50687275091](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50687275091)
failed all six matrix jobs before PR 4 could merge. Ubuntu 3.10/3.12/3.13 each
reported one pinned-inventory test failure because the approved historical commit
was absent from the shallow PR checkout. Windows 3.10/3.12/3.13 also exposed
extracted-finalization bootstrap state that omitted new provenance variables.
The retained Windows diagnostics are separate ordinary-CI evidence, not native
deployment evidence. The correction makes history-complete ordinary test
checkouts and explicit pinned-commit verification mandatory, and initializes
extracted script state from coordinator AST assignments. Native acceptance remains
skipped and disabled for this run.
Native run [50699513812](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50699513812)
passed dispatch and all 342 fixtures, then failed at process/token query-ACL setup.
The retained P01 evidence shows protected installation and pinned/source/preflight
checks completed. `QueryRights` changed the Authority process DACL before
`OpenProcessToken(..., 0x60008)` returned access denied `winerror=5`. The current
evidence records coordinator identity/privilege names, but not privilege enabled
state or the process/token DACL before/after descriptors. Cleanup removed the
Authority/Validator services, five accounts and four run roots. These cleanup
results do not establish deployment acceptance.
Ordinary-CI run [50691532007](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50691532007)
then showed a cross-platform test dependency defect: all three Windows jobs passed
399 tests, but each Ubuntu job reached the pinned inventory test and failed when
`source_snapshot()` imported `win32security`. The correction separates a
platform-independent package `.py` inventory from Windows-native snapshot metadata.
The pinned-source regression now calls the shared inventory directly; it remains
active on Ubuntu and Windows and a fresh subprocess refuses Windows-only imports.
An earlier separately authorized [native run 50577883333](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50577883333)
tested `8952b57830ebc1a908f35c210dd5369c59436026`. Its fixture job passed with 283
tests; native acceptance failed at `P01-install` during `support_checks`, before
publication. The observations contain one failed mandatory assertion, 46 blocked
downstream assertions and three passed cleanup assertions. Cleanup reported no
errors and verified both services, five temporary accounts and four roots absent.
The evidence supports, but does not prove, a setup-order conflict: the coordinator
grants Authority state mutation access before publishing `authority.json`, and the
publication helper refuses untrusted directory mutation grants. The retained
failure does not identify its checked path or ACE. The three uploaded artifacts
and the local-only correction status are documented in the acceptance guide.
Local validation of the uncommitted correction then ran the 51-case PowerShell
selection under Windows PowerShell 5.1.26100.9818 and PowerShell 7.7.0 (45 passed,
six failed per runtime, zero skipped), plus the wider focused regression suite
(276 passed, 12 failed, zero skipped). Five failures per runtime are required-owner
or ACL-lifecycle cases that stop at staged security, including Win32 1307. The
reordered case now establishes the exact administrative-only descriptor using
the coordinator's extracted protection helper, but local owner-setting is refused
at `protecting_administrative_state_root` before the writer is invoked. See the
acceptance guide for the test contract and phase breakdown.

The latest ordinary CI, [run 50587891955](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50587891955),
passed dispatch validation and all six matrix jobs; native acceptance was skipped.
The next separately authorized [native run 50588730880](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50588730880)
tested `9b35b975b3c24a1296474cd086dab2026ec3aa2c`. Its 288 fixtures passed;
native acceptance failed at `P01-install` during configuration preflight, after
the configuration was published and protected. `load_config()` checked the
configuration's parents and rejected `C:\`, owned by TrustedInstaller in the
retained descriptor. The later `verify_deployment()` parent walk also includes
`C:\Program Files`, whose retained descriptor has a direct TrustedInstaller
Full-Control ACE. The emitted error omitted a path; this localization comes from
the path-check order and captured owner/DACL records, not from an explicit path
in the error. This differs from run 50577883333's earlier writer refusal. The
latest run had one failed, 46 blocked and three passed cleanup assertions; all
11 journalled resources were absent and cleanup reported no errors. Its artifacts
and hashes are recorded separately in the acceptance guide.

The local fixed-ancestor policy correction is synthetic-test validated only; no
hosted run has tested it. It allows only exact fixed Windows ancestors, keeps
TrustedInstaller out of UACP application ownership/writer policy and preserves
strict UACP path checks. No system ACL repair or generated-operation enablement
is part of this correction.
At `48726bbd10df81208e2a2aee7e4c4f45a82881ca`,
[ordinary run 50513517850](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50513517850)
passed all six matrix jobs.
[Native run 50514202658](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50514202658)
was separately authorized and failed at that exact SHA. Its 166 fixtures passed,
but journal replacement failed before protected Python, accounts/services and
native checks. Repeated failure during finalization prevented retained cleanup
and observation reports; cleanup is unverified. Failure artifacts uploaded and
the final gate refused acceptance. This is a harness defect, not evidence about
production authorization. See the acceptance guide for artifact references.

The null-string and independent-finalization correction was published at
`5300ccdfa27e210df5814b9f96360969a2095688`.
[Ordinary run 50527639543](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50527639543)
failed every Windows job (233 passed, three failed each) and passed every Ubuntu
job (220 passed, 16 Windows-only skips each). `validate_dispatch` passed and
`windows_acceptance` was skipped. Each 3.10 job reported one warning; each 3.13 job
reported 117 deprecation warnings.

Two Windows PowerShell 5.1 cases failed standard-command loading (`Get-Acl` and
`Get-FileHash`); the inherited mixed-version module environment was independently
reproduced. A distinct PowerShell 7 descriptor-preservation failure did not retain
before/after ACL evidence and remains unexplained. Local passes under a clean
environment do not override these cloud failures.

The helper-launcher correction and ACL diagnostics were published at
`78297caa5a5e3f67b524e16079e8ef1e6a595e2e`.
[Ordinary run 50532282966](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50532282966)
passed every Ubuntu job (220 passed, 28 skips each) but failed every Windows job
(246 passed, two failed each). Each 3.10 job reported one warning; each 3.13 job
reported 117 warnings. Dispatch validation passed; native acceptance was skipped.
The module-loading failures were resolved. Both PowerShell runtimes failed the
unchanged permission assertion, with complete four-generation descriptors.
Generation 1 added explicit allow ACEs alongside the original inherited ACEs;
owner/group/protection stayed unchanged. This is not merely the already-normalized
auto-inherited metadata and does not establish unauthorized access.

The diagnostic lifecycle extension exercises ordinary inherited files,
protected parents with inheriting files, and explicitly protected files. Direct
replacement, the actual uninstrumented writer and the AST-instrumented copy are
labelled separately. Original executable tokens and operation/argument order
must match; hashes alone are insufficient. Captures precede strict comparisons,
and owner-write errors or missing evidence remain failures.
Synthetic-SID parent-grant removal reports ACE persistence, not token-based
effective access. Cleanup touches only confirmed pytest-owned case directories;
no elevation, unrelated ACL changes, descriptor repair or acceptance relaxation
is permitted. See the acceptance guide for phase captures, limitations and the
local command that retains successful diagnostics. Independent review accepted
publication and one ordinary-CI investigation run, not a passing correction.
That run and its evidence-retention gap are recorded below.
Copilot's local focused validation produced **198 passes and six explicit failures**, with
no skips: the 190 prior cases and eight new negative regressions passed. Direct
replacement completed every layout/generation on both runtimes, with no ACE
duplication or synthetic-grant persistence. Both writer controls failed at the
unchanged owner-persistence write; later generations remained blocked.
Administrators ownership was refused for inheriting files; protected files
reported missing `SeSecurityPrivilege`. All 18 normal owned cleanups succeeded.
These are local privilege limits and bounded filesystem observations, not a
resolution of the cloud failure or successful protected deployment acceptance.
Independent review separately reported **eight passed, six failed, 93 deselected**
for the new cases only, not a full-suite rerun. Its retained inherited-layout
`diagnostic.json` was inspected: direct replacement and both writer variants
completed all three generations without a recorded operation exception, but the
owner remained the original user and failed the Administrators postcondition.
This differs from Copilot's generation-1 exceptions and blocked later generations.
Retain the two observations separately; neither establishes a single cause or
justifies changing ownership behavior. Successful command return is not sufficient
evidence of a successful descriptor postcondition.
Another native dispatch/provisioning run
requires separate authorization after independent review; do not rerun the
unchanged failed commit. Ordinary
push/PR/manual-default runs never provision.

### Writer integration checkpoint

The coordinator's `Write-UacpJson` now uses the shared native publication helper;
tests extract the actual writer and embedded native source. The writer explicitly
reports `not_published`, `published` or `indeterminate`, and does not repair or
roll back a destination after publication. Managed paths require the
Administrators owner; no local managed-owner success was observed. See the
[integration result and limitations](UACP_WINDOWS_ACCEPTANCE.md#writer-integration-checkpoint-local-only)
and the [historical helper contract](UACP_WINDOWS_ACCEPTANCE.md#isolated-publication-checkpoint-writer-integration-not-authorized).

The complete 49-case PowerShell-focused selection ran under Windows PowerShell
5.1.26100.9818 and PowerShell 7.7.0. Each runtime reported **44 passed, five
failed, zero skipped**. On both, the required-owner proof and integrated
managed-owner test failed at `Prepare`/`stage` with Win32 1307 and no publication.
Three lifecycle-layout tests also stopped during generation 1 staging for the
same owner-setting prerequisite; raw direct-replacement controls completed.
There were no unexpected directory-trust refusals. The five failures per runtime
are explicitly detailed in the acceptance guide; no assertion was weakened and
no permissions were changed. Native acceptance remains blocked.

Nested retention probes create a fresh child directory and minimal `pytest.ini`.
Their invocation specifies child cwd, `-c`, `--rootdir`, `--confcutdir`, an
explicit fresh child-owned `--basetemp`,
`--noconftest`, the explicit helper plugin and the exact generated test node.
Child `PYTEST_ADDOPTS`, `PYTEST_PLUGINS` and stale `PYTEST_CURRENT_TEST` are removed;
entry-point plugin autoload is disabled. Normal output capture and deliberate
exit codes 0/1 remain mandatory; collection errors still fail. Tests cover both
clean and contaminated inherited environments without touching drive-root
junction permissions.

Raw replacement characterization and mandatory writer security regressions have
different responsibilities. An exactly recognized raw duplication is reported,
not mistaken for a corrected writer or native acceptance. Unexpected raw
behavior, native operation failures and invalid/missing evidence still fail.
The subsequent local writer integration is documented below; it does not change
the native acceptance gate.

To run the complete PowerShell-focused selection separately under both runtimes,
make both executables available on process-local `PATH`, set the isolated
worktree's `src` on process-local `PYTHONPATH`, and use a distinct fresh
diagnostic base for each command:

```powershell
python -m pytest tests\windows_acceptance\test_acceptance_assertions.py -k "powershell and not pwsh"
python -m pytest tests\windows_acceptance\test_acceptance_assertions.py -k "powershell and pwsh"
python -m pytest tests\windows_acceptance\test_acceptance_assertions.py::test_raw_characterization_rejects_unknown_ace_variations
```

The two runtime selections each contain 49 cases and include the integrated
writer, native proofs, raw characterization, lifecycle controls and nested
retention probes. The eight strict raw ACE mutation cases are runtime-independent.
All eight mutation cases passed in the separate Python-only run.
Native records, linked raw assessments and twelve separately identified
nested-retention datasets use the dedicated diagnostic directory. Nested context
records bind parent test/runtime/outcome, generated-source and raw-record hashes;
they survive parent case cleanup. This local validation does not require an
artifact upload or authorize publication, dispatch or native acceptance.

### Ordinary ACL diagnostic artifacts (not native evidence)

[Run 50539003875](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50539003875)
tested `c2882e7147e71c13ae7f553ca95ccba6d29b21f2`. Each Windows job reported
**260 passed, two failed, zero skipped**; each Ubuntu job reported **220 passed,
zero failed, 42 skipped**. The two Windows failures remained the original
replacement test, one per PowerShell runtime. All 14 new diagnostic cases passed,
but normal pytest capture suppressed their successful records and no artifacts
were retained. The raw original records showed generation-1 duplication; without
successful lifecycle records, the differing starting conditions remain unknown.
Dispatch validation passed; native acceptance was skipped.

The approved retention change adds a Windows-only `always()` upload to ordinary
CI, with `if-no-files-found: error` and three-day retention. Its exact path is
`runner.temp\uacp-ordinary-diagnostics-<run-id>-<attempt>`; it does not upload
the wider temporary directory or pytest workspace. Artifact names include
OS, Python version, run ID and attempt. The normal `python -m pytest` step
keeps its exit status; uploading diagnostics never converts failed tests to passes.

Raw subprocess JSON is saved unchanged before assertions. Separate metadata and
`manifest.json` bind records to expected test/runtime/record combinations and
record/source hashes, detect missing/duplicate/mismatched identities, and distinguish
complete from partial observations. Malformed diagnostics and retention errors
remain explicit failures; other valid records survive. A full Windows job expects
two original records, four untouched controls (direct/instrumented in both runtimes)
and six lifecycle records (three layouts in both runtimes). Negative/nested fixtures
cannot substitute for these twelve identities; targeted selections are identified.

The new untouched controls do not set parent ACLs, add synthetic grants or change
ownership before captures. Their filename, directory shape, initial creation and
three replacements match the original setup; read-only observations and cleanup
are documented differences. Existing layouts retain parent snapshots before setup,
after protection where applicable, and after the synthetic grant. Compare these
raw inheritance/control flags and ACEs, then the first differing replacement/owner
phase and generation. Parent-ACL setup is a hypothesis, not a proven cause.
Synthetic ACE persistence is not demonstrated token-based effective access.

For local evidence, set `UACP_TEST_DIAGNOSTICS_BASE` to a fresh task-owned directory,
make both PowerShell runtimes available on the process PATH, and run:

```powershell
python -m pytest tests\windows_acceptance\test_acceptance_assertions.py
```

Local records use `uacp-ordinary-diagnostics-local-1` beneath that base; by default
they use a sibling directory under pytest's session temporary root. No `-s` is
required. Nested pytest regressions use normal capture and verify both passing
and deliberately failing assertion retention. See the
[acceptance guide](UACP_WINDOWS_ACCEPTANCE.md#ordinary-ci-evidence-gap-and-durable-retention)
for the comparison plan and limitations. Local validation did not publish the
patch; the subsequent publication authorization is recorded below. Native
acceptance stays blocked, with no writer or production change.

Local validation of the retained-evidence patch produced **217 passed, six failed,
zero skipped, zero errors** (223 cases; JUnit duration 77.701 seconds).
All 19 new retention/control cases passed separately. Twelve primary identities
and sixteen labelled auxiliary records survived normal output capture, with no
identity/retention errors; six lifecycle records remain partial after explicit
owner-setting exceptions. Both runtimes' untouched controls preserved their
three inherited grants across all replacements and completed cleanup. Local
parent/grant setup changed starting inheritance metadata, but this does not
explain the hosted duplication. The independent retained-owner/no-exception
probe remains a separate observation. Parsing/ScriptAnalyzer, actionlint,
documentation links and whitespace passed. Artifact upload has not been cloud
validated; no publication or further dispatch is authorized or performed.

Independent retention review subsequently authorized diagnostic publication and
one ordinary-CI evidence run. Its targeted result was **18 passed, one failed,
107 deselected**, not a full-suite rerun. PowerShell 7.7.0's instrumented
untouched-parent control failed at generation-1 `File.Replace` with
`Unable to remove the file to be replaced.` Initial creation and `before_replace`
survived in the raw record; the manifest recorded nonzero status and incomplete
observations with no identity/retention errors, and cleanup succeeded. The supplied
record and hash were inspected unchanged; see the
[independent review entry](UACP_WINDOWS_ACCEPTANCE.md#independent-retention-patch-review).
This unresolved operation failure is separate from ACL duplication and owner-setting
failures. Do not attribute a cause, skip, repair or weaken assertions. Retrieve
diagnostic artifacts from every Windows job regardless of test outcome; native
dispatch, provisioning, merge and generated-operation enablement remain unauthorized.

For a separately authorized future run, retain these unchanged requirements:

1. Check out the exact reviewed implementation commit and record the image,
   Python, dependency and toolchain versions. Prefer an explicit supported
   Windows image label for repeatable deployment tests.
2. Install the complete hashed Windows/Python 3.12.10 lock and exact project
   wheel in the protected NuGet runtime, not an editable environment or external
   base interpreter. Missing native imports/preflight prerequisites block the run.
   Ordinary CI continues using its existing platform-specific extras.
3. Create separate Authority/Validator service identities and five temporary
   standard accounts: two consumers, two authorized reviewers and one identity
   absent from every application role. Journal all account roles/SIDs and verify
   their removal during cleanup. Use protected test roots and follow the
   [authority deployment plan](UACP_AUTHORITY_DEPLOYMENT.md), not fixture SIDs.
4. Exercise real client/server identity authentication, role-specific startup,
   denied private-state access, bounded frames, oversized-response recovery,
   exact evidence binding and rejection of forged or stale claims. Include the
   connection-failure acceptance checks below. Before controlled scheduling,
   require reviewer B's specific rejection of A's exact valid challenge,
   unchanged decision records/unconsumed challenge, then A's successful use.
   Independently require native connection denial for the unconfigured account
   on submission, reviewer and validator channels. These mandatory assertions
   cannot be replaced by configured wrong-role tests or counted as passed if
   missing, blocked or unexecuted.
5. Confirm that generated approval, publication and execution still refuse.
   Do not add a CI-only override or treat incomplete scanning as approval.
6. Capture live evidence, verify cleanup, validate JSON/JUnit, upload immutable
   evidence and the final index, then evaluate final status. Missing proof, failed
   cleanup or failed upload cannot yield acceptance. Bound job/probe deadlines.

Windows hosted jobs run as administrators with UAC disabled. Therefore a test
executed only as the default runner account does **not** prove that an ordinary
consumer or Validator cannot access Authority records. Negative tests must
actually run under the intended restricted identities. Fixture tests and mocked
Windows calls remain useful but must be labeled separately from deployment tests.

### Connection-failure acceptance checks

Run these only in the separately authorized disposable Windows deployment job:

- As an allowed non-administrator client, disconnect during ordinary response
  delivery, after partial delivery, and while receiving the oversized-response
  fallback. Confirm Windows broken-pipe/closing/disconnected-peer errors close
  only the affected connection.
- Exhaust connection read/write deadlines. Confirm pending I/O cancellation
  completes, the affected handles close, and no application or partial response
  is retried. Exercise a disconnect during deadline cleanup too.
- Have a second client obtain a successful response, and probe submission,
  reviewer and validator channels to confirm the shared service did not stop.
- Record operation IDs, invocation counts and completed state before/after the
  failure. A lost response must not replay or roll back completed record work.
  Do not treat missing delivery as evidence that an operation never committed.
- Preserve the fatal identity-cleanup/integrity regressions as fixture evidence.
  Do not inject identity failures or weaken real security boundaries in this
  native milestone; controlled scheduling is not a production-source replacement.
- Retain sanitized logs, exact commit/toolchain/image identities and separate
  fixture versus native-account test summaries, including failures and skips.
  Do not label an administrator-only or fixture pass as deployment acceptance.

Ordinary CI runs synthetic transport and containment fixtures without provisioning
service identities. A hosted runner is disposable test infrastructure, not proof
that generated runners are contained. Generated approval, publication and
execution stay disabled in both test stages. This guide does not authorize
dispatch, provisioning, real scanner execution or changes to the laptop.

Keep this privileged deployment workflow restricted to trusted reviewed code;
do not run arbitrary pull-request content with privileged secrets. Use a read-only
repository token where sufficient, synthetic candidates, no personal credentials,
and short artifact retention. Public logs and reports must not expose credentials
or private candidate contents.

Passing this future deployment job would establish evidence for its exact runner
image and configuration. It would not automatically accept the Windows 11 Home
laptop, a permanent deployment, the real scanner, or the later restricted-worker
milestone. Those boundaries remain governed by the
[Umbilical contract](UACP_UMBILICAL.md) and
[component lifecycle design](UACP_COMPONENT_LIFECYCLE.md).
