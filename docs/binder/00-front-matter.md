<div class="cover cover-main">
<div class="cover-kicker">Final Project Submission</div>
<div class="cover-title">RxOnHand</div>
<div class="cover-strap">An AI-Driven Pharmaceutical Real-Time<br>Inventory and Customer Information System</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Team</strong>: RxOnHand</p>
<p><strong>Course</strong>: CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong>: Dr. H. A. Johnson</p>
<p><strong>Institution</strong>: Montclair State University</p>
<p><strong>Team members contributing</strong>: Darryl Carpenter (sole member; author and editor of every document in this binder)</p>
<p><strong>Date</strong>: 14 December 2026</p>
<p><strong>Source</strong>: https://github.com/daintegriit/RxOnHand, tagged <code>csit515-final</code></p>
</div>
</div>

# Contents of this binder

Each document carries its own title cover page and may be read on its own. The
milestone column maps every document to the assignment it answers.

| | Document | Milestone | Due |
| ------ | ---------------------------------- | ------------------ | -------------- |
| **I** | Team Organization | Week 1 | 2 Sep 2026 |
| **II** | Requirements and Specification | Weeks 3 and 5 | 9 Sep, 1 Oct 2026 |
| **III** | Use Case Realization and Activity Diagrams | Week 6 | 8 Oct 2026 |
| **IV** | Design Specification | Week 8, *major grade* | 29 Oct 2026 |
| **V** | Test and Evaluation Plan | Weeks 10 and 11 | 12, 19 Nov 2026 |
| **VI** | User Manual | Week 13 | 3 Dec 2026 |
| **VII** | Final Project Evaluation | Week 14 | 10 Dec 2026 |
| **VIII** | Demonstration Material | Week 14 | 10 Dec 2026 |
| **IX** | Source Code Index and Loading Instructions | Weeks 11 and 14 | — |

Two milestones are answered by a single document each, because the later submission
was an enhancement of the earlier rather than a separate artifact: the Week 5
specification is the Week 3 draft improved, and the Week 11 test plan is the Week 10
draft finalised. Both documents are the final state.

# The system in one page

RxOnHand tracks pharmaceutical inventory across a small pharmacy chain and answers
questions about it, for the staff behind the counter, and for the person standing in
front of it.

**Two surfaces, two trust levels.** An authenticated staff console carries the fill
queue, stock at each branch, how long it lasts, what is about to expire and what to
reorder. A public, unauthenticated lookup lets anyone search a medication and learn
which nearby branch has it, what it costs and how far away it is.

**One rule appears in every module.** *A check that could not be performed is never
reported as a check that passed.* An unreachable recall feed reports that recalls
were not checked, not that there were none. An allergy term the system cannot
interpret reports *unknown*, not *clear*. Missing days-supply data produces no
adherence figure rather than a figure of zero.

**What is real and what is not.** Branch records come from the federal NPPES
registry, drug products from the openFDA National Drug Code directory, recall notices
from the openFDA enforcement feed, and acquisition costs from the CMS NADAC file. The
inventory and all patient records are synthetic, a banner on every staff screen says
so, and the system never displays an invented figure under a real business's name.
It has not undergone HIPAA compliance work and must not be loaded with real patient
records.

## At a glance

| | |
| --------------------------- | --------------------------------------------- |
| Backend application code | 7,962 lines of Python |
| Test code | 3,391 lines across 17 files |
| Frontend | 3,085 lines of TypeScript, 1,538 of CSS |
| Total source | 16,787 lines across 93 files |
| HTTP endpoints | 50 |
| Database tables | 16 |
| Schema migrations | 5 |
| Tests | 216 functions, **262 cases, all passing** |
| Commits | 43 |

## Accompanying flash drive

The drive carries the complete source, this binder, and instructions for loading and
running the system. Those instructions are also in Document IX §2 and in Document VI
§2.

---

**Author and sole contributor:** Darryl Carpenter. No outside consultants.
