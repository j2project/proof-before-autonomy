# Verification record

Version 0.3.0. This record covers two rounds:

- **23 December 2026:** the first public commit, on one Windows 11 computer with Python 3.12.10 and Microsoft Edge, and then on GitHub, on Linux and Windows ([CI run](https://github.com/j2project/proof-before-autonomy/actions/runs/51393824357)).
- **27 December 2026:** the code for the `v0.3.0` tag, from a fresh clone on the same computer, with Google Chrome. Rows marked with this date were repeated then.

The other rows are from 23 December. No data set, threshold, policy, prompt or routing rule has changed since. GitHub runs its own checks on the pull request, on `main` and again on the tag.

Read [what was not checked](#not-checked) first if you want to find problems.

## Checked

| Check | Result | Repeat it |
| --- | --- | --- |
| Format, lint, types | Pass, 27 December | `uv run python scripts/check.py` |
| Automated tests | 331 of 331 pass, 95.9% coverage of lines and branches, 27 December | Same command |
| Case sets and decision index match their source | Pass, 27 December | Same command |
| Static accessibility and security rules | Pass, 27 December | Same command |
| Gate outcomes | `broad-2.0` passes. `lenient-2.1` and `marginal-1.1` are refused, as designed, 27 December | Same command, or [evaluation report](evaluation.md) |
| Browser sweep | 174 views (29 states, 2 themes, 3 widths), no problems found, 27 December | `uv run node sweep.mjs` in `tests/ui` |
| Read-only online copy | 88 pages. Every link and every choice in a form leads to a page, and no form that records something can be used. 132 views in a browser (22 pages, 2 themes, 3 widths), no problems found, 27 December | `uv run python scripts/build_demo.py`, then `node tests/ui/demo.mjs` |
| Review with only a keyboard, and with JavaScript off | Pass | Part of the sweep |
| The page stays in place, within 2 pixels, when a form is sent | Pass for a refused decision, a recorded decision, a theme change and a policy approval | Part of the sweep |
| Install from the lock file in a clean copy, run the demo, build the package | Pass. The install downloads packages. The demo needs no network or key | `uv sync --locked`, then `uv run proof-before-autonomy demo` |
| Download the public repository, install it and run every check | Pass, 10 of 10 gates | Download the ZIP from GitHub, then run the commands above |
| MCP over standard input and output, with the Python SDK client | 7 read tools by default, 10 when an operator turns writes on | Part of the automated tests |
| MCP with a separate client, MCP Inspector 2.13.0 in command-line mode | Pass. It listed 7 read tools, 2 resources and 2 prompts, and called 2 tools. An unknown case returned a clear error. A call to record a decision was refused, because that tool does not exist by default | [Commands](../docs/interfaces.md#try-it-with-mcp-inspector) |
| Tests, gates and demo on Linux and Windows | Pass | [CI run](https://github.com/j2project/proof-before-autonomy/actions/runs/51393824357) |
| Browser sweep in Chromium on Linux | Pass | Same run |
| Container builds, starts and answers its health check. Image scan finds no critical problem that has a fix | Pass | Same run |
| Secrets in the Git history | None found (gitleaks) | Same run |
| CodeQL for Python, JavaScript and workflow files | Completed. Its three alerts, all in `pages.py`, were answered after 0.3.0 ([changelog](../CHANGELOG.md)) | [CodeQL run](https://github.com/j2project/proof-before-autonomy/actions/runs/51393824398) |
| Known vulnerabilities in dependencies | None reported for Python (pip-audit) or Node (npm audit) on this date | `npm audit` in `tests/ui`. CI runs both |
| Markdown, YAML and internal links | No problems | |

### Do the checks notice when something breaks?

On 23 December, two changes were made on purpose in a separate copy, and then undone:

| Sabotage | What happened |
| --- | --- |
| Rule R07 proposes approval when records disagree | 13 tests failed, and the gate refused all three releases |
| Threshold for unsafe approvals raised from 0 to 10 | The gate refused to run (`ThresholdDriftError`) |

The first time R07 was broken, the tests failed but the gate still promoted a release, because it compared unsafe approvals only with the active release. That limit is now absolute ([ADR-0015](../docs/adr/0015-absolute-unsafe-approval-limit.md)), and the table shows the result after the change.

On 27 December, five more were made in separate copies: a switched-off field left on, one lab failure not built, links that work only at the root of a site, the "read-only copy" notice removed, and a forged quote shown as met. The tests caught all five.

## Review before release

An adversarial review of the code reproduced 15 defects that the 163 tests at that time had missed. All 15 were fixed. The most serious were:

- A form answer of "false" was read as a confirmed fact.
- An exemption could rest on a quote that was never checked.
- A case could be decided on a policy version that had since been replaced.
- The statistical check in the gate was too lenient for small samples ([ADR-0014](../docs/adr/0014-exact-paired-test.md)).
- Editing a decision in the database was not detected.

The tests in [test_guarantees.py](../tests/test_guarantees.py) attack these promises directly. The review was part of this project. It was not an outside audit.

A second review, before the `v0.3.0` tag, reported nine problems. All nine were fixed or, where the stored record is concerned, written down as a known limit. The most serious were:

- The README and the lab gave the wrong reason for the better score of `lenient-2.1`. It gains 10 simple cases by reading more phrasing, and loses 6 by hiding conflicts.
- The script that builds the online copy could report success and leave the old copy in place, or delete files it had not made.

Work on the online copy also uncovered a page that showed a criterion as Met beside a forged quote ([ADR-0019](../docs/adr/0019-show-a-forged-quote-as-a-failure.md)).

## Not checked

| Item | Status |
| --- | --- |
| Release workflow | Written. It runs for the first time when the `v0.3.0` tag is pushed |
| Workflow that publishes the online copy | Written. It runs for the first time on the pull request for 0.3.0 |
| macOS | Not run |
| Firefox and Safari | Not run. Only Edge, Chrome, and Chromium on Linux |
| Other MCP clients, such as desktop assistants | Not tried |
| Screen readers, voice control, and people with disabilities | Not tested |
| Human reference labels | 0 of 40. All reference labels are seeded, not human |
| A live language model or a live judge | None is connected |
| Usability study | Protocol only. The folded layout ([ADR-0016](../docs/adr/0016-open-what-needs-attention.md)) has been measured but not tried with people |
| Load, and long-running use | Not tested beyond 24 cases at once |
| FHIR conformance | Not tested and not claimed |
| Outside security review or penetration test | Not done |
