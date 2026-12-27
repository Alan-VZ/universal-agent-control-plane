# Remote execution and reusable testing: ideas for later design

**Status: brainstorming only.** These notes preserve the user's discussion for
future design work. They are not approved requirements, an implementation plan,
deployment authorization, or a claim that remote execution exists. Evaluate them
before promoting any item into an authoritative contract or lifecycle document.

## Priority follow-up: credential security and safe reuse of repositories

**User priority: finish the current testing investigation first, then review
credential security soon.** This entry records the future task; no credential
audit has been completed or initiated by adding it.

Verify whether cloning, installing, forking or otherwise reusing the user's
repositories could expose the user's credentials or accidentally use the user's
accounts, resources or billing. Cover UACP and other user-owned repositories;
confirm the repository list when the review begins.

Proposed review areas:

- Inspect tracked files and relevant Git history, including deleted files and
  previous revisions, for credentials or sensitive configuration. Review branches,
  release packages, examples, workflow logs and retained artifacts as applicable.
- Distinguish public account/repository identifiers and attribution from actual
  secrets. Identify hard-coded account targets that could misdirect another
  user's requests even when no credential is embedded.
- Check packaging and ignore rules for local configuration, environment files,
  tokens, credential stores, private keys, database contents and runtime evidence.
  An ignore rule alone does not establish that a file was never committed.
- Review GitHub Actions permissions, secret exposure paths and fork/pull-request
  behavior, along with any cloud/model-provider credentials used by integrations.
- Verify that a fresh clone/install uses the new user's explicitly configured
  accounts and credentials, with no inherited developer credentials or implicit
  access to the original owner's services. Use synthetic credentials and isolated
  test environments rather than exposing real secrets in test output.
- Identify a portable setup path for other users, keeping authentication outside
  source control and separating application configuration from repository-specific
  testing authorization and safety guards.

Expected outcome: a scoped assessment with findings, evidence, limitations and
concrete remediation priorities. Do not publish secret values in reports or chat.
If exposure is found, determine the affected credential and recommend revocation
or rotation; deleting a file alone does not invalidate a credential already
exposed. Coordinate any account changes, rotation or history rewriting separately.

Earlier targeted checks of testing paths are not a full repository/history audit
and must not be described as certification that credentials are secure. The goal
is an evidence-based review with explicit coverage, not a blanket guarantee.

## Future idea: video context — "watch this with me"

**Status: brainstorming only; no video integration is implemented or authorized
by this entry.** Preserve this as a possible reusable UACP capability for Playpen
and other independent consumers, without assuming a particular model or provider.

The user's central concern is practical access: an upload-only workflow usually
does not fit how people encounter video today. A video may already be playing in
a browser, available at a URL, or arriving as a live stream. The desired interface
is "watch this with me," with an ongoing conversation about what happens and
what it might mean. Meaning is open to interpretation, rather than a single
correct answer to extract.

Candidate interactions to explore:

- Accept a video URL, a user-selected browser tab, or a live stream as context;
  retain uploaded clips as an additional input option.
- Observe motion and synchronized audio, including speech, visible text, actions,
  and changes over time, when the selected tools and model support them.
- Let the user and agent pause, rewind, seek to timestamps, and refer to specific
  moments while continuing the discussion. For live sources, expose whether
  seeking or replay is available and whether observations are delayed.
- Support questions such as "What just happened?", "What is the presenter
  claiming?", and "Does the demonstration support that claim?"
- Distinguish directly observed events and quoted claims from inferred intent,
  humor, causes, implications, and competing interpretations. Discuss uncertainty
  and alternative readings instead of presenting inferred meaning as fact.

The interface should explicitly disclose the evidence actually available for
each answer, without the user having to ask:

