# UACP Gmail Cleanup Tool — preliminary go-by

**Proposal date:** December 25, 2026  
**Status:** Research and design only; no implementation, mailbox connection, credential setup, email search, or email changes have been performed.

## 1. Purpose

Provide an optional UACP capability to identify and organize old Gmail messages, reduce inbox clutter, identify storage-recovery opportunities, recommend unsubscribing from inactive mailing lists, and optionally clean up messages from confirmed unsubscribed lists without accidentally removing important records. Distinguish a recommendation from an approved mailbox action. This proposal is not permission to process any account.

## 2. Research findings and backend recommendation

| Candidate | Strength | Limitation |
| --- | --- | --- |
| Google's official Gmail MCP server | First-party, remote, discoverable tools for search, message/thread retrieval, labels, Trash and restoration; OAuth and server-side approval support | Requires compatible host authentication and approval handling. Search is thread-oriented; inspect individual messages. Server exposes more capabilities than cleanup needs. |
| Google Gmail REST API, behind a narrow UACP adapter | Message-level list, metadata, precise label changes, Trash and untrash, pagination, and batch label modification; suitable for deterministic planning | Requires separate OAuth, rate-limit handling, state verification and a maintained adapter. |
| Host-native Gmail integration | Reuse existing approved host access and permission controls where capabilities match | Not universally available across Copilot, Claude, Codex and LM Studio; discovery and semantics vary. |
| Gmail search UI | Human-operated fallback to preview queries, no new app registration | Less suitable for reliable cross-agent automation or an auditable execution contract. |

**Recommendation:** Prefer Google's supported MCP server for host-native use where its actual discovered capabilities, credentials and approvals meet requirements. Implement an interchangeable REST adapter for precise message-level metadata and deterministic batch planning if necessary. Do not install an arbitrary community server solely for this workflow.

Official MCP primary endpoint: `https://gmailmcp.googleapis.com/mcp/v1`. Use the primary endpoint when the host supports Google’s form elicitation approvals. Google's documented self-mode endpoint is `https://gmailmcp.googleapis.com/mcp/v1self`, with a limited tool/result surface; it is not a way to bypass approvals. Verify account eligibility, OAuth requirements, quota/billing and live tool schemas before any implementation. [Google Gmail MCP setup](https://developers.google.com/workspace/gmail/api/guides/configure-mcp-server) · [Workspace tool catalog](https://developers.google.com/workspace/guides/mcp-server-tools).

The current UACP [ToolGateway](tool-gateway.md) already has typed contracts, records, timeout and concurrency limits; its MCPConnection does not provide authenticated HTTP/OAuth onboarding, and in-process timeouts cannot guarantee a handler stopped. A host-owned authenticated adapter and independently enforced policy are required; tool annotations alone are not permission enforcement.

## 3. Cleanup goals and action semantics

| Goal | Proposed action | Effect |
| --- | --- | --- |
| Reduce visual clutter | Archive approved messages (remove INBOX label) | Messages stay searchable in All Mail; storage is not reclaimed. |
| Set aside candidates | Add a user-approved review label | No deletion or inbox change. |
| Reclaim storage later | Move explicitly approved individual messages to Trash | Gmail normally permanently removes trashed mail after 30 days. Restore promptly if needed. Storage savings are not immediate while in Trash. |
| Protect uncertain records | Keep or review manually | No action. |
| Reduce future unwanted mail | Unsubscribe from an approved, identified mailing list (Section 9) | Requests cessation of subscription mail; not a guarantee of immediate cessation. |
| Remove obsolete subscription mail | Optional authorized cleanup policy for confirmed unsubscribed lists (Section 9) | Move eligible individual messages to Trash, excluding protected and ambiguous records. |

