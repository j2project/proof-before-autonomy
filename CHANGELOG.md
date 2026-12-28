# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/). Before 1.0, minor versions may change interfaces.

## [Unreleased]

### Changed

- Case IDs are escaped in redirects, and preference cookies store the application's own values instead of the submitted text. CodeQL reported these three places. The earlier checks already kept redirects on the site and refused unknown values, so nothing changes for a person using the application.

## [0.3.0] - 2026-12-27

First tagged release. The code has been public since 23 December 2026. See the [release notes](docs/releases/v0.3.0.md).

### Added

- Case assessment with exact policy-version lookup, quoted evidence, citation checks and a twelve-rule router
- Human decisions with reasons, override codes, versioned amendments, draft letters and an appeal packet
- 120 golden cases, 60 held-out cases, 26 search queries and a promotion gate with locked thresholds and an exact paired test
- Judge calibration on 40 items with seeded reference labels (seeded, not human), and a blind labeling tool
- Eight simulated personas, two-person approval, emergency stop, rollback and a hash-linked audit log
- Web application, JSON API, FHIR-shaped endpoints, MCP server and command line
- Pages that open what needs attention and fold what is settled, with an icon family drawn for this subject
- Short transitions, a tooltip on every button, and forms that return you to the same place
- MCP server checked with MCP Inspector 2.13.0, a client separate from the SDK used in the tests
- Browser sweep for accessibility, reflow, target size, tooltips, keyboard use and pages that jump
- A read-only [online copy](https://j2project.github.io/proof-before-autonomy/) of the application, where the lab, the queue filters and the release tests work ([ADR-0018](docs/adr/0018-read-only-demo.md))

### Fixed

Since the code became public on 23 December:

- A criterion whose quote is not in the document was still shown as Met. It is now shown as "Quote not found" ([ADR-0019](docs/adr/0019-show-a-forged-quote-as-a-failure.md)). The routing was already safe and has not changed.
- The README and the lab gave the wrong reason for the better score of `lenient-2.1`. It reads more phrasing. Hiding conflicts between records costs it cases.
- The badge on a draft letter explained policies instead of letters.