| Evidence available | What the agent should disclose |
| --- | --- |
| Video and synchronized audio | The interval observed, audio availability, and relevant coverage gaps |
| Sampled frames | The sampled timestamps or intervals and that brief actions may have been missed |
| Audio or transcript only | That the visuals were not inspected |
| Page text, title, or announcement only | That the video itself was not watched |
| Unavailable or blocked source | What could not be accessed; no implied viewing or listening |

Receiving a URL is not proof of access to its playable media. Finding an
announcement, reading a transcript, or inspecting a thumbnail must not be
described as watching the video. Record partial coverage, missing audio, and
interruptions rather than implying complete observation. The pasted discussion's
claims about tools available in a particular chat are context, not a UACP
capability guarantee.

Future design questions include consumer/provider capability discovery,
timestamped evidence and audio/video alignment, latency and resource budgets,
and how a local model can use a separate video-capable service. Define the
user-selected capture scope, authentication and media-access limitations, and
retention/sharing choices before implementation. Do not assume that accepting a
tab or URL grants unrestricted access to other tabs, desktop content, or account
credentials.

This is a future usability and integration idea, not an expansion of the current
Windows acceptance investigation or authorization to begin capture or streaming.

## Purpose and ownership

Explore whether a local LLM, such as LM Studio, can use remote isolated tools
through UACP without exposing the laptop. UACP remains an independent service;
Playpen is one possible consumer. The execution location should not require
moving the model or defining the interface around one model provider.

## Keep two uses separate

| Use | What it means | Design status |
| --- | --- | --- |
| Cloud testing | GitHub Actions checks out a committed revision and runs automated tests | Existing CI has been exercised; see the testing guide for exact evidence and limits |
| Live remote tools | A local agent submits work to an isolated remote worker and receives results | Future design; no live LM Studio-to-worker connection established |

A cloud workflow dispatch is not a general network pipe into the laptop. A remote
machine's `localhost` is its own machine, not the laptop's LM Studio or Playpen.

## Candidate design principles

These are technically reasonable directions to evaluate, not final decisions.

1. **Keep inference local.** The local agent talks to LM Studio. UACP sends only
   explicitly permitted tool inputs to a remote worker; a full conversation or
   general laptop access should not be assumed necessary.
2. **Prefer outbound communication.** Consider authenticated outbound requests or
   a job queue rather than exposing LM Studio or a local control endpoint through
   an inbound port or broad tunnel.
3. **Separate transport from authority.** An encrypted connection protects data
   in transit; identity, operation permissions, component eligibility and result
   handling still require independent controls.
4. **Separate credentials from untrusted execution.** A disposable cloud machine
   does not by itself prevent code inside it from accessing job credentials,
   network destinations or other processes. Define and verify the inner worker
   boundary before generated execution is enabled.
5. **Make jobs explicit.** Consider binding each request and result to a job ID,
   exact component version, permitted operation and input identity. Define durable
   status lookup and duplicate handling.
6. **Handle uncertain outcomes.** Losing a response does not establish that the
   operation failed. Avoid blind retries of side effects; query the original job
   and define what happens when its outcome cannot be established.
7. **Treat results as untrusted data.** Validate result structure, size and job
   binding. Instructions embedded in tool output must not grant authority for a
   later local operation.
8. **Transfer files deliberately.** Local files require an explicit input-transfer
   policy. Returned artifacts need quarantine, path/size checks and controlled
   destinations, without automatic execution or unrestricted extraction.
9. **Bound work and evidence.** Consider deadlines, cancellation, concurrency,
   output/storage limits and sanitized logs. Define what cancellation guarantees
   and what already-completed external effects cannot be undone.

## Main risks to carry into threat modeling

| Area | Question to resolve |
| --- | --- |
| Privacy | Which prompts, files and metadata may leave the laptop, and how long may they persist? |
| Authentication | How do consumer and service authenticate each other, and how are credentials stored, rotated and revoked? |
| Authorization | Which identity may submit, inspect, cancel or retrieve each job? |
| Worker containment | What prevents access to credentials, other jobs, host storage, arbitrary network destinations and child processes? |
| Results and artifacts | How are stale, substituted, malformed or instruction-bearing results handled? |
| Connectivity loss | How are completed, interrupted and unknown outcomes distinguished without repeating side effects? |
| Resource use | What limits apply to compute, storage, network use and provider costs? |
| Acceptance | Which claims require real restricted-account or worker tests rather than mocked fixtures? |

