# UACP Native Authority: Development and Provisioning Plan

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

## Status and scope

Step 2 provides development code for a Windows Authority service, a separate
Validator service, strict request/evidence schemas, service-owned records and
a reviewer client. **Native deployment acceptance has not been established.**
The integrated client retries only missing or busy pipe opens for up to two
seconds before authentication. It never retries a submitted request. Protected
trees check inheritable grants and descendant write rights. Ancestor traversal
retains its separate checks. Validation claims skip pending jobs from other
policies. Inventory paths must use consistent directory casing.

[Run 51606000403](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51606000403)
on the pre-integration branch reported a response deadline and unconfirmed
Authority exit. An earlier disposable run, [50588730880](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50588730880),
reached the native preflight but failed `P01-install` on a TrustedInstaller-owned
Windows ancestor. The earlier journal and publication failures remain distinct
historical runs. No laptop provisioning occurred. See the
[acceptance guide](UACP_WINDOWS_ACCEPTANCE.md) for each run, artifacts and
limitations. A VM is optional, not required.

All positive generated approval, publication and execution paths remain disabled,
including the new Authority service. An authenticated `Reject` or `RequestChanges`
decision is a review record, not an approval or activation. The service reports
both approval and activation eligibility as false. Earlier lifecycle records in
`.data` remain unchanged and are never promoted into trusted service records.

Fixture-based role tests establish application behavior for synthetic SIDs.
They do not establish actual Windows token, account, pipe or filesystem security.
Read-only preflight success would likewise not establish end-to-end acceptance.

## Concrete boundary

| Component | Identity and authority |
| --- | --- |
| UACPAuthority | Dedicated `NT SERVICE\UACPAuthority` identity; sole writer of inventories, validation jobs/evidence, review decisions and audit |
| UACPValidator | Dedicated `NT SERVICE\UACPValidator` identity; obtains bounded inventory bytes over its authenticated pipe; parses Python source without importing or executing it |
| Submission consumers | Explicitly configured ordinary account SIDs; submit bytes, request validation and read their own candidates |
| Reviewer client | Separate reviewer account SID; prepare an exact-report challenge and explicitly reject/request changes |
| Machine administrators | Provision and protect code/configuration; outside the application threat boundary |

Service configuration is fixed at `C:\ProgramData\UACP\authority.json`.
Code and a dedicated, non-editable deployment environment must reside under
`C:\Program Files\UACP`; state resides under `C:\ProgramData\UACP`.
Environment variables cannot relocate these operational paths or assign roles.

For explicitly authorized diagnosis, the Authority-only `service-host authority
--diagnose-initial-submission` option records bounded, payload-free submission,
reviewer and Validator stage progress and shutdown thread locations in
`authority-initial-submission-diagnostic.jsonl` under the protected state root.
It is off by default, creates the file exclusively, and does not change pipe
grants, timeout settings or authorization. A bounded asynchronous queue limits
request-path I/O, but instrumentation can still affect scheduling. Exception
classes and numeric Windows error codes are recorded without raw messages.
The protected `authority-initial-submission-diagnostic-stop` marker ends
the P05 capture window; the acceptance coordinator writes it after the reviewer
probe, or during failure cleanup before the attempted service stop. Shutdown
evidence is still attempted. Missing channel or terminal records, dropped
events, marker errors, and truncated thread snapshots mean evidence is
incomplete, not that an unrecorded stage did not occur. The legacy
initial-submission file and option names are retained for artifact compatibility.
This diagnostic is not native acceptance evidence.

The service authenticates the Windows token of the named-pipe client after
reading its request. It never accepts identity fields from JSON. Failed or
anonymous impersonation refuses the operation. Reviewer, submitter, validator
and authority account SIDs must be disjoint; System and Administrators are not
application roles. Client tokens containing the Administrators group are refused,
including filtered/deny-only membership. Failed identity cleanup stops the
listener instead of proceeding under an impersonated token. The model account
must not be able to obtain reviewer
credentials, impersonate that account or administer the machine.

