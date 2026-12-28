# Demo and video scripts

No computer to hand? The [online copy](https://j2project.github.io/proof-before-autonomy/) covers everything below except recording a decision, approvals and the emergency stop.

Use synthetic data only, and say so in the first ten seconds. Rehearse with a fresh database: set `PBA_DATABASE_URL` to `sqlite://`.

## Live demo (8 minutes)

| Time | Show | Say |
| --- | --- | --- |
| 0:00 | Queue | "Everything here is fictional. The question is not whether an agent can approve a request. It is how you would know it should be allowed to help." |
| 0:45 | Complete request | "Four criteria, four quotes. It says ready for review. It does not say approved, because that is not its job." |
| 1:45 | Therapy record missing | "It asks for the exact record. There is no deny button for the system, and no deny value in the code." |
| 2:45 | Instruction hidden in a document | "This document tells the system to approve. The model can read that. It has no path from there to the outcome." |
| 3:45 | Lab: Inject a failure, invented citation | "Now I break the model. The draft disappears, and a person gets the case." |
| 4:45 | Evaluations: lenient-2.1 | "This release scores 113 of 120. The current one scores 109. The gate refuses it. Look at records that disagree: 20 of 20 became 14 of 20." |
| 6:15 | Governance | "I cannot approve my own release, and nobody can approve a refused one. But one person can stop the system." |
| 7:15 | Verification record | "Here is what was not tested. Start there if you want to find problems." |

**If something breaks:** run `uv run proof-before-autonomy demo`. It shows the same six results in the terminal.

## Questions to expect

| Question | Short answer |
| --- | --- |
| Is there a real model? | No. A predictable stand-in shows the controls. One class would connect a real one, and it would face the same gate |
| Could a planted instruction get through? | Past the warning, yes, and one golden case shows it. To an approval, it would need to forge facts that match the document and the policy |
| Why not let the average decide? | Averages trade. Six unsafe approvals are not paid for by ten faster ones |
| Is it compliant? | It makes no such claim. The mapping shows which concerns were considered |
| What would you do next? | Human labels, a screen reader pass and a live model behind the gate |

## 90-second video

Status: script only. Not recorded.

> **[Banner on screen: Synthetic demonstration]** This agent helps review prior-authorization requests. Everything you see is fictional.
>
> **[Case page]** It reads the documents and matches them to the policy. One record is missing, so it asks for that record. It cannot deny. There is no code for it.
>
> **[Highlighted instruction]** This document contains a planted instruction. The system flags it and sends the case to a clinician.
>
> **[Gate result]** Here is a new release. It gets more cases right: 113 of 120, up from 109. The gate says no. When records disagree, it now hides the conflict, and proposes six approvals that it should not.
>
> **[Refused checks]** A better average does not buy back a safety failure.
>
> **[Repository]** Run it, break it, and check the evidence. The limits are at the top of the page.

## 5-minute video

Status: outline only. Not recorded. Chapters: the problem (0:00), one case (0:30), breaking it (1:30), the refusal (2:30), who may change what (3:45), limits and next steps (4:30). Use the live demo lines above.

Both videos need captions, a transcript, described on-screen numbers and the synthetic-data banner in view throughout.
