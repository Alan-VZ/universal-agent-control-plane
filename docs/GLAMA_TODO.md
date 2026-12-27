# Glama and workstation follow-up

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

- [x] Mark both path overrides optional, document defaults and blank values, add the [Inspector quick
  start](GLAMA_INSPECTOR.md) and handle empty and whitespace-only overrides consistently.
- [ ] Bundle a small demonstration registry with public sample profiles and safe examples.
- [ ] Verify packaged registry availability in CI by installing the wheel outside the checkout and
  validating the registry.
- [ ] Test a clean second-laptop installation, VS Code discovery, restart, recovery and uninstall without
  relying on developer paths.
- [ ] Add a disposable demonstration mode with isolated sample state and cleanup, without credentials or
  access to real agent history.
- [ ] Design authenticated multi-computer operation with encrypted transport, per-agent authorization,
  revocation and audit records. Keep loopback defaults.