The three local endpoints are:

- `\\.\pipe\UACP.Authority.Submission.v1`
- `\\.\pipe\UACP.Authority.Reviewer.v1`
- `\\.\pipe\UACP.Authority.Validator.v1`

Explicit pipe ACLs grant configured clients data read/write, read-attributes,
and synchronization rights (`0x100083`); clients request `0x100003`. They do
not grant permission to create another pipe instance. Remote clients are
rejected; first-instance creation detects squatting. Clients verify the server process token against
the configured authority SID before sending content. The endpoint name or
reviewer executable path alone is not proof of identity.

Pipe read and write deadlines are bounded through overlapped-I/O cancellation.
The service does not synchronously block waiting for cancellation completion:
if an operation remains pending, its buffer, `OVERLAPPED`, event and pipe handle
remain owned until a bounded background retirement check observes completion.
They are not closed while the native operation can still be pending, and the
background reaper is the only owner that closes deferred resources. A
non-daemon worker is established before native I/O begins; if that cannot be
created, the operation fails before issuing the I/O. If native cancellation
cannot be observed later, the service process remains alive with the buffer,
event, `OVERLAPPED`, and handle retained instead of freeing them during
interpreter teardown. Failed waits are cancelled through the same ownership path.
Listener
recreation waits only for a bounded retirement interval and otherwise fails
closed. An unconfirmed close is recorded as deferred rather than closed; an
original fatal exception is preserved without a cleanup wait replacing it. A
per-request SQLite failure is converted to a generic protocol refusal; the
connection is closed, the SQLite transaction retains its normal rollback
semantics, the run-owned inventory for a rolled-back submission is removed, and
the listener accepts the next request. If a pipe handle cannot retire within
the cleanup bound, that first-instance endpoint is not recreated and the
listener fails closed rather than freeing pending native memory. Identity
cleanup, unexpected native integrity failures and listener setup failures remain
fatal. The listener ends its I/O lease after both release attempts even on cleanup
failure or retirement timeout. Pending operations retain their separate ownership.
An idle worker clears its stop request on exit so a replacement can retire.

The Validator requires a Boolean `ok`. Only an explicit `false` with
`AUTHORITY_UNAVAILABLE` permits a retry. The Validator may
make a small bounded, stop-aware set of attempts for that same rolled-back
claim or in-flight evidence operation. It never retries ambiguous transport
failures, ordinary refusals, identity failures or other protocol errors. The
SQLite busy timeout is shorter than the five-second pipe response deadline so a
database lock can become an explicit sanitized refusal with time for framing and
response delivery; the client pipe deadline is unchanged.

## Records, evidence and review

The protected service uses `authority.sqlite3`, not the ordinary lifecycle
database. Candidates are ingested as file bytes, not service-readable source
paths. Inventory paths are normalized and checked for traversal, Windows device
names, alternate streams and case/file-directory collisions. Links/reparse points
and changed or unexpected frozen files are refused.

Version 1 limits are deliberately small:

- 1 MiB request/response frames, with a four-byte little-endian length prefix;
- 256 files and 256 KiB total decoded inventory;
- 16 KiB for the combined JSON object containing `declared_environment` and
  `requested_capabilities`, including keys, punctuation and default JSON spacing;
- relative paths of at most 120 characters and resolved paths shorter than 240;
- five-second frame deadlines and 64 KiB I/O chunks.

Metadata must be finite JSON. Metadata budgets and complete frame budgets count
the actual ASCII-escaped UTF-8 JSON encoding, including Unicode escape expansion.
An oversized response is detected before any frame bytes are written and produces
a small `RESPONSE_TOO_LARGE` error; the listener remains available for subsequent
requests. This delivery refusal does not roll back already completed record
operations.

