# ADR-0018: The public demo is a read-only copy

- Status: Accepted
- Date: 2026-12-27

## Context

Most people who open the repository will not install Python to look at it. The application has no sign-in ([security](../security-and-governance.md)), so putting it on a public server would let strangers write to a shared database. GitHub Pages can publish files, but it cannot run Python.

## Decision

Publish a copy made by the application itself. [build_demo.py](../../scripts/build_demo.py) starts it on an in-memory database, opens each page the way a visitor would, and saves the result.

- **What can be worked out in advance works.** The copy holds every lab run with every failure, every pair of queue filters, and every release test.
- **What records something is off.** Decisions, letters, approvals, labels and the emergency stop are switched off, and each form says so. So is the policy search, because it accepts any words. One example search is included.
- **Every page says that it is a copy,** when it was made, and how to run the real one.
- One case is approved by the simulated nurse reviewer while the copy is made, so that a recorded decision and its draft letters can be seen.
- The build stops if a page links to something that is not in the copy.

## Consequences

- The demo cannot show anything the application does not do. A change to a screen reaches the demo with the next build.
- It has no server, no database, no cookies and no outside requests. It stores one thing in the browser: the chosen theme.
- Personas cannot be switched. Each page is shown to the persona that can see the most of it, and names that persona.
- With JavaScript off, every case can still be read. The lab, the filters and the release tests need the script, and the page says so.
- Due dates pass. The date of the copy is on every page for that reason.
- The copy can break while the application works. [Tests](../../tests/test_demo_site.py) follow every link and every choice, and a [browser check](../../tests/ui/demo.mjs) uses the copy like a visitor.

## Alternatives considered

- **Host the application.** Rejected: it would need sign-in, a separate database for each visitor, and someone to look after it.
- **Run Python in the browser.** Rejected: a large download, and the strict content security policy would have to be loosened.
- **Screenshots or a video only.** Rejected: nobody can break the model in a picture.
