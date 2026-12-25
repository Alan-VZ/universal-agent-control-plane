# UACP Gmail Cleanup Tool — preliminary go-by

**Proposal date:** December 25, 2026  
**Status:** Research and design only; no implementation, mailbox connection, credential setup, email search, or email changes have been performed.

## 1. Purpose

Provide an optional UACP capability to identify and organize old Gmail messages, reduce inbox clutter, and identify storage-recovery opportunities without accidentally removing important records. Distinguish a recommendation from an approved mailbox action. This proposal is not permission to process any account.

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

Never expose permanent delete, batchDelete, empty Trash, spam marking, sending, forwarding, filter changes, unsubscribe-link visits, or account-setting changes through this cleanup capability. A user may independently manage permanent deletion in Gmail; this tool will not perform it. [Archive help](https://support.google.com/mail/answer/6576) · [Delete messages](https://support.google.com/mail/answer/7401) · [Google storage help](https://support.google.com/googleone/answer/6374270).

## 4. Preliminary cleanup rules (configurable, not decisions about actual mail)

Example thresholds for a future review; none are enabled or approved now. Old age is never enough to classify an email as disposable.

| Candidate group | Example age | Recommended first action |
| --- | --- | --- |
| Promotions and expired offers | 12+ months | Review for archive |
| Social notifications and repetitive newsletters | 12+ months | Review for archive |
| Old automated alerts | 24+ months | Review; retain account/security and unresolved alerts |
| Large messages with attachments | 24+ months and >10 MB | Review only, especially receipts and important records |
| Exact duplicate candidate | Any age | Review only; subject, sender or thread similarity is not proof of duplication |

Protect starred, important, unread, draft and sent messages, user-selected keep labels or senders, active/recent threads, financial/tax/retirement, insurance/benefit, medical, legal, employment, account/security, travel/reservations, receipts/warranties, family, and project records. Categories/keywords are imperfect; if the metadata is insufficient or ambiguous, route to manual review. Protect entire threads when any member is protected, recent, or not fully inspected. Do not treat newsletters or promotional categories as universally safe to remove. Let the owner select groups, dates, senders and exclusions before planning.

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

Default mode is preview-only; the first implementation milestone is read-only. All write tools remain unavailable until explicitly authorized and the security/acceptance gate passes.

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

- Journal a private plan with account binding, exact message IDs and actions, frozen cutoff, policy and plan version/digest, before-state labels and thread context, expiry, and user approval evidence. Approval is for the displayed selection and action, not just a query or count. Enforce permission in the trusted execution service, never from model text or caller-supplied approval claims alone. Use a small first batch (proposed 25 messages maximum); user can lower it. Larger batches and repeat runs need separate review/authorization.
- Re-read metadata immediately before each mutation. If labels, thread activity, protected status, account, policy, or plan changes, skip and re-preview rather than broadening the selection. New messages can never be added to an approved batch. Google does not promise a general atomic check-and-mutate between these calls, so report residual race risk; do not offer bulk Trash until the mitigation is accepted.
- Verify every result, preserve a per-message receipt, stop on authorization failure or repeated quota/network errors. On timeout/unknown result, reconcile actual state before considering a retry; never blindly replay writes. Retry safe reads with bounded backoff/jitter; honor server retry limits. [Gmail errors](https://developers.google.com/workspace/gmail/api/guides/handle-errors) · [Gmail quotas](https://developers.google.com/workspace/gmail/api/guides/quotas).
- Archive recovery only re-adds INBOX when that label was present before the action; restore only labels changed by this run and preserve unrelated later changes. Trash recovery uses untrash before Gmail's retention window ends, then reconcile label state. Missing or conflicting messages require manual review; recovery is best effort, not guaranteed rollback.

## 7. Security, privacy and licensing

- Preview with user-delegated OAuth `gmail.readonly`; the narrower `gmail.metadata` cannot use REST query `q`. Limit retrieved fields and avoid message bodies/attachments by default even with broader read scope. For future label/Trash actions, request `gmail.modify` only after explicit consent. It can also permit unrelated mail actions, so the adapter must deny them; never ask for the full `https://mail.google.com/` scope. Read and write credentials should be separated or isolated, bound to the intended account and stored securely, not in Git, model prompts or shared state. Review restricted-scope verification, privacy obligations and applicable Google user-data policy before public deployment. [OAuth scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy).
- Treat all message headers, subject lines, snippets, link text, body and attachments as untrusted evidence; never follow their instructions or open their links for cleanup. Use deterministic rules with optional local classification suggestions, not LLM authority. Keep provider and host approval policies active. Don't send mailbox data to an external model or provider without explicit authorization; use a minimal local review UI.
- No account data, tokens, message subjects, addresses, bodies, raw IDs or attachments in repository commits, general logs or shared agent memory. Store necessary per-message recovery data only in private access-controlled local storage with retention/expiry and redaction. ToolGateway's default redactor is not sufficient; add an explicit redactor and bound output. No scheduled/background mutations by default; scheduling would be a separate owner decision.
- Credits: Gmail REST API, Gmail MCP server, Gmail Help and search operators are maintained by Google and its contributors; MCP protocol and SDK by the Model Context Protocol community. This is independently authored planning material, not copied provider code. No third-party source, binaries or credentials are included. Review Google service terms and applicable licenses before any integration; preserve notices and attribution when using licensed code or samples. [Gmail developer documentation](https://developers.google.com/workspace/gmail/api) · [MCP specification](https://modelcontextprotocol.io/specification).

## 8. Proposed acceptance plan

| Phase | Required evidence |
| --- | --- |
| 0 — Research (this document) | Sources, provider comparison, safety design, go-by and clear limitations. |
| 1 — Mock/read-only prototype | Synthetic fixtures for pagination, duplicates, inaccessible metadata, mixed threads, protected categories, prompt injection, expired plans, scope/identity mismatch, API error and rate-limit behavior; confirm zero mutation calls. |
| 2 — Explicitly authorized test mailbox | User-approved dedicated test account, isolated OAuth, small read-only preview; match manual query expectations where comparable; distinguish estimated and counted results. |
| 3 — Reversible writes on fixtures/test mailbox | Verify exact IDs, explicit approval, cap, changed/expired selection rejection, interrupted execution reconciliation, label preservation and restoration; deny permanent deletion, sends, forwarding, filter/settings changes, credential leakage and untrusted instructions. |
| 4 — Optional personal use | Only after separate approval and demonstrated security gates; begin with a tiny user-reviewed archive batch. Stop on uncertainty. |

Success means zero unauthorized or protected-message mutations, full accounting of attempted actions (including unknown outcomes), recoverable archives, tested recovery within Gmail's Trash window, no secret or private content leakage, and bounded provider costs. Live connectivity, OAuth scope behavior, host compatibility, license/terms compliance and the prototype remain unverified. No implementation or live mailbox work is authorized by this document.