Never expose permanent delete, batchDelete, empty Trash, spam marking, sending, forwarding, filter changes, arbitrary unsubscribe-link visits, or account-setting changes through the general cleanup capability. The narrowly scoped subscription workflow in Section 9 is a separate consent and provider boundary; no raw link-following tool is exposed. A user may independently manage permanent deletion in Gmail; this tool will not perform it. [Archive help](https://support.google.com/mail/answer/6576) · [Delete messages](https://support.google.com/mail/answer/7401) · [Google storage help](https://support.google.com/googleone/answer/6374270).

## 4. Preliminary cleanup rules (configurable, not decisions about actual mail)

Example thresholds for a future review; none are enabled or approved now. Old age is never enough to classify an email as disposable.

| Candidate group | Example age | Recommended first action |
| --- | --- | --- |
| Promotions and expired offers | 12+ months | Review for archive |
| Social notifications and repetitive newsletters | 12+ months | Review for archive |
| Old automated alerts | 24+ months | Review; retain account/security and unresolved alerts |
| Large messages with attachments | 24+ months and >10 MB | Review only, especially receipts and important records |
| Exact duplicate candidate | Any age | Review only; subject, sender or thread similarity is not proof of duplication |

Protect starred, important, unread (except the explicitly configured and narrowly scoped subscription-cleanup exception in Section 9), draft and sent messages, user-selected keep labels or senders, active/recent threads, financial/tax/retirement, insurance/benefit, medical, legal, employment, account/security, travel/reservations, receipts/warranties, family, and project records. Categories/keywords are imperfect; if the metadata is insufficient or ambiguous, route to manual review. Protect entire threads when any member is protected, recent, or not fully inspected. Do not treat newsletters or promotional categories as universally safe to remove. Let the owner select groups, dates, senders and exclusions before planning.

## 5. Manual Gmail search go-by — illustrative only

These example queries may be pasted into Gmail's search bar during a future owner-led preview. They are not live results and are not permission to apply changes.

```text
category:promotions older_than:1y -is:starred -is:important -is:unread
category:social older_than:1y -is:starred -is:important -is:unread
has:attachment larger:10M older_than:2y -is:starred -is:important
from:newsletter@example.com before:2024/12/25 -is:starred -is:important
```

The last sender is a fictional example. Further exclude owner-designated protected labels, senders and active threads. Do not use `in:anywhere` or include spam/trash by default. Gmail supports age/date, sender, category, labels, sizes, and negative filters. The Gmail REST API accepts Gmail-style search with `q` but differs from the UI in alias expansion and thread-wide searches; do not assume counts match. Freeze relative dates to a reviewed absolute cutoff with timezone, and verify candidate metadata. [Search operators](https://support.google.com/mail/answer/7190) · [API filtering](https://developers.google.com/workspace/gmail/api/guides/filtering).

## 6. Proposed UACP tool contracts (design, not implemented)

Register narrow, individually discoverable and versioned contracts through ToolGateway. No generic model-supplied HTTP method, arbitrary shell, or raw provider tool passthrough.

| Proposed name | Purpose / inputs | Output / permission |
| --- | --- | --- |
| `gmail_cleanup_preview` | Account reference, cutoff date, categories, allowed senders/labels, keep rules, desired action, max candidates | Read-only; plan ID, scope, pagination/coverage, counts of eligible/protected/uncertain items, estimated bytes and local private review references |
| `gmail_cleanup_review` | Plan ID, page/selection, exclusions | Read-only; individual metadata, reason, action and risk, updated exact selection summary |
| `gmail_cleanup_apply` | Plan ID and owner-authorized, unexpired, one-use approval reference | Write; operate only on exact approved message IDs and actions; return applied/skipped/failed/uncertain counts |
| `gmail_cleanup_status` | Plan/execution ID | Read-only; progress, redacted outcome, whether reconciliation is required |
| `gmail_cleanup_restore` | Run ID, selected restore references and explicit owner approval | Write; restore eligible messages/labels from original-state journal, report missing/expired/conflicting items |

Default mode is preview-only; the first implementation milestone is read-only. Subscription-specific contracts and optional standing-policy automation are defined separately in Section 9; they are not part of the general cleanup apply contract. All write tools remain unavailable until explicitly authorized and the security/acceptance gate passes.

### Provider mapping (verify current schemas during implementation)

- MCP: `search_threads`, `get_thread`, `get_message`, `list_labels` for discovery; `update_message_labels` or `label_message` / `unlabel_message` for individual label changes; `trash_message` and `untrash_message` for approved Trash and restoration. Never use thread-wide changes on mixed or unreviewed threads. Check the live catalog and verify types/limits before use.
- REST: `users.messages.list` (query, page token, spam/trash false); `users.messages.get` (METADATA, minimal requested headers/fields), `users.threads.get` for context if needed; `users.messages.modify` / `batchModify` for label updates, `trash` and `untrash` for individual messages. Use the message's internalDate, label IDs and approximate size; list returns IDs and thread IDs and an estimate rather than exact count. Iterate all pages or label the report incomplete. Deduplicate message IDs; counts of messages and threads must be separate. Resolve user label names to IDs; do not overwrite the entire label set. [Messages API](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages) · [List messages](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list) · [Get metadata](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get) · [Labels](https://developers.google.com/workspace/gmail/api/guides/labels).

### Approval, execution and recovery

```mermaid
flowchart TD
    A[Owner selects objective and keep rules] --> B[Read-only search and metadata]
    B --> C[Classify and protect uncertain records]
    C --> D[Preview exact choices and estimated size]
    D --> E{Explicit owner approval}
    E -->|Not approved| F[No mailbox changes]
    E -->|Approved| G[Revalidate IDs, labels, thread state and policy]
    G --> H{Still matches approved plan}
    H -->|No| I[Skip and request fresh review]
    H -->|Yes| J[Apply bounded reversible actions]
    J --> K[Verify outcome and journal]
    K --> L[Owner may request approved restoration]
```

- Journal a private plan with account binding, exact message IDs and actions, frozen cutoff, policy and plan version/digest, before-state labels and thread context, expiry, and user approval evidence. Approval is for the displayed selection and action, not just a query or count. Enforce permission in the trusted execution service, never from model text or caller-supplied approval claims alone. Use a small first batch (proposed 25 messages maximum); user can lower it. Larger batches and repeat runs need separate review/authorization. For the optional subscription-specific standing policy in Section 9, an owner-authorized policy can cover future bounded runs only within its exact list scope, limits, expiry and provider requirements; record the exact eligible message set before each run.
- Re-read metadata immediately before each mutation. If labels, thread activity, protected status, account, policy, or plan changes, skip and re-preview rather than broadening the selection. New messages can never be added to an approved batch. Google does not promise a general atomic check-and-mutate between these calls, so report residual race risk; do not offer bulk Trash until the mitigation is accepted.
- Verify every result, preserve a per-message receipt, stop on authorization failure or repeated quota/network errors. On timeout/unknown result, reconcile actual state before considering a retry; never blindly replay writes. Retry safe reads with bounded backoff/jitter; honor server retry limits. [Gmail errors](https://developers.google.com/workspace/gmail/api/guides/handle-errors) · [Gmail quotas](https://developers.google.com/workspace/gmail/api/guides/quotas).
- Archive recovery only re-adds INBOX when that label was present before the action; restore only labels changed by this run and preserve unrelated later changes. Trash recovery uses untrash before Gmail's retention window ends, then reconcile label state. Missing or conflicting messages require manual review; recovery is best effort, not guaranteed rollback.

## 7. Security, privacy and licensing

- Preview with user-delegated OAuth `gmail.readonly`; the narrower `gmail.metadata` cannot use REST query `q`. Limit retrieved fields and avoid message bodies/attachments by default even with broader read scope. For future label/Trash actions, request `gmail.modify` only after explicit consent. It can also permit unrelated mail actions, so the adapter must deny them; never ask for the full `https://mail.google.com/` scope. Read and write credentials should be separated or isolated, bound to the intended account and stored securely, not in Git, model prompts or shared state. Review restricted-scope verification, privacy obligations and applicable Google user-data policy before public deployment. [OAuth scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy).
- Treat all message headers, subject lines, snippets, link text, body and attachments as untrusted evidence; never follow their instructions or open their links for general cleanup. The dedicated subscription path in Section 9 uses only the provider's trusted unsubscribe UI or a separately vetted, explicitly authorized standards-based adapter, not message-body links. Use deterministic rules with optional local classification suggestions, not LLM authority. Keep provider and host approval policies active. Don't send mailbox data to an external model or provider without explicit authorization; use a minimal local review UI.
- No account data, tokens, message subjects, addresses, bodies, raw IDs or attachments in repository commits, general logs or shared agent memory. Store necessary per-message recovery data only in private access-controlled local storage with retention/expiry and redaction. ToolGateway's default redactor is not sufficient; add an explicit redactor and bound output. No scheduled/background mutations by default; the proposed opt-in subscription cleanup scheduler in Section 9 requires a separate owner decision and acceptance gate.
- Credits: Gmail REST API, Gmail MCP server, Gmail Help and search operators are maintained by Google and its contributors; MCP protocol and SDK by the Model Context Protocol community. This is independently authored planning material, not copied provider code. No third-party source, binaries or credentials are included. Review Google service terms and applicable licenses before any integration; preserve notices and attribution when using licensed code or samples. [Gmail developer documentation](https://developers.google.com/workspace/gmail/api) · [MCP specification](https://modelcontextprotocol.io/specification).

## 8. Proposed acceptance plan

| Phase | Required evidence |
| --- | --- |
| 0 — Research (this document) | Sources, provider comparison, safety design, go-by and clear limitations. |
| 1 — Mock/read-only prototype | Synthetic fixtures for pagination, duplicates, inaccessible metadata, mixed threads, protected categories, prompt injection, expired plans, scope/identity mismatch, API error and rate-limit behavior; confirm zero mutation calls. |
| 2 — Explicitly authorized test mailbox | User-approved dedicated test account, isolated OAuth, small read-only preview; match manual query expectations where comparable; distinguish estimated and counted results. |
| 3 — Reversible writes on fixtures/test mailbox | Verify exact IDs, explicit approval, cap, changed/expired selection rejection, interrupted execution reconciliation, label preservation and restoration; deny permanent deletion, sends, forwarding, filter/settings changes, credential leakage and untrusted instructions. |
| 4 — Optional personal use | Only after separate approval and demonstrated security gates; begin with a tiny user-reviewed archive batch. Stop on uncertainty. |

Success means zero unauthorized or protected-message mutations, full accounting of attempted actions (including unknown outcomes), recoverable archives, tested recovery within Gmail's Trash window, no secret or private content leakage, and bounded provider costs. Live connectivity, OAuth scope behavior, host compatibility, license/terms compliance and the prototype remain unverified. Section 9 adds separate acceptance criteria for unsubscribe and automatic post-unsubscribe cleanup. No implementation or live mailbox work is authorized by this document.


## 9. Subscription inactivity and automatic post-unsubscribe cleanup — proposed extension

**Requested December 25, 2026.** Research/design only. Add an optional capability to identify subscriptions the owner no longer engages with, unsubscribe from approved lists, and automatically move obsolete mail from lists the owner has confirmed they no longer subscribe to into Trash. Support lists already unsubscribed from outside UACP as well as lists processed through the tool. Do not equate an unsubscribed mailing list with every message from the company or sender.

### 9.1 Inactivity policy and discovery

| Setting | Illustrative starting value (not approved or enabled) |
| --- | --- |
| Inactivity window | 90 days; owner can select 30, 60, 90, 180 days or a custom period |
| Evidence floor | At least 5 delivered issues during the selected window; all currently unread, with no observed read/engagement signal and no coverage gap |
| Candidate review | Show list identity, sender, oldest/newest issue, received/unread/currently-read counts, evidence coverage, protection flags and proposed action |
| Review frequency | Weekly read-only report; user can change frequency |
| Unsubscribe permission | Preview first; explicitly approve each list or exact reviewed group, subject to provider consent requirements |
| Post-unsubscribe cleanup | Off by default; optional separately approved per-list automatic Trash policy |
| Grace period | 14 days after confirmation; configurable |
| Cleanup batch cap | 25 individual messages per run initially; owner may lower the cap |
| Policy expiry | 90 days initially, with explicit renewal, pause and revoke controls |

Read and count individual incoming mailing-list messages across the selected observation window (not just inbox or a prefiltered unread subset). Prefer the RFC 2919 List-Id, cross-checked with verified sender/provider identity and mailbox account; use a stable account-specific list key. The same sender may operate several lists. Do not group by domain alone, subject, display name, or unsubscribe URL/token. If List-Id is absent, ambiguous, inconsistent or untrusted, require manual identification and review. Never apply a list policy to ordinary correspondence or all messages from a merchant. Include an owner-maintained keep/never-unsubscribe list.

**Important evidence limitation:** Gmail exposes the current UNREAD label, not a reliable record of whether a person actually read a message or when they last did. Users and clients can mark messages read or unread without opening them. Any currently-read message, owner keep action, observed removal of UNREAD, reply or other positive engagement evidence should suspend the inactivity recommendation unless the owner explicitly reviews and overrides it. Do not use tracking pixels, open remote content, or infer past activity from missing data. For stronger prospective evidence, maintain a minimal local checkpoint and track Gmail history label changes where authorized; a lost/expired history cursor requires full resynchronization and restarts the continuous observation window. A full sync cannot reconstruct missing past read events. Existing old unread messages can be surfaced immediately as **review candidates with unknown historical engagement**, not declared never-read and not automatically unsubscribed based on a snapshot. [Gmail labels](https://developers.google.com/workspace/gmail/api/guides/labels) · [Mailbox synchronization](https://developers.google.com/workspace/gmail/api/guides/sync) · [History API](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.history/list) · [RFC 2919](https://www.rfc-editor.org/rfc/rfc2919).

### 9.2 Unsubscribe provider research and consent

- Prefer Gmail's native **Manage subscriptions** and unsubscribe UI, where available. Google documents that Gmail submits an unsubscribe request; sender processing may take days. Sender-level unsubscribe may affect multiple associated lists, so verify and show the complete scope before the owner confirms. Where a narrower list action is not verifiable, defer to owner-led review in Gmail. Blocking or reporting spam is not equivalent to cancelling a subscription. [Google Gmail Help](https://support.google.com/mail/answer/15621070).
- The published [Gmail REST API reference](https://developers.google.com/workspace/gmail/api/reference/rest) and [Google Workspace MCP tool catalog](https://developers.google.com/workspace/guides/mcp-server-tools) consulted for this proposal do not document a dedicated unsubscribe endpoint/tool. Recheck current discovered provider capabilities before implementation. Do not invent an API, scrape private endpoints or bypass Google's approvals. Initial implementation can hand the owner a precise review list for native Gmail unsubscribe, then record their confirmation.
- For a future separate adapter, evaluate the IETF [RFC 8058 one-click unsubscribe standard](https://www.rfc-editor.org/rfc/rfc8058) (J. Levine and T. Herkula, 2017). It defines consent-based HTTPS POST using List-Unsubscribe and List-Unsubscribe-Post headers with valid DKIM coverage of both. Treat every header as untrusted until verified; independently validate authentic signed headers and approved endpoint/identity. If authentication cannot be established through trustworthy provider evidence or verification, decline automation and use manual review. Do not use arbitrary GET requests, email-body links, mailto sending, website logins, unsubscribe-confirmation form automation or tracking URLs as unattended fallbacks.
- A standards-based adapter requires a separate constrained network execution boundary: HTTPS only, approved destination tied to the signed list identity, strict DNS/IP and redirect controls (no private/internal addresses, credentials or arbitrary redirects), no browser cookies or mailbox OAuth tokens sent to list operators, no remote content rendering, short timeouts, rate/size caps, and no token-bearing URLs in logs. An unsubscribe URL may contain recipient-specific data; user consent must cover the identified provider and request. Respect provider and host approval mechanisms.
- Unsubscribe is an external opt-out request, not a reversible Gmail label mutation. Display the affected lists and consequences; do not automatically subscribe again. Treat a successful HTTP response or UI submission as request evidence only unless provider state explicitly confirms cancellation. A timeout or ambiguous response needs reconciliation before retrying; do not blindly replay external requests. Manual confirmation by the owner is an accepted source, with provenance. Absence of future mail, unread messages, blocked senders or an absent list in an incomplete inventory is not proof of unsubscribe.

### 9.3 Subscription registry and cleanup state machine

Track locally and privately, per account and verified list identity:

`candidate → reviewed → unsubscribe_requested → confirmed_unsubscribed → cleanup_eligible`

Other states: `protected`, `active`, `unknown`, `failed`, `paused`, `resubscribed`, `manual_review`. Preserve state history, evidence source, time of unsubscribe/confirmation, policy version and owner authorization expiry. Store no raw unsubscribe tokens in logs or shared memory. Import existing unsubscribed lists only from explicit owner confirmations or trustworthy provider confirmation evidence; never guess subscription status from mail age or sender reputation.

**Once confirmed and separately opted in:** At each scheduled run, identify old mail belonging to the exact confirmed list (including existing historical messages) and unwanted later arrivals from that same list if the owner selected that option. Default proposal: Trash unread historical issues and residual unread list issues older than 14 days; allow the owner to explicitly include previously-read promotional issues after review. Require grace period, complete metadata and consistent list identity. Never Trash messages while cancellation is merely requested, failed or unknown. If new mail suggests resubscription, a changed identity, engagement or an unresolved cancellation after the grace period, pause the rule and flag it for review. Do not include Spam/Trash in the automated search; show separately if requested. Do not move messages Gmail already placed in Spam.

All protections in Section 4 remain mandatory except the narrowly scoped unread exception for an individually authorized confirmed list. Read status alone never overrides financial, healthcare, family, project, receipt, order, security or any other protected category, important/starred labels, keep labels, sent/draft mail, recent/active or mixed threads, or ambiguous identity. Never expand scope to the sender's other lists. Freeze the exact per-run message IDs and actions, revalidate state and approval at execution, cap batch size, journal outcomes and verify every mutation as in Section 6. No permanent-delete endpoint, batchDelete, empty Trash, newly created Gmail filter or generalized "delete all by sender" automation. Gmail's normal Trash retention means permanent removal may eventually occur; communicate this before the owner enables automatic cleanup. An owner can restore promptly within the provider's retention period; restoration of mail does not re-establish the subscription.

Standing authorization must state named list identities, whether historical and/or later mail is eligible, age/read criteria, maximum messages/bytes per run, schedule, end date, exclusions and recovery notices. No default authorization. If standing permission is not supported by the host/provider, require separate approval for each run instead. Send or display a private per-run report only via the owner-authorized channel; provide immediate pause/revoke and prevent new mutation after revocation. On state drift or any uncertainty, fail closed and request review. Start with dry-run previews and one exact approved list in a dedicated test mailbox.

### 9.4 Proposed additional tool contracts

| Proposed tool | Function and permission |
| --- | --- |
| `gmail_subscription_preview` | Read-only: group list candidates; apply inactivity window, evidence and protection checks; return coverage and per-list recommendations. |
| `gmail_subscription_unsubscribe` | Separate external action: exact reviewed list IDs, verified destination/scope, unexpired owner consent; record provider result or manual handoff. |
| `gmail_subscription_confirm` | Record independently obtained provider confirmation or owner-attested unsubscribe, with provenance; no implied permission to clean up mail. |
| `gmail_subscription_cleanup_policy` | Owner-only create/update/pause/revoke of exact bounded policy and expiry; preview is default, enabled state requires explicit authorization. |
| `gmail_subscription_cleanup_run` | Read-only dry run or controlled approved write; only confirmed lists, authorized message selection, protected-message exclusions, caps, audit and restore references. |

Reuse `gmail_cleanup_status` and `gmail_cleanup_restore` for approved mailbox changes. Separate permissions for discovery, the external unsubscribe request and automatic Trash. Scheduling is an optional UACP capability, not an installed or enabled Gmail filter. Keep secrets and subscription registry out of the repository.

### 9.5 Acceptance additions

- Synthetic fixtures for currently unread vs previously read/marked unread, insufficient samples, lost history, shared senders with distinct lists, list spoofing, missing identifiers, and all protected categories.
- Verify no unsubscribe on mere inactivity without authorized list selection. Test invalid DKIM, forged headers, unsafe destinations/redirects, consent denial, unsupported provider, request timeout, duplicate requests, delayed/failed confirmations and manual confirmation provenance.
- Verify automatic Trash only after confirmed unsubscribe, elapsed grace, explicit in-scope standing approval (or per-run approval), current eligible exact list identity, message and byte caps, and revalidation. Test historical imports, mixed threads, receipts from same sender, resubscription, list identity changes, expired policy, stop/revoke mid-run, interrupted run recovery and restoration without re-subscribing. Zero permanent deletion calls, unintended sends or unauthorized network requests.
- Demonstrate synthetic read-only previews first, then separately authorized test-list unsubscribe with controlled test provider, then reversible Trash on dedicated test mailbox. Enable personal recurring cleanup only after a separate owner decision and acceptance gate. No live provider capability, OAuth, unsubscribe, scheduler or mail deletion has been tested by this proposal.

**Additional acknowledgements:** Google's Gmail Help, Gmail API label and history documentation, and published Google Workspace MCP catalog; RFC 2919 (R. Chandhok and G. Wenger, 2001) and RFC 8058 (J. Levine and T. Herkula, 2017), published through the RFC Editor/IETF. Standards and provider documentation are references; no provider code or RFC code components have been incorporated. Review applicable licenses and preserve notices if future work adopts any source or code samples.
