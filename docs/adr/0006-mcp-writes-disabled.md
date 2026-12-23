# ADR-0006: MCP write tools are not registered by default

- Status: Accepted
- Date: 2026-12-22

## Context

An assistant connected over MCP reads untrusted documents and can be talked into calling tools. Tool annotations are hints that clients may ignore, and the MCP specification says to treat them as untrusted unless the server is trusted.

## Decision

The server registers seven read-only tools. Three write tools exist but are only registered when the operator starts the process with `PBA_MCP_WRITES=1`. Even then, each call needs an explicit confirmation, a reason, and a persona with permission. The persona comes from the operator's environment and is never a tool argument.

## Consequences

- By default there is nothing to exploit: a tool that is not listed cannot be called.
- `confirm` is supplied by the calling model, so it is a speed bump and not proof of human consent. Real consent belongs to the host application, and the role check is the actual control.