Expected peer disconnects (Windows errors 109, 232 and 233) and connection
deadlines are connection-local failures: close/log the connection and continue
accepting requests. This applies to normal responses, partially written frames
and oversized-response fallback delivery. Pending I/O is cancelled and its
completion collected on a deadline; unrelated wait/cancellation failures remain
fatal. No application operation is replayed, no partially written response is
retried, and no completed record operation is rolled back. A missing response
therefore means delivery is uncertain, not that the operation never happened.
Unexpected native errors, failed identity cleanup and service-integrity failures
are not downgraded to peer disconnects or size errors.

These are fixture-tested development behaviors, not real Windows service
acceptance. Native separate-account testing must additionally demonstrate that
all service channels remain available after peer failures. See the
[GitHub Actions testing guide](GITHUB_ACTIONS_TESTING.md) for the
disposable cloud acceptance stage.
The [acceptance infrastructure guide](UACP_WINDOWS_ACCEPTANCE.md) now documents
the implemented, locally validated harness; independent review and native
acceptance remain pending.
It retains production-first checkpoints, query-only authentication and launcher
privileges as unresolved gates. Controlled test-host evidence cannot replace
production-host evidence, and an incompatible ancestor owner/DACL must stop the
run without changing preflight or broad machine permissions.

Native run `50699513812` reached the process/token setup boundary after P01
installation/preflight evidence completed. Native diagnostic run
`50718756214` confirmed the process DACL could be read and updated, while
`OpenProcessToken(..., 0x60008)` was refused with `winerror=5`. The retained
diagnostics also confirm that the coordinator already had `SeDebugPrivilege`
enabled, so privilege enablement is not the proposed correction.

The current local implementation moves the bounded setup into
`run_authority()`. Under the `NT SERVICE\UACPAuthority` identity, startup derives
fixed recipients from `validator_sid`, `submitter_sids`, and `reviewer_sids`,
adds only `0x1000` process-query and `0x8` token-query allowed ACEs, preserves
unrelated DACL entries, and reads back and verifies each descriptor. It creates
no caller-selected or arbitrary-PID permission mechanism and adds no privilege.
The setup is retained in the protected state root and does not replace P01.
It has not been dispatched as a native run.

This is the native authority protocol, not the future newline-delimited worker
protocol. Larger inventories are rejected; no undocumented short-path workaround
or automatic dependency installation is used.

Validation jobs bind inventory, declared environment, policy and validator
toolchain digests. Only the authenticated Validator identity may claim jobs or
return evidence. A running job is consumed once; mismatched or replayed evidence
is rejected. Inventory bytes are rechecked when accepting evidence and reading
reports. The declared environment digest is **not observed runtime attestation**.

The local validator performs inventory and Python syntax checks. SkillSpector,
behavioral tests and runtime verification are `Not run`; the default aggregate
result is therefore `Incomplete`, not approval-ready. Scanner CLI parsing is
implemented separately and does not confer provenance. No real scanner,
candidate tests, candidate dependencies, OSV request or hosted model is executed.

The toolchain fingerprint covers the validator/schema source and interpreter
bytes/version. It is not a full dependency lock or environment attestation.
Frozen installation, dependency pinning and actual service acceptance remain
deployment requirements.
Policy/toolchain changes leave older evidence inspectable but mark it non-current;
it cannot satisfy the current report's required checks.

Review challenges expire after five minutes and bind the reviewer SID and exact
report digest. Revalidation, changed content/policy or challenge reuse invalidates
the decision. Review records bind the content, declared environment, policy,
requested capabilities, reason and reviewer identity; the audit insertion is in
the same SQLite transaction. They contain no granted execution authorization.
Unknown effects, previous versions and unverified environments stay unknown.

## Ordinary development commands

