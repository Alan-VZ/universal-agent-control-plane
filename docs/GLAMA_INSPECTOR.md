# Try UACP in Glama Inspector

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

Use public examples and disposable data only. The sandbox runs separately from
your computer. Keep API keys, personal files and real agent history out of it.

1. Open the [UACP listing](https://glama.ai/mcp/servers/Alan-VZ/universal-agent-control-plane)
   and select **Try in Browser**.
2. Remove both optional entries with the trash icons. This also works around
   older builds that interpret blank strings as the current working directory.
   Review Glama's terms and sandbox warning before selecting **Start Inspector**.
3. In Tools, call `registry_validate` with `{}`. Check that `valid` is true
   and `errors` is empty. Stop here if validation fails.
4. Call `registry_search` with `{"query":"review"}`. Inspect the returned paths
   and excerpts. A successful search can have zero matches.

These two checks require no model key or skill execution. The hosted revision
may differ from your checkout. Record the version if available and the first
error, excluding sensitive data.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing manifest | The sandbox needs the registry folder containing manifest.yaml. Set optional `UACP_REGISTRY_ROOT` only to a known directory inside the sandbox. The source default is `<project>/registry`. |
| SQLite or log startup error | Check whether the sandbox permits writes to `<project>/.data`. If provided, use a documented writable sandbox directory for optional `UACP_DATA_DIR`. |
| Missing tools | Compare the hosted version with the [tool reference](MCP_TOOLS.md). A local commit does not update Glama. |

If the host provides neither a registry nor a writable location, use the
[local setup](../README.md#optional-environment-variables) and report the
packaging issue. A path on your laptop cannot upload files into the sandbox.

During the Local Beta 1 review, the backend was initially unavailable. Reconnecting once worked.
Validation passed and searching for `review` returned `prompts/code-review.md`. The sandbox listed
seven tools and its revision was unconfirmed. The local beta listed 26.

[Track the remaining demonstration and installation work](UACP-TODO.md#glama-and-workstation-follow-up).
