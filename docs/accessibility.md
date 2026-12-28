# Accessibility

The target is WCAG 2.2 level AA, with 44-pixel controls, which is stricter than AA asks. This page says what was checked and what was not. It is not a conformance claim.

## Checked

The [browser sweep](../tests/ui/sweep.mjs) opens every screen state in light and dark themes at 320, 768 and 1280 pixels. The states include empty, error, not permitted, stopped, abstained, success, and one with every folded section open. In each one it checks:

- axe-core rules for WCAG 2.0, 2.1 and 2.2, levels A and AA
- No sideways scrolling of the page
- Buttons, fields, menus and choices of at least 44 by 44 pixels
- A tooltip on every button
- No script errors

It then completes a review twice: once with only the keyboard, checking for a visible focus ring at each step, and once with JavaScript off. With motion on, it submits forms and checks that the page stays where it was. The latest result is in the [verification record](../reports/verification.md).

The [online copy](adr/0018-read-only-demo.md) has [its own check](../tests/ui/demo.mjs), with the same rules, themes and widths. It also confirms that a button that cannot work never looks usable.

## Choices worth knowing

- Status always has an icon and words. Color is a third cue, and each color has one job: teal for evidence that is there, amber for look closer, rose for something wrong, indigo for a person's turn.
- Each icon shows its subject, with one filled part on what matters, such as the empty row in a form. Icons are hidden from screen readers because the words beside them say the same thing.
- What needs attention is open. Settled detail is folded behind a heading that says what is inside ([ADR-0016](adr/0016-open-what-needs-attention.md)). Following a link into a folded section opens it.
- A field that applies only to some answers appears with that answer, such as the reason for disagreeing with the system.
- Selecting a status shows what it means. Escape closes it and returns you to the same place.
- Errors say what to do next, and keep what you typed.
- Wide tables scroll inside their own region, which can be focused with the keyboard.
- Motion is short, about a fifth of a second, and only shows what changed. It is turned off when your system asks for less.
- After a form is sent, the page returns to the same place with the same sections open, and keyboard focus stays there ([ADR-0017](adr/0017-keep-the-readers-place.md)).
- Confirmations float over the page until you dismiss them, and are announced to screen readers.
- Tooltips open on hover and keyboard focus, stay while the pointer is on them, and close with Escape. Touch screens do not show them, so no instruction exists only in a tooltip.

## Not checked

- **No screen reader pass.** Structure and names are tested by rules only. This is the largest gap.
- **No testing with disabled people.**
- No forced-colors, 400% zoom or voice-control pass. 320 pixels is the same width as 400% zoom on a 1280-pixel screen, but text-only zoom was not tried.
- The API reference page comes from FastAPI and was not checked. It also loads its viewer from a public CDN, so it needs a connection.

Automated rules find only some problems. Please [report barriers](../.github/ISSUE_TEMPLATE/accessibility.yml).

## Contrast

Measured from the stylesheet by `uv run proof-before-autonomy checks --contrast`. Text needs 4.5:1. Icons, borders of controls and focus rings need 3:1.

| Theme | Text or mark | Background | Ratio | Needed |
| --- | --- | --- | --- | --- |
| light | text | surface | 18.58:1 | 4.5:1 |
| light | text | page | 17.09:1 | 4.5:1 |
| light | muted | surface | 6.19:1 | 4.5:1 |
| light | muted | page | 5.69:1 | 4.5:1 |
| light | accent | surface | 6.21:1 | 4.5:1 |
| light | accent | page | 5.71:1 | 4.5:1 |
| light | on-accent | accent | 6.21:1 | 4.5:1 |
| light | pass | pass-soft | 5.42:1 | 4.5:1 |
| light | watch | watch-soft | 5.09:1 | 4.5:1 |
| light | block | block-soft | 6.52:1 | 4.5:1 |
| light | text | pass-soft | 16.23:1 | 4.5:1 |
| light | text | watch-soft | 16.46:1 | 4.5:1 |
| light | text | block-soft | 15.8:1 | 4.5:1 |
| light | info | info-soft | 7.63:1 | 4.5:1 |
| light | neutral | neutral-soft | 7.2:1 | 4.5:1 |
| light | text | info-soft | 16.1:1 | 4.5:1 |
| light | text | neutral-soft | 16.0:1 | 4.5:1 |
| light | accent | pass-soft | 5.42:1 | 4.5:1 |
| light | accent | watch-soft | 5.5:1 | 4.5:1 |
| light | on-chapter | chapter | 17.09:1 | 4.5:1 |
| light | pass | surface | 6.21:1 | 4.5:1 |
| light | block | surface | 7.67:1 | 4.5:1 |
| light | control | surface | 4.63:1 | 3.0:1 |
| light | control | page | 4.25:1 | 3.0:1 |
| light | focus | surface | 5.75:1 | 3.0:1 |
| light | focus | page | 5.29:1 | 3.0:1 |
| dark | text | surface | 15.57:1 | 4.5:1 |
| dark | text | page | 17.09:1 | 4.5:1 |
| dark | muted | surface | 7.71:1 | 4.5:1 |
| dark | muted | page | 8.46:1 | 4.5:1 |
| dark | accent | surface | 6.53:1 | 4.5:1 |
| dark | accent | page | 7.17:1 | 4.5:1 |
| dark | on-accent | accent | 7.17:1 | 4.5:1 |
| dark | pass | pass-soft | 5.83:1 | 4.5:1 |
| dark | watch | watch-soft | 7.17:1 | 4.5:1 |
| dark | block | block-soft | 5.92:1 | 4.5:1 |
| dark | text | pass-soft | 13.91:1 | 4.5:1 |
| dark | text | watch-soft | 14.16:1 | 4.5:1 |
| dark | text | block-soft | 14.77:1 | 4.5:1 |
| dark | info | info-soft | 7.42:1 | 4.5:1 |
| dark | neutral | neutral-soft | 6.56:1 | 4.5:1 |
| dark | text | info-soft | 14.18:1 | 4.5:1 |
| dark | text | neutral-soft | 14.52:1 | 4.5:1 |
| dark | accent | pass-soft | 5.83:1 | 4.5:1 |
| dark | accent | watch-soft | 5.94:1 | 4.5:1 |
| dark | on-chapter | chapter | 17.86:1 | 4.5:1 |
| dark | pass | surface | 6.53:1 | 4.5:1 |
| dark | block | surface | 6.25:1 | 4.5:1 |
| dark | control | surface | 3.93:1 | 3.0:1 |
| dark | control | page | 4.31:1 | 3.0:1 |
| dark | focus | surface | 7.89:1 | 3.0:1 |
| dark | focus | page | 8.66:1 | 3.0:1 |
