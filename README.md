# Universal Agent Control Plane (UACP)

<p align="center">
  <img src="docs/uacp-logo.png" width="104" alt="UACP control tower coordinating four agents">
</p>

**One control tower for your AI agents.**

Keep instructions, prompts and skills in one place. Update a code review checklist
once and share it with VS Code and other Model Context Protocol (MCP) hosts.

**[Windows quick start](docs/LOCAL_BETA_QUICKSTART.md)** ·
[LM Studio and Ollama](GUIDE.md#small-local-models-with-lm-studio-or-ollama) ·
[Development environment](docs/ENVIRONMENT.md) · [All MCP tools](docs/MCP_TOOLS.md) · [Technical guide](GUIDE.md)

<p align="center">
  <a href="https://github.com/Alan-VZ/universal-agent-control-plane/actions/workflows/ci.yml">
    <img src="https://github.com/Alan-VZ/universal-agent-control-plane/actions/workflows/ci.yml/badge.svg"
      alt="Default branch CI" /></a>
  <a href="https://www.python.org/downloads/">
    <img src="https://img.shields.io/badge/python-3.10%2B-3776AB.svg"
      alt="Python 3.10+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License: MIT" /></a>
</p>

## What can I do with it?

| Goal | How to get started |
| --- | --- |
| Share guidance across projects | [Validate the registry and choose a profile](docs/MCP_TOOLS.md#first-connection). |
| Reuse a trusted skill | Find it with `registry_search`, then inspect it with `skill_describe`. |
| Hand work to another agent | Save selected state in SQLite with `state_put`. Retrieve it with `state_get`. |

> [!IMPORTANT]
> [Local Beta 1](https://github.com/Alan-VZ/universal-agent-control-plane/releases/tag/v0.2.0-beta.1)
> is for one trusted workstation. Use stdio, review generated settings and keep HTTP
> on localhost. Windows service deployment is still experimental.

## Architecture map

<details>
<summary>Show the architecture diagram</summary>

<p align="center">
  <a href="docs/universal-agent-control-plane.png">
    <img src="docs/universal-agent-control-plane.png" alt="Universal Agent Control Plane current architecture"
         width="1200" />
  </a>
</p>

</details>

[Full-size image](docs/universal-agent-control-plane.png) ·
[How it works](GUIDE.md#architecture-map) · [Security](SECURITY.md) ·
[Cost controls](docs/AGENT_COST_CONTROLS.md)

## Development

[Current plan](docs/DEVELOPMENT_PLAN.md) · [Backlog](docs/UACP-TODO.md) ·
[Completed](docs/COMPLETED.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

<details>
<summary>The KISS Principle</summary>

**Keep It Simple, Shithead!**

- If it works, don't unnecessarily complicate it.
- If it's broken, find out why before changing it.
- If you're going to do it repeatedly, automate it.
- If you make a mess, clean it up.
- If you've already been given permission, quit asking.
- If you don't know, say so.
- If you're finished, stop.
- Don't create three new problems solving one.

**Don't spend more time explaining how you're going to do the work than it takes to do the work.**

</details>
