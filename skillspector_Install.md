# SkillSpector Installation and UACP Validation

<a href="README.md"><img align="right" src="docs/uacp-logo.png" width="64" alt="UACP home"></a>

## Purpose

SkillSpector is an NVIDIA open-source scanner for AI agent skills and plugins.
It detects suspicious instructions, dangerous code patterns, dependency risks,
policy violations, and description-behavior mismatches.

This document covers scanner installation and result interpretation. It is not the
authoritative definition of UACP's approval, publication, execution, or consumer
integration behavior:

- [UACP Umbilical - Integration Contract](docs/UACP_UMBILICAL.md) defines how
  independent projects submit, review, activate, and execute components.
- [UACP Component Lifecycle](docs/UACP_COMPONENT_LIFECYCLE.md) defines UACP's internal
  quarantine, approval, publication, worker, revocation, and recovery behavior.

## Status

| Capability | Status |
| --- | --- |
| SkillSpector CLI installation guide | Implemented documentation |
| Static and semantic scan commands | Implemented upstream; UACP integration is planned |
| Machine-readable scan reports | Implemented upstream; bounded UACP CLI parser exists; trusted scanner execution remains planned |
| MCP scan server | Implemented upstream; UACP registration is planned |
| UACP pre-import approval enforcement | Planned |
| UACP runtime capability enforcement | Planned |

"Implemented upstream" means that the behavior is provided by SkillSpector. It does
not mean that UACP has integrated or enforced it.

## Security Boundary

A scanner is evidence, not a sandbox and not a probability of malicious intent.
SkillSpector does not execute the skill it inspects. A successful scan does not
verify runtime behavior, and no skill or component should become active solely
because a scanner completed.

UACP's required validation boundary is documented in
[UACP Component Lifecycle](docs/UACP_COMPONENT_LIFECYCLE.md). UACP-mediated execution
must enforce permissions outside the generated code. Existing host and scanner
behavior cannot protect a process that bypasses UACP.

## Prerequisites

- Windows with PowerShell
- Python 3.12 or 3.13
- `uv` or `pipx` for an isolated CLI installation
- Network access to package registries and OSV only when OSV checks are approved

Python 3.12 or 3.13 is recommended for prebuilt YARA dependencies. Python 3.14 or
3.15 may require native source builds and a C toolchain.

Static scans do not require model credentials. Semantic scans require an approved
model provider and may send eligible file contents to that provider.

## Install the CLI

Using `uv`:

```powershell
uv tool install --python 3.13 skillspector
skillspector --version
where.exe skillspector
```

Using `pipx`:

```powershell
pipx install --python python3.13 skillspector
skillspector --version
where.exe skillspector
```

Pin an approved package release:

```powershell
$SkillspectorVersion = "<approved-release>"
uv tool install --python 3.13 "skillspector==$SkillspectorVersion"
```

For a pinned development Git revision:

```powershell
uv tool install --python 3.13 `
  "skillspector @ git+https://github.com/NVIDIA/SkillSpector.git@<full-commit-sha>"
skillspector --version
```

Record the package version and full Git revision where both are available. Several
Git revisions can report the same package version.

## Static and Semantic Scans

Static-only is the appropriate default for automatic preflight:

```powershell
skillspector scan .\candidate --no-llm
```

Static analysis can detect suspicious strings, dangerous code patterns,
dependencies, permission mismatches, and policy risks. It can still send
dependency names and versions to OSV.dev.

Semantic analysis is opt-in:

```powershell
skillspector scan .\candidate
```

Semantic analysis sends eligible skill contents to the configured model provider.
Do not enable it for sensitive repositories until the provider, data residency,
credentials, and organizational policy are explicitly approved.

Provider configuration is owned by SkillSpector. A local no-cloud Ollama option
can be configured for example as:

```powershell
$env:SKILLSPECTOR_PROVIDER = "ollama"
$env:SKILLSPECTOR_MODEL = "llama3.1:8b"
skillspector scan .\candidate
Remove-Item Env:SKILLSPECTOR_PROVIDER
Remove-Item Env:SKILLSPECTOR_MODEL
```

## Privacy and Data Egress

Before a scan:

- distinguish static and semantic providers;
- identify every destination receiving skill content or dependency metadata;
- obtain approval for hosted semantic providers;
- avoid sending credentials or private repositories through HTTP;
- use static-only analysis for the default local preflight;
- record provider, model, scanner, source revision, and report time.

Static scans can send dependency names and versions to OSV.dev. Semantic scans can
send eligible file contents to the configured provider. SkillSpector HTTP transport
is unauthenticated and restricted to loopback; use it only for approved local or
public targets and put an authenticating proxy in front if remote access is
required.

## Scan a Candidate

Never scan and activate directly from a shared working tree. A candidate should
remain outside active registries and host discovery directories until UACP
publishes an approved version.

For a local skill:

```powershell
$candidate = Resolve-Path .\quarantine\my-skill
skillspector scan $candidate --no-llm
```

For a Git repository, use a full commit SHA:

```powershell
$source = "https://github.com/<owner>/<repository>.git"
$commit = "<full-commit-sha>"
$candidate = Join-Path $env:TEMP "uacp-skill-$commit"

