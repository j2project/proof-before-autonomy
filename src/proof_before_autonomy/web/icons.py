"""The icon family: each drawing shows its subject, and one warm part shows what matters.

Every icon is drawn on a 48 by 48 grid with one line weight. The part with class
``w`` is the thing to look at: the empty row, the failed check, the planted line.
Icons always sit beside words, so they are hidden from screen readers.
"""

from __future__ import annotations

from markupsafe import Markup

_DOC = '<path d="M22 43H11a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4h17l9 9v7M28 5v9h9"/>'
# The project mark: a check comes first, and only then does the way continue.
_CHECKPOINT = '<circle class="w" cx="21" cy="24" r="14"/>'
_PERSON = '<circle class="w" cx="17" cy="16" r="7.5"/><path d="M4 42v-2a13 13 0 0 1 26 0v2"/>'

ICONS: dict[str, str] = {
    # Places in the application
    "queue": '<path d="m5 27 6-16h26l6 16"/><path class="w" d="M5 27h11l3 5h10l3-5h11v12a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3z"/><path d="M18 18h12"/>',
    "lab": '<path class="w" d="M14.500 28h19l6.600 10.500a3 3 0 0 1-2.600 4.500h-27a3 3 0 0 1-2.600-4.500z"/><path d="M17 5h14M20 5v14.500L14.500 28M28 5v14.500l5.500 8.500M20 36h.01M27 35h.01"/>',
    "policy": _DOC + '<path d="M14 21h12M14 28h7"/><circle class="w" cx="33" cy="30" r="6.500"/><path d="m29.500 35.500-1.500 8 5-2.500 5 2.500-1.500-8"/>',
    "evaluation": '<path d="M5 35a19 19 0 0 1 38 0zM11.500 22l2.500 2.500M24 16v3.500M36.500 22 34 24.500M24 35l8.500-13"/><circle class="w" cx="24" cy="35" r="4.500"/>',
    "governance": '<circle cx="13" cy="14" r="6"/><circle cx="35" cy="14" r="6"/><path d="M4 34a9.500 9.500 0 0 1 12-8.500M44 34a9.500 9.500 0 0 0-12-8.500"/><circle class="w" cx="24" cy="34" r="8.500"/><path d="m20 34 3 3 5-5.500"/>',
    "label": '<path class="w" d="M5 8a3 3 0 0 1 3-3h13l19 19a3 3 0 0 1 0 4.200L28.200 40a3 3 0 0 1-4.200 0L5 21z"/><circle cx="14.500" cy="14.500" r="3"/><path d="m21.500 26.500 4 4 7-8"/>',
    "audit": '<path d="M26 43H11a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4h17l9 9v10M28 5v9h9M14 20h10M14 27h6"/><path class="w" d="M27 31h12a4.500 4.500 0 0 1 0 9H27a4.500 4.500 0 0 1 0-9z"/><path d="M29.500 35.500h7"/>',
    # What the system proposes
    "ready": _DOC + '<path d="M14 21h9M14 28h6"/><circle class="w" cx="33.500" cy="33" r="9.500"/><path d="m29 33 3.200 3.200 5.800-6.500"/>',
    "missing": '<rect x="7" y="5" width="34" height="38" rx="4"/><path d="M14 13h4M23 13h11M14 35h4M23 35h11"/><rect class="w dash" x="12" y="18.500" width="24" height="11" rx="2"/>',
    "clinician": '<path d="M12 6H8v11a9 9 0 0 0 18 0V6h-4M17 26v5.500a10 10 0 0 0 20 0V26"/><circle class="w" cx="37" cy="20.500" r="5.500"/>',
    "conflict": '<path d="M16 34H8a3 3 0 0 1-3-3V9a3 3 0 0 1 3-3h16a3 3 0 0 1 3 3v2M11 14h9M11 20h5"/><rect class="w" x="21" y="15" width="22" height="28" rx="3"/><path d="M27.500 25.500h9M27.500 32.500h9M35.500 21l-7 16"/>',
    "stale": _DOC + '<path d="M14 21h8M14 28h5"/><circle class="w" cx="33" cy="33" r="10"/><path d="M33 27.500V33l4 2.500"/>',
    "planted": '<path d="M18 43h-7a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4h17l9 9v7M28 5v9h9M14 20l4 4-4 4"/><path class="w" d="M33 22.500 45 43H21z"/><path d="M33 30v6M33 39.500h.01"/>',
    "disagree": '<rect x="4" y="12" width="17" height="24" rx="3"/><path d="M9 20h7M9 26h4"/><rect class="w" x="27" y="12" width="17" height="24" rx="3"/><path d="M32 20h7M35 26h4M17 5h-7m0 0 3-3m-3 3 3 3M31 43h7m0 0-3-3m3 3-3 3"/>',
    "abstain": '<path class="w" d="M9 7h30a5 5 0 0 1 5 5v17a5 5 0 0 1-5 5H24l-9 8v-8H9a5 5 0 0 1-5-5V12a5 5 0 0 1 5-5z"/><path d="M16 20.500h16"/>',
    "offline": '<rect class="w" x="7" y="16" width="26" height="22" rx="5"/><path d="M20 16V9M20 6h.01M15.500 25h.01M24.500 25h.01M16 32h8M37 9l7 7M44 9l-7 7"/>',
    "unverified": _DOC + '<path d="M14 21h9M14 28h5"/><circle class="w" cx="31" cy="31" r="8.500"/><path d="m28.200 28.200 5.600 5.600M33.800 28.200l-5.600 5.600M37.200 37.200 43 43"/>',
    "halted": '<path class="w" d="M16.500 5h15L43 16.500v15L31.500 43h-15L5 31.500v-15z"/><path d="M15 24h18"/>',
    # Criteria
    "met": '<circle class="w" cx="24" cy="24" r="18"/><path d="m15.500 24.500 6 6 11.500-13"/>',
    "not_met": '<path class="w" d="M16.500 5h15L43 16.500v15L31.500 43h-15L5 31.500v-15z"/><path d="m17.500 17.500 13 13M30.500 17.500l-13 13"/>',
    "gap": '<circle class="w dash" cx="24" cy="24" r="18"/><path d="M18.500 19a5.500 5.500 0 1 1 8 5c-1.800.9-2.500 1.900-2.500 4M24 33.500h.01"/>',
    "exempt": '<circle class="w" cx="24" cy="24" r="18"/><path d="m11.500 11.500 25 25"/>',
    # Whose turn it is
    "person": '<circle class="w" cx="19" cy="14" r="8"/><path d="M4 42v-2a15 15 0 0 1 20.500-14M28 43l1.500-6L40 26.500l4.500 4.500L34 41.500z"/>',
    "escalated": _PERSON + '<path d="M38 32V9M31 16l7-7 7 7"/>',
    "unassisted": '<path d="M15 39h-5a3 3 0 0 1-3-3V9a3 3 0 0 1 3-3h17l8 8v7M27 6v8h8M13 17h9M13 24h5"/><path class="w" d="M19 34s5-8 13-8 13 8 13 8-5 8-13 8-13-8-13-8z"/><circle cx="32" cy="34" r="3"/>',
    "waiting": '<path class="w" d="M17 43c0-5.500 3-8.500 7-10.500 4 2 7 5 7 10.500z"/><path d="M10 5h28M10 43h28M14 5v7c0 6 10 8 10 12s-10 6-10 12v7M34 5v7c0 6-10 8-10 12s10 6 10 12v7"/>',
    "decided": '<path d="M19 26c0-5-3-7-3-12a8 8 0 0 1 16 0c0 5-3 7-3 12M7 43h34"/><path class="w" d="M10 26h28a3 3 0 0 1 3 3v6H7v-6a3 3 0 0 1 3-3z"/>',
    "packet": '<path d="M16 41H8a3 3 0 0 1-3-3V13a3 3 0 0 1 3-3h10l4 5h18a3 3 0 0 1 3 3v20a3 3 0 0 1-3 3h-8"/><path class="w" d="M16 23h16v20H16z"/><path d="M20.500 29.500h7M20.500 36h4"/>',
    "expedited": '<circle class="w" cx="27" cy="28" r="15"/><path d="M27 20v8l5 3.500M22 5h10M27 5v8M3 21h6M2 29h6M3 37h6"/>',
    "calendar": '<rect x="5" y="9" width="38" height="33" rx="4"/><path d="M5 19h38M15 5v8M33 5v8"/><rect class="w" x="12" y="25" width="11" height="10" rx="2"/><path d="M29 27h7M29 33h5"/>',
    # Releases and approvals
    "gate_open": _CHECKPOINT + '<path d="M2.500 24H7M35 24h10M40 18.500l5.500 5.500-5.500 5.500M14.800 24.500l4.500 4.500 8.200-9.500"/>',
    "gate_closed": _CHECKPOINT + '<path d="M2.500 24H7M35 24h3M45 15v18M15.800 18.800l10.400 10.400M26.200 18.800 15.800 29.200"/>',
    "seal": '<path class="w" d="M24 4 41 10v13c0 10.500-7 17-17 21C14 40 7 33.500 7 23V10z"/><path d="m16 24 6 6 11-12"/>',
    "draft": '<path class="w" d="M31 7.500 40.500 17 20 37.500 8 40l2.500-12z"/><path d="m26 12.500 9.500 9.500M27 42h15"/>',
    "release": '<path class="w" d="M24 4 42 13.500v21L24 44 6 34.500v-21z"/><path d="M6 13.500 24 23l18-9.500M24 23v21"/>',
    "slices": '<path class="w" d="M24 5 43 15 24 25 5 15z"/><path d="m5 24 19 10 19-10M5 33l19 10 19-10"/>',
    "running": '<circle class="w" cx="24" cy="24" r="18"/><path d="M11 25h7l4-10 5 18 4-8h6"/>',
    # Parts of a page
    "criteria": '<circle class="w" cx="11" cy="10" r="6"/><path d="m8.200 10 2 2 3.600-4M23 10h20"/><circle cx="11" cy="24" r="6"/><path d="M11 21v3.500M11 27h.01M23 24h16"/><circle cx="11" cy="38" r="6"/><path d="m8.800 35.800 4.400 4.400M13.200 35.800l-4.400 4.400M23 38h12"/>',
    "decision": '<path d="M24 6v36M14 42h20M8 13h32"/><path class="w" d="m3 28 5-15 5 15a5 5 0 0 1-10 0z"/><path d="m35 28 5-15 5 15a5 5 0 0 1-10 0z"/>',
    "documents": '<path d="M14 7V6a2 2 0 0 1 2-2h15l9 9v22a2 2 0 0 1-2 2h-3"/><path class="w" d="M10 11h15l9 9v21a3 3 0 0 1-3 3H10a3 3 0 0 1-3-3V14a3 3 0 0 1 3-3z"/><path d="M13 26h14M13 33h9"/>',
    "rationale": '<path class="w" d="M43 4.500C26 5 14 15 13.500 33 28 33.500 41 24 43 4.500z"/><path d="M6 43 31 16M6 43h17"/>',
    "letter": '<rect x="5" y="10" width="38" height="28" rx="3"/><path class="w" d="M6 11.500h36L24 26z"/>',
    "versions": '<rect class="w" x="4" y="9" width="25" height="30" rx="3"/><path d="M11 18h11M11 25h7M35 12v24M41 16v16"/>',
    "trace": '<circle class="w" cx="9" cy="10" r="5"/><path d="M14 10h15a7 7 0 0 1 0 14H19a7 7 0 0 0 0 14h15"/><circle cx="39" cy="38" r="5"/>',
    "history": '<circle class="w" cx="24" cy="24" r="18"/><path d="M24 13v11l7 5"/>',
    "agreement": '<path class="w" d="M24 13a13 13 0 0 1 0 22 13 13 0 0 1 0-22z"/><circle cx="17" cy="24" r="13"/><circle cx="31" cy="24" r="13"/>',
    "caution": '<path class="w" d="M24 5 44 40H4z"/><path d="M24 18v10M24 33.500h.01"/>',
    "note": '<circle class="w" cx="24" cy="24" r="18"/><path d="M24 22v11M24 15h.01"/>',
    "provider": '<path d="M8 43V17a3 3 0 0 1 3-3h26a3 3 0 0 1 3 3v26M4 43h40M14 14V8a3 3 0 0 1 3-3h14a3 3 0 0 1 3 3v6M24 20v10M19 25h10"/><path class="w" d="M19 43v-7h10v7z"/>',
    # The fictional services
    "service_imaging": '<rect x="5" y="6" width="38" height="36" rx="4"/><circle class="w" cx="24" cy="24" r="10"/><path d="M24 11v6M24 31v6M11 24h6M31 24h6"/>',
    "service_therapy": '<rect class="w" x="9" y="13" width="8" height="22" rx="2"/><rect x="31" y="13" width="8" height="22" rx="2"/><path d="M17 24h14M4 20v8M44 20v8"/>',
    "service_joint": '<circle class="w" cx="24" cy="24" r="7"/><path d="M17 4v9c0 3-3 5-3 9M31 4v9c0 3 3 5 3 9M17 44v-9c0-3-3-4-3-7M31 44v-9c0-3 3-4 3-7"/>',
    "service_spine": '<rect x="16" y="4" width="16" height="9" rx="3"/><rect class="w" x="16" y="19.500" width="16" height="9" rx="3"/><rect x="16" y="35" width="16" height="9" rx="3"/><path d="M24 13v6.500M24 28.500V35M16 8.500H9M32 8.500h7M16 24H9M32 24h7M16 39.500H9M32 39.500h7"/>',
    "service_mobility": '<circle class="w" cx="19" cy="32" r="11"/><path d="M19 7h.01M19 14v18h13l6 10h5M19 21h10"/>',
    "service_program": '<path class="w" d="M14 4h20a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4h-7l-3 4-3-4h-7a4 4 0 0 1-4-4V8a4 4 0 0 1 4-4z"/><path d="M17 13h14"/><circle cx="10" cy="33" r="3.500"/><circle cx="24" cy="33" r="3.500"/><circle cx="38" cy="33" r="3.500"/><path d="M4.500 43a5.500 5.500 0 0 1 11 0M18.500 43a5.500 5.500 0 0 1 11 0M32.500 43a5.500 5.500 0 0 1 11 0"/>',
    # Controls
    "find": '<circle class="w" cx="21" cy="21" r="14"/><path d="m31.500 31.500 11 11"/>',
    "run": '<path class="w" d="M13 6.500v35L41 24z"/>',
    "fault": '<path class="w" d="M27 4 10 27h12l-3 17 19-25H25z"/>',
    "close": '<path d="m13 13 22 22M35 13 13 35"/>',
    "back": '<path d="M42 24H7M20 11 7 24l13 13"/>',
    "up": '<path d="M24 41V8M11 21 24 8l13 13"/>',
    "down": '<path d="M24 7v33M11 27l13 13 13-13"/>',
    "expand": '<path d="M6 17V6h11M31 6h11v11M42 31v11H31M17 42H6V31"/><rect class="w" x="16" y="16" width="16" height="16" rx="2"/>',
    "download": '<path d="M24 5v23M14 19l10 10 10-10"/><path class="w" d="M6 32h8l3 5h14l3-5h8v8a3 3 0 0 1-3 3H9a3 3 0 0 1-3-3z"/>',
    "rollback": '<path d="M10 21a15 15 0 1 1-.500 8M9 9v12h12"/><circle class="w" cx="25" cy="25" r="5"/>',
    "persona": '<circle class="w" cx="24" cy="16" r="9"/><path d="M7 43v-2a17 17 0 0 1 34 0v2"/>',
    "sun": '<circle class="w" cx="24" cy="24" r="9"/><path d="M24 4v5M24 39v5M4 24h5M39 24h5M10 10l3.500 3.500M34.500 34.500 38 38M38 10l-3.500 3.500M13.500 34.500 10 38"/>',
    "moon": '<path class="w" d="M40 29A18 18 0 0 1 19 8a17 17 0 1 0 21 21z"/>',
}  # fmt: skip