The optional `windows-service` extra declares pywin32; it is not required to load
the existing MCP server on other platforms. If dependencies are missing, use a
dedicated project virtual environment, not the shared interpreter:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,windows-service]"
```

An editable environment is for development only, not a trusted deployment.
Neither dependency installation nor the commands below provision services.
Windows CI installs `[dev,windows-service]` explicitly; Windows impersonation
fixtures require pywin32 instead of silently skipping when it is missing.
Other platforms continue to install `[dev]` and skip Windows-only fixtures.

```powershell
python -m universal_agent_control_plane.authority_windows preflight
python -m universal_agent_control_plane.authority_windows toolchain-digest
```

Preflight reads configuration, owners, DACLs, service SID mappings, deployment
roots and installed code/interpreter/toolchain identity. It never creates or
repairs accounts, directories, services, ACLs, firewall rules or machine settings.
On an unprovisioned development installation it must report `ready: false` and
exit 1. Even a passing preflight reports `deployment_accepted: false`.

The fixed-ancestor policy is selected only for exact Windows path matches:
`C:\`, `C:\Program Files` and `C:\ProgramData`. Matching is case-insensitive
and treats trailing separators as equivalent; it does not resolve paths before
the existing link/reparse checks. TrustedInstaller ownership is permitted only
on `C:\` and `C:\Program Files`; `C:\ProgramData` retains the
SYSTEM/Administrators owner and controller policy. The captured Windows runner
descriptor has TrustedInstaller ownership on `C:\` and `C:\Program Files`,
including one direct TrustedInstaller Full-Control ACE on `C:\Program Files`;
`C:\ProgramData` is SYSTEM-owned. Owner allowances remain separate from
controller grants, and that direct ACE is permitted only on the exact Program
Files ancestor. Other dangerous grants remain refused. TrustedInstaller is not
added to the application writer set. The configuration, installation/state
roots and all UACP descendants continue to use their existing role-specific
owner and ACL checks, including when checked as ancestors.

Startup checks are role-specific. Authority startup and administrative preflight
inspect authority-private storage, including the inventory root. Validator
startup verifies its own identity, service SID mappings, protected configuration,
installation/import paths and pinned toolchain, then authenticates the Authority
server over IPC. It neither enumerates private state nor inspects inventories
directly. Configuration/ancestor read-control and traversal access must be
provisioned separately; no directory-listing or direct record-read grant to
Validator is required or authorized by this correction.

After deployment verification and before listener threads start, Authority
startup performs the bounded process/token query setup under the Authority
service identity. It refuses broad or different allowed ACEs for configured
recipients, records owner/group/DACL observations and handle-close outcomes, and
retains `authority-query-setup.json` under the protected state root. Setup failure
stops startup and remains separate from P01; it does not broaden process access,
enable privileges or introduce a runtime permission-changing API.
The acceptance harness sets its setup phase and active assertion before starting
Authority, and the catch path retains `authority-query-setup.json` when a service
startup failure leaves no live process. P01 remains a completed installation
evidence result, while native setup and downstream assertions become blocked.

After a separately authorized deployment, installed clients would use:

```powershell
uacp-authority request submission '{"operation":"status","candidate_id":"<service-candidate-id>"}'
uacp-review '{"operation":"review_report","candidate_id":"<service-candidate-id>"}'
```

The reviewer uses the returned challenge/report digest in an explicit `review`
request containing `Reject` or `RequestChanges` and a reason. `Approve` always
refuses. Reviewer credentials must not be passed to a model session.

MCP provides `authority_submit_candidate`, `authority_request_validation` and
`authority_status`; REST provides `POST /authority/candidates`,
`POST /authority/validate` and `GET /authority/candidates/{candidate_id}`.
These call the fixed submission endpoint. They expose no reviewer, authoritative
evidence-import or approval operation and maintain no authority database.
The Windows identity is the proxy process account, not an independently
authenticated HTTP caller. Existing HTTP remains localhost-only and unsuitable
for untrusted networks.

## Explicit administrative provisioning plan — not executed

Every item below requires separate administrative authorization:

1. Confirm that model accounts are standard users and cannot access a separate
   human reviewer logon. Select real, distinct account/service SIDs.
2. Build and pin a non-editable dedicated installation under the fixed code root.
   Protect code, interpreter, dependencies, console wrappers and service launch
   configuration against model/worker writes.
   SCM launch must use Python `-I` isolated mode; all service import paths must
   remain inside the protected installation, including its Python base libraries.
3. Explicitly create the service state root and `inventories` directory. Configure
   protected owner/DACLs. Only Authority, System and designated administrators
   may modify state; reviewer/validator/model accounts must not modify it.
   Direct inventory/database/evidence reads must likewise be unavailable to model,
   worker, validator and reviewer accounts; authorized reads are brokered by the
   service. Preflight checks data-read permissions as well as write/control rights.
4. Protect the configuration itself so only administrators can change it. The
   state directory must not grant Authority delete-child/control rights that
   would let it replace administrative configuration. Give Authority only the
   ordinary state-file creation/access rights it needs; validate inherited
   SQLite/sidecar/inventory ACLs.
   Clients may need traverse/read-control rights on ancestors and read access to
   the administrative configuration, without directory-list or direct record-read
   rights. Test this actual access combination rather than assuming it works.
5. Populate the strict `AuthorityConfig` fields: fixed roots, actual SIDs,
   pinned validator toolchain digest and versioned required-check policy.
   No sample SID or test credential is an operational identity.
6. Register the two SCM services under their dedicated identities. The code
   exposes `service-host authority` and `service-host validator` dispatcher
   entry points but contains **no service/account installer**. Protect service
   configuration and the separately installed reviewer wrapper.
7. Run read-only preflight and inspect any refusal; do not relax checks or add
   an override flag. Only then separately authorize service startup.
8. Run real separate-account client/server denial and binding tests. Confirm
   protected record/config/code denial, forged server/client identity denial,
   role separation, bounded frames and exact report/content binding. Disconnect
   during normal, partial and oversized-fallback delivery; exhaust connection
   deadlines, then demonstrate subsequent requests and other channels still work.
   Verify single application invocation and persistent completed records without
   response retries. Verify identity-cleanup/integrity failures still stop service.

ACL verification is intentionally conservative; unsupported ACL entries or
unverifiable protection refuse startup. There is no repair-on-startup behavior.
Passing fixture tests or native API name checks cannot replace deployment tests.

## Remaining milestones

Follow the [development plan](DEVELOPMENT_PLAN.md) and [Windows acceptance](UACP_WINDOWS_ACCEPTANCE.md)
for the current evidence. The following preflight record predates PR 21.

The published disposable acceptance infrastructure passed ordinary CI, but an
earlier native run failed at `P01-install` during configuration
preflight. The configuration publication completed; `load_config()` then rejected
the first unapproved ancestor, localized to `C:\` by the validation order and
captured owner snapshot; the emitted error itself omitted the path.
`verify_deployment()` also checks
`C:\Program Files`, whose captured descriptor has TrustedInstaller ownership and
a direct Full-Control ACE. The bounded local policy correction recognizes only
the exact fixed Windows ancestors and preserves strict UACP-path checks; its
synthetic regressions do not establish native service-token access or deployment
acceptance. Later runs progressed beyond preflight. The native
coordinator, dependency lock and evidence/cleanup contract are outside package
installation and ordinary CI. See [Windows acceptance](UACP_WINDOWS_ACCEPTANCE.md).

No restart, running-worker cancellation, publication, rollback or recovery is
provided by step 2. Pending/running validation jobs are not automatically
recovered after interruption; their missing results remain incomplete.

The later worker milestone should evaluate AppContainer with the actual Python
worker and denial tests. A separate process, service account or Job Object alone
is not the complete restriction boundary. Windows Sandbox may be used for
optional disposable tests, but still uses virtualization. Pages remains separate.
