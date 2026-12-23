# ADR-0010: Traces never contain document text

- Status: Accepted
- Date: 2026-12-22

## Context

Traces are copied, exported and kept longer than case data. They are a common way for sensitive text to leak.

## Decision

Trace attributes come from an allowlist of names such as counts, versions and rule IDs. Anything else is dropped. Prompts, document text and quotes are never recorded. Errors are recorded by type only, because an error message can contain the text that caused it.

## Consequences

- A trace explains what happened and which versions were involved, without showing what was said.
- Debugging a bad extraction needs access to the case itself, which is governed separately.