## Execution locations to evaluate

Trusted, fixed calculator implementations may remain local. Explicitly permitted
local file tools may also remain local. Search/fetch placement depends on data and
network policy. Newly generated or unfamiliar executable components need the
separately accepted isolation boundary. Remote execution need not apply to every
tool merely because it is available.

Compare a direct remote service with queued jobs for latency, disconnections,
cost, isolation and operational effort. Use GitHub Actions first as a disposable
test laboratory; do not assume its workflow model is suitable for interactive
agent tool calls or permanent service hosting.

## Idea: extract the testing harness as a stand-alone add-on

Explore whether the acceptance-testing infrastructure developed for UACP can
become an independent testing add-on for a variety of applications. UACP would
be its first application adapter; Playpen and other projects could integrate
without becoming defining dependencies of the shared framework.

**Current assessment:** useful module boundaries exist, but an independent
package interface and a second-application integration have not been established.
The harness is potentially extractable, not already stand-alone. This is a
future product/design idea, not an instruction to refactor the current work.

Existing separation provides a foundation: reusable cloud workflow, provisioning
coordinator, native probes, assertion catalog/validator, diagnostic manifests and
operational documentation. Testing without modifying production application code
is particularly useful for later extraction.

Current coupling to revisit includes exact repository/branch/baseline guards,
installation paths and service identities, UACP imports and protocol/database
knowledge, application-specific assertions and error messages, function-level
instrumentation, and combined application/harness dependencies. Preserve security
guards while making their application-specific values explicit; do not simply
remove them in the name of reuse.

Candidate separation:

| Layer | Possible reusable responsibility |
| --- | --- |
| Testing core | Test lifecycle, mandatory outcomes, evidence provenance, manifests, reporting and failure handling |
| Platform support | Windows identities, services, processes, ACL observations and owned-resource cleanup; separate support for other platforms |
| Application adapter | Deployment layout, roles, protocols, probes and acceptance rules for UACP or another application |
| Execution backend | GitHub Actions initially; evaluate other disposable execution environments later |

Consider extracting evidence/reporting first, after the UACP acceptance work is
stable. Provisioning and privileged execution are more platform- and
application-dependent. A second small application should help establish which
interfaces are reusable before committing to a general framework.

The shared core must retain checks for missing assertions, wrong identities,
incomplete or mismatched evidence, retention and cleanup failures, and the
distinction between fixture, controlled-native and deployment observations.
An adapter's claim that a script passed must not replace required evidence.

Keep this testing/qualification concept separate from the operational remote
tool-execution service. They may eventually share infrastructure, but validating
an application and executing agent jobs are different responsibilities. This
idea does not alter current acceptance gates or enable generated execution.

## Later incorporation

- [GitHub Actions testing](GITHUB_ACTIONS_TESTING.md): cloud test procedure and
  evidence; keep committed-code tests separate from local changes.
- [UACP Umbilical](UACP_UMBILICAL.md): promote accepted consumer-facing remote
  transport, job, authorization and result contracts here.
- [Component lifecycle](UACP_COMPONENT_LIFECYCLE.md): promote accepted internal
  worker, eligibility, cancellation and recovery rules here.
- [Authority deployment](UACP_AUTHORITY_DEPLOYMENT.md): real Windows deployment
  acceptance remains distinct from remote worker-isolation acceptance.

Revisit these notes when remote execution enters scope. Record selected choices,
rejected alternatives and verification evidence in the authoritative documents
then. Until that review, preserve the existing containment and do not interpret
this brainstorming as permission to expose local endpoints, provision services,
upload private data or enable generated execution.
