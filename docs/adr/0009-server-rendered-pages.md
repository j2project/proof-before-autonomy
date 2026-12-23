# ADR-0009: Server-rendered pages with a little htmx

- Status: Accepted
- Date: 2026-12-22

## Context

The screens are forms, lists and documents. Accessibility and a strict content security policy matter more than rich interaction.

## Decision

Render HTML on the server with Jinja2. Use a vendored copy of htmx for one enhancement (filtering the queue) and about 100 lines of plain JavaScript for tooltips, full screen and shortcuts. Everything works with JavaScript turned off.

## Consequences

- No build step, no client-side state, and no inline scripts.
- Native elements such as `details` and `popover` carry most of the keyboard behavior.
- A design with live collaboration or heavy client state would need a different choice.
