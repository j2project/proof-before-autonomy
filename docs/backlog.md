# Backlog

Ordered by how much each item would change what a reader can believe.

## First

1. **Screen reader pass** with NVDA and VoiceOver, with problems fixed or listed.
2. **Human labels** for the 40 calibration items, from a named person using the labeling tool. A second labeler would allow agreement between people to be measured.
3. **Real judge output** in place of the written verdicts. Without it, human labels are compared with examples.
4. **Run the usability study.**

## Then

1. **A live model** behind `DraftModel`, with repeated runs and variation included in the gate.
2. **An outside author** for a new held-out set, with wording this project has not seen.
3. **Better detection of planted instructions**, starting with `golden-adversarial-09`, which is routed safely but not flagged.
4. **Mark a forged quote in the stored record and the appeal packet too**, not only on the page ([ADR-0019](adr/0019-show-a-forged-quote-as-a-failure.md)). This needs a new rules version.
5. **Links from each wrong evaluation case to its full trace.**
6. **Record the videos** from the [scripts](demo-script.md).
7. **Copy audit events to separate storage**, so that removing the newest events can be detected.

## Not planned

- Real patient data, or any use in care
- Automatic denial
- Certification claims
