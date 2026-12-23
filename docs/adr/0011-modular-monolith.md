# ADR-0011: One package with strict internal layers

- Status: Accepted
- Date: 2026-12-22

## Context

A diagram with many services looks impressive and would be mostly network code here.

## Decision

Ship one Python package. `domain` is pure and imports nothing from the outer layers. The service layer holds permissions and transactions. The web pages, JSON API, FHIR endpoints, MCP server and command line are thin adapters over the same service.

## Consequences

- A rule is enforced once and applies to every interface.
- Boundaries are kept by convention and review, not by the network.
- The natural first split, if load required it, is evaluation runs into a worker.
