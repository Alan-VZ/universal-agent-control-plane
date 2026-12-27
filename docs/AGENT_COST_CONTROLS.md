# Agent cost controls and stopping rules

[UACP home](../README.md) · [Shared instructions](../registry/instructions/global.md) · [Tool reference](MCP_TOOLS.md)

## Before starting

Assign one owner to the task. Write down the desired outcome, how to check it,
the allowed paid services and a finite allowance. Share the same record with
every agent. A subscription, API key or connected server alone grants no budget.

| Activity | Default stopping point |
| --- | --- |
| Paid work, cloud delegation or automated review | No launch without explicit approval and a finite allowance |
| Review, when authorized | One initial review and one follow-up verifying prior fixes |
| Active agent work | Default 15 minutes from task start unless the owner sets a different deadline |
| Same defect | Stop before repeating a failure without new evidence |
| Ordinary CI | Test locally first and batch one submission. Account for automatic checks before pushing. |
| Native acceptance | Separate authorization for each run |
| Unrelated findings | Record for later. Hold release for an unresolved safety blocker. |

The first limit reached wins. Stop on success even if budget remains. Do not
split work into new tasks, change branches or restart a conversation to reset
counts. Only the owner may extend the allowance. Never retry paid calls automatically.

## Budget before retries

Choose a hard spending limit in the provider account where available. Record the
task ID, owner, start and deadline in UTC, currency or credit unit, approved
total, amount spent and outstanding reservations. Include independent reviewers.
Their judgment is useful. Give each reviewer a separate question and a share
of the same allowance. Never let an automated review trigger another review.

Use the provider's billable total when available. Otherwise price input,
cached input, output and any separately billed tokens at their respective
rates. Include tool fees, minimum charges and other billable services.
Do not double-count usage already included in a reported total.

For example, with a hypothetical $2 allowance, $1.20 spent and $0.40 reserved
for a second reviewer, only $0.40 is free. A call with a $0.50 maximum must
stop before dispatch. If the price or maximum is unknown, pause paid activity.
A raw token count cannot be compared across providers without pricing.

The host must reserve funds before dispatch and reconcile actual usage
afterwards. These are operating instructions. UACP does not receive a live
Copilot invoice, enforce a host timer or maintain a shared dollar ledger.
For a local model, use elapsed time or a token ceiling to limit resource use.
Never assume a local model makes a connected cloud tool free.

## Example handoff

> Task PR-21, owner Alan. Verify a shutdown fix with focused tests.
> Deadline reached, one review and one verification completed. CI submitted once.
> Native run unauthorized. Cost unknown. Stop. Preserve logs and commit IDs.
> Record the remaining timeout separately and wait for the owner.

## What clients receive

The repository uses AGENTS.md. The standard UACP MCP server and ToolGateway MCP
server send stop rules in their initialization instructions. The default registry
profile also provides them through `instructions://effective/default` and
`registry_resolve`. The code-review prompt requests a report only.

For LM Studio or another MCP client, verify the server command points to the
updated checkout and interpreter. Restart that server and reconnect. Request
`registry_resolve` with `{"profile":"default"}` and look for “Bounded work and
cost control”. Ask the agent to restate the limits before a paid task.
If the host ignores instructions, copy the shared rules into its persistent
instructions and disable unattended paid actions. Update installed copies separately.

## Enforced limit for the built-in paid tool

Set the following in the UACP server environment to disable paid Perplexity calls.

```json
{
  "UACP_PERPLEXITY_DAILY_LIMIT": "0"
}
```

Omitting the variable allows two attempts per UTC day. An owner can set one to
six decimal digits. Zero blocks calls. Invalid values or inaccessible counter
storage block dispatch. Restart the server after changing settings. Use the
same limit and persistent UACP_DATA_DIR for every process sharing the allowance.

The server reserves each attempt atomically in `paid-calls.sqlite3` before
contacting the provider. Failures consume attempts too. Restarting preserves
counts. The counter stores UTC dates and totals only. Changing the data root
or deleting the database loses continuity. Keep it outside version control.
This counts requests, not dollars or tokens. A single request can cost more
than expected. Disable this route if a monetary ceiling cannot be guaranteed.

## Limits outside UACP

An MCP connection does not give UACP control over an editor, terminal, other
servers, GitHub review triggers, model inference or provider accounts.
The review and retry rules are instructions. UACP cannot enforce them across
independent clients. The local counter only gates `perplexity_answer`.
It cannot cap Copilot credits or calls made directly by other tools.

Before unattended work, verify provider-side spending controls and review
automation separately. Disable automatic review requests or paid overages
where appropriate. Treat an alert as a notification unless the provider
explicitly blocks further charges. If unsure, keep paid automation off.