git clone $source $candidate
git -C $candidate checkout $commit

skillspector scan $candidate --no-llm `
  --format json
```

On Windows, omit `--output` for JSON scan reports. Capture stdout from this
invocation and persist it only after the process succeeds.

Scan the whole skill directory: `SKILL.md`, scripts, templates, nested resources,
hooks, MCP declarations, and plugin or instruction files can all affect behavior.

## Automated Scan Gate

### UACP adapter development status

The native authority development slice includes a bounded CLI report parser for
the success/completeness/mode/risk/`issues` fields described below. Parser success
does not establish evidence provenance. Ordinary clients cannot import a passing
scanner report into the service's authoritative evidence channel.

The current local Validator runs inventory and Python syntax checks only.
SkillSpector execution, offline/network restrictions and behavioral/runtime checks
have not been accepted; their status stays `Not run` and default aggregate
validation remains `Incomplete`. No real scanner or hosted analysis is invoked
by startup, preflight or fixture tests. See the
[native authority development/provisioning plan](docs/UACP_AUTHORITY_DEPLOYMENT.md).

On Windows, omit `--output` and capture the fresh JSON stdout from one invocation.
PowerShell 5.1 and 7 handle native output differently, so the integrating program
should capture bytes or text through a process API, then decode and parse it exactly
once. Capture the exit status immediately. Never read a pre-existing report after
a failed invocation.

```powershell
$jsonText = & skillspector scan $candidate `
  --no-llm `
  --fail-on-findings `
  --fail-on-incomplete `
  --format json
$exitCode = $LASTEXITCODE

if ($jsonText -is [System.Array]) {
    $jsonText = $jsonText -join "`n"
}

if ($exitCode -ne 0 -or [string]::IsNullOrWhiteSpace($jsonText)) {
    Write-Output "HOLD"
    return
}

try {
    $report = $jsonText | ConvertFrom-Json -ErrorAction Stop
} catch {
    Write-Output "HOLD"
    return
}

$requiredFieldsPresent =
    $null -ne $report.execution_successful -and
    $null -ne $report.analysis_completeness -and
    $null -ne $report.analysis_completeness.is_complete -and
    $null -ne $report.metadata -and
    $null -ne $report.metadata.llm_requested -and
    $null -ne $report.risk_assessment -and
    $null -ne $report.risk_assessment.recommendation -and
    $null -ne $report.risk_assessment.max_issue_severity -and
    $null -ne $report.issues

$typesAndPolicyMatch =
    $requiredFieldsPresent -and
    $null -eq $report.findings -and
    $report.execution_successful -is [bool] -and
    $report.execution_successful -eq $true -and
    $report.analysis_completeness.is_complete -is [bool] -and
    $report.analysis_completeness.is_complete -eq $true -and
    $report.metadata.llm_requested -is [bool] -and
    $report.metadata.llm_requested -eq $false -and
    $report.risk_assessment.recommendation -is [string] -and
    $report.risk_assessment.recommendation -eq "SAFE" -and
    $report.risk_assessment.max_issue_severity -is [string] -and
    $report.risk_assessment.max_issue_severity -eq "NONE" -and
    $report.issues -is [System.Array] -and
    $report.issues.Count -eq 0

