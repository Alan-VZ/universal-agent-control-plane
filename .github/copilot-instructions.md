# UACP workspace rules

Resolve the project root, approved tools and activity paths before work.
For UACP development follow docs/ENVIRONMENT.md and run
`.\.venv\Scripts\python.exe -I -B scripts/project.py check` on Windows
or `./.venv/bin/python -I -B scripts/project.py check` on POSIX.
Stop and log mismatches. Never fall back to PATH Python or user installs.
Other projects follow their own approved environment declarations.

Read [AGENTS.md](../AGENTS.md) and the [current plan](../docs/DEVELOPMENT_PLAN.md)
before editing, including after a restart. Recover prior attempts and approvals.
A reset never renews the allowance.

- Use verified free or subscription-included capacity for authorized work.
  Stop the affected tool before an overage or when coverage is uncertain.
  Resume only after verifying renewed capacity and current task authorization.
  Never auto-purchase, top up, switch to a paid fallback or retry to probe quota.
- Default extra spend is $0 across agents. No paid calls, automated review,
  cloud work or uncertain overage. Stop before an unverified charge.
- Set a UTC deadline before work. Default to 15 minutes of active work.
  Stop on success, at a limit or before repeating a failure without new evidence.
- Record progress and failures. Update affected documentation. Preserve the
  handoff and outstanding checks. Follow [cost controls](../docs/AGENT_COST_CONTROLS.md).
