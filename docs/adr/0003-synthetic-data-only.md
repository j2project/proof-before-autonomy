# ADR-0003: Synthetic data only, enforced at the door

- Status: Accepted
- Date: 2026-12-22

## Context

A public demonstration invites people to paste things in. Real health information must never enter it.

## Decision

All people, payers, policies and service codes are fictional and visibly so (`SYN-` prefixes are required by the schema). Text shaped like a national ID, phone number, record number, email address or birth date is rejected before anything is stored. The rejection names the kind of pattern and never repeats the text. The same screen covers reasons, notes and names typed by staff.

## Consequences

- No licensed code sets are included. Service codes are invented.
- Pattern matching misses identifiers that do not look like one of these shapes, such as a real person's name. The banner on every page is the second line of defense.
- Results on this data say nothing about real requests.