#: Which drawing goes with each code. A test keeps this complete.
ICON_FOR: dict[str, str] = {
    "READY_FOR_REVIEW_APPROVE": "ready", "PEND_MISSING_EVIDENCE": "missing",
    "ESCALATE_CLINICAL_REVIEW": "clinician", "ESCALATE_POLICY_CONFLICT": "conflict",
    "ABSTAIN_INSUFFICIENT_CONTEXT": "abstain",
    "MET": "met", "NOT_MET": "not_met", "MISSING": "gap", "QUOTE_NOT_FOUND": "unverified", "CONTRADICTED": "disagree",
    "NOT_APPLICABLE": "exempt",
    "RECEIVED": "queue", "HUMAN_REVIEW": "person", "ESCALATED": "escalated",
    "ABSTAINED": "unassisted", "PENDED": "waiting", "DECIDED": "decided",
    "APPEAL_PACKET_READY": "packet", "EXPEDITED": "expedited", "STANDARD": "calendar",
    "PROMOTE": "gate_open", "DO_NOT_PROMOTE": "gate_closed",
    "APPROVED": "seal", "DRAFT": "draft", "LETTER_DRAFT": "draft", "SENT_SIMULATED": "letter",
    # Why a case took its route. More specific than the recommendation.
    "EMERGENCY_STOP": "halted", "INJECTION_FLAGGED": "planted", "NO_GOVERNING_POLICY": "policy",
    "POLICY_VERSION_CONFLICT": "stale", "TOOL_FAILURE": "offline",
    "CITATION_INVALID": "unverified", "EVIDENCE_CONTRADICTED": "disagree",
    "CRITERION_NOT_MET": "not_met", "NO_EVIDENCE_FOUND": "abstain",
    "EXPEDITED_WITH_GAP": "expedited", "EVIDENCE_MISSING": "missing",
    "ALL_CRITERIA_SATISFIED": "ready",
    # Decisions a person can make
    "APPROVE": "met", "PEND": "missing", "ESCALATE": "escalated", "DENY": "not_met",
    # Policies
    "fictional-imaging": "service_imaging", "fictional-therapy-visits": "service_therapy",
    "fictional-joint-imaging": "service_joint", "fictional-spine-procedure": "service_spine",
    "fictional-mobility-equipment": "service_mobility",
    "fictional-intensive-outpatient": "service_program",
}  # fmt: skip


def icon(name: str, size: str = "") -> Markup:
    """Return one drawing by icon name or by code. ``size`` is a CSS modifier."""
    paths = ICONS[ICON_FOR.get(name, name)]
    extra = f" pic-{size}" if size else ""
    return Markup(  # noqa: S704 - both parts come from the constants above
        f'<svg class="pic{extra}" viewBox="0 0 48 48" aria-hidden="true" focusable="false">'
        f"{paths}</svg>"
    )
