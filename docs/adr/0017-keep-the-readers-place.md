# ADR-0017: Keep the reader's place without a client-side application

- Status: Accepted
- Date: 2026-12-23

## Context

Every action is a form that reloads the page ([ADR-0009](0009-server-rendered-pages.md)). That is simple and works without JavaScript, but it felt jumpy. In a 1280 by 720 window the page moved about 200 pixels when a decision was recorded, and 668 pixels when a policy was approved. Confirmations pushed the content down, and the menu shifted by up to 3 pixels between pages.

## Decision

Keep full page loads and remove the causes:

- Before a form is sent, the script stores the scroll position, the open sections and the panel that was used. The next page restores them before it is drawn, and moves keyboard focus to that panel or to the error.
- Confirmations float over the page. Errors appear beside the button that caused them.
- The browser cross-fades between pages. Folded sections and fields that appear on request grow into place. Both are plain CSS.
- Menu labels keep one weight, the scrollbar track is always present, busy buttons keep their size, and fonts are cached.

## Consequences

- The same three actions now move the page by no more than 2 pixels. The browser sweep fails if that changes.
- Without JavaScript everything still works, and the browser decides where each page opens.
- A browser that lacks a motion feature shows the change at once. Only Edge has been checked.
- The script is longer than ADR-0009 describes. It still holds no application state beyond one stored position, which is deleted when it is read.

## Alternatives considered

- **Swap parts of the page with htmx everywhere.** Rejected: focus, page titles, error pages and downloads would each need special handling.
- **A client-side framework.** Rejected for the reasons in ADR-0009.
