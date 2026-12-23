# Security

## Report a problem

Use **Security > Report a vulnerability** on this repository's GitHub page. Please do not open a public issue. Include the steps, what happened and what you expected. Never include real personal or health information, even to show that a check failed: describe the pattern instead.

## Supported versions

Only the latest release gets fixes.

## Scope

This is a local demonstration with simulated personas and **no sign-in**. Do not put it on a public network. Anyone who can reach it can choose any persona.

These are worth reporting:

- A way to get an approval recommendation from missing, conflicting, outdated or planted evidence
- A denial that a person did not make
- Document text appearing in a trace, log or error
- A write through MCP while write tools are off
- An edit to the audit log that the integrity check misses

The [threat model](docs/security-and-governance.md) lists known limits.