if ($typesAndPolicyMatch) {
    Write-Output "READY_FOR_REVIEW"
} else {
    Write-Output "HOLD"
    $report | ConvertTo-Json -Depth 20
}
```

This is the CLI report shape: recommendation is under
`risk_assessment.recommendation`, while `safe_to_install` is an MCP verdict field.
The executable example requires explicit booleans for execution success and complete
analysis, matching `metadata.llm_requested=false` for a static-only request, a
string recommendation and maximum severity, and a valid empty `issues` array. It requires
`SAFE` and `NONE` under the sample policy. Other UACP policies must apply their own
issue and completeness checks. It must fail closed if coverage, issues,
requested scan mode, or report fields are missing or malformed.

If a retained copy is required, the integrating program should write only after
successful capture and parsing, to a fresh protected location using an atomic
replace implementation appropriate to the host. It must not use an existing report
as evidence for the failed invocation.

| Exit code | Meaning |
| --- | --- |
| `0` | Scan completed and no configured strict gate fired |
| `1` | Risk or an enabled gate fired |
| `2` | Input or execution error; no install verdict exists |

Exit code `0` is not an approval. UACP also requires complete coverage, no
unaccepted active findings, exact content and environment identity, a trusted
review decision, and successful publication. `READY_FOR_REVIEW` must not be
interpreted as active or approved.

The proposed UACP policy should require:

- block critical or high findings;
- block hidden instructions and tool poisoning;
- block unreviewed capability expansion;
- block vulnerable dependencies unless explicitly accepted and pinned;
- require fresh evidence after source or scanner changes;
- never use a baseline to suppress a finding before independent review.

## Interpreting Reports

- a numeric score is a weighted findings score, not a malware probability;
- `SAFE` is a scanner recommendation, not a guarantee;
- `CAUTION` can indicate incomplete inspection;
- HIGH or CRITICAL findings require manual behavior review;
- incomplete or failed analysis means the component is unreviewed;
- missing evidence is not a passing result;
- scanner disagreement requires human adjudication.

The scan's highest individual severity and coverage completeness should be
reviewed before the aggregate score. A separate scanner may provide a second
opinion for powerful or unfamiliar components, but disagreement alone is neither
approval nor rejection.

## Scanner Adapter Behavior

Planned UACP scanner adapters should:

- normalize only the fields supported by each scanner;
- retain original evidence and scanner-specific findings;
- record scanner package version and optional Git revision;
- record provider and model identity for semantic scans;
- preserve `Passed`, `Failed`, `Incomplete`, `Not run`, and `Not applicable`;
- retain raw report references and parse failures;
- make malformed or incomplete evidence fail closed;
- prohibit one adapter's pass from silently satisfying another adapter's policy.

The CLI adapter and MCP adapter must use separate parsers:

- CLI JSON validates `risk_assessment.recommendation`,
  `risk_assessment.max_issue_severity`, `execution_successful`,
  `analysis_completeness.is_complete`, `metadata.llm_requested`, and `issues`.
- MCP verdicts validate the MCP response fields, including
  `recommendation`, `safe_to_install`, `findings`, and returned completeness
  evidence. MCP `findings` must not be substituted for CLI `issues`.

Regression cases for a strict no-active-finding policy:

| Offline input | Required result |
| --- | --- |
| CLI-shaped report with the required success/completeness/mode fields and `issues: []` | `READY_FOR_REVIEW` only if every other required check passes |
| Report with required fields plus `issues` or `findings` containing a malformed entry | `HOLD` |

Adapters must not execute an untrusted skill, run MCP servers, or contact remote
targets unless that behavior is explicitly part of the requested validation
environment and is separately authorized.

## Cisco and Snyk as Optional Second Opinions

Cisco Skill Scanner is a reasonable second-opinion option for unfamiliar or
powerful skills, especially with an approved LLM judge. Snyk Agent Scan is useful
for broader inspection of agent components, including MCP servers and skills.

Neither scanner replaces UACP runtime permissions or sandboxing. Any second-opinion
stage should:

- use an isolated pinned candidate;
- record scanner and model versions and configuration;
- review MEDIUM findings and block HIGH or CRITICAL findings pending review;
- prefer an approved local or OpenAI-compatible endpoint;
- review commands and network behavior before consent;
- use disposable environments for untrusted MCP configurations.

This is a planned UACP policy area. It is not a claim that the repository currently
integrates these scanners.

## MCP Scanner Server

Install the MCP extra:

```powershell
uv tool install --python 3.13 "skillspector[mcp]"
skillspector --version
where.exe skillspector
```

Start stdio for local use:

```powershell
skillspector mcp
```

Example VS Code workspace configuration:

```json
{
  "servers": {
    "skillspector": {
      "type": "stdio",
      "command": "C:\\absolute\\path\\to\\skillspector.exe",
      "args": ["mcp"]
    }
  }
}
```

For Claude Code:

```powershell
claude mcp add skillspector -- skillspector mcp
```

The MCP server exposes scanning, not an approval workflow. UACP or a trusted
administrative consumer must still verify evidence, coverage, exact content,
permissions, and a human decision before activation.

## Baselines

Baselines can reduce repeated false-positive noise, but they must be reviewed and
version controlled. Treat baseline file creation separately from JSON scan report
`--output`: verify the pinned release's platform support for `baseline -o` before
automating it. Do not use `--output` for Windows scan reports:

```powershell
skillspector baseline .\candidate -o .skillspector-baseline.yaml
skillspector scan .\candidate `
  --baseline .skillspector-baseline.yaml `
  --show-suppressed
```

Do not accept a baseline automatically. Suppressed findings remain visible evidence
and must not become passing behavior simply because an earlier reviewer accepted
similar content.

## References

- NVIDIA SkillSpector: <https://github.com/NVIDIA/SkillSpector>
- SkillSpector scanning guide:
  <https://docs.nvidia.com/skills/scanning-agent-skills>
- Cisco Skill Scanner:
  <https://github.com/cisco-ai-defense/skill-scanner>
- Snyk Agent Scan:
  <https://github.com/snyk/agent-scan>
- UACP Umbilical contract: [UACP_UMBILICAL.md](docs/UACP_UMBILICAL.md)
- UACP component lifecycle: [UACP_COMPONENT_LIFECYCLE.md](docs/UACP_COMPONENT_LIFECYCLE.md)
