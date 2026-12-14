<div class="cover">
<div class="cover-kicker">Document I</div>
<div class="cover-title">Team Organization</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Project</strong>: RxOnHand: An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System</p>
<p><strong>Team</strong>: RxOnHand</p>
<p><strong>Course</strong>: CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong>: Dr. H. A. Johnson</p>
<p><strong>Institution</strong>: Montclair State University</p>
<p><strong>Milestone</strong>: Week 1, due 2 September 2026</p>
<p><strong>Contributors to this document</strong>: Darryl Carpenter (author and editor)</p>
</div>
</div>

# 1 · Team

**Team name:** RxOnHand

**Members:**

| Name | Role |
| --------------- | --------------------------------------------------------- |
| Darryl Carpenter | Every role, requirements, design, implementation, testing, documentation, demonstration |

This is a one-person team. That was not the plan at the start of the semester, and
because the course's process requirements are built around a group, it is worth
stating plainly here rather than leaving it to be inferred from the author line on
every subsequent document.

Several things collided: unreliable transport to campus, a heavy paper-submission
load across concurrent research projects, and an application of my own going live on
the App Store. Finding meeting times that worked proved impossible, and rather than
be the member who was never available, I built the project alone.

# 2 · Division of responsibility

With one member, the division is not between people but between activities, and the
discipline has to come from somewhere other than a second person. Responsibilities
as actually carried:

| Activity | Approach taken |
| ------------------------ | ------------------------------------------------ |
| Requirements and specification | Written as prose invariants before implementation, so the rules could be argued against later |
| Overall and detailed design | Data model and state machines designed on paper; interface layout designed in the browser |
| Implementation | One commit per change, message stating the problem rather than the edit |
| Review | No second reader was available. The test suite and the written invariants substituted, see §4 |
| Testing | Written alongside each module, bottom-up by dependency tier |
| Documentation | Markdown in the repository, versioned with the code it describes |

# 3 · Working schedule

No team meetings were possible, so the schedule is a working schedule rather than a
meeting schedule.

| | |
| ------------------- | ----------------------------------------------------- |
| Primary working blocks | Weekday evenings and weekends |
| Version control | GitHub, `daintegriit/RxOnHand`, public |
| Document location | `docs/` in the repository, alongside the code |
| Build verification | `make test` before every commit; no commit against a failing suite |

# 4 · What replaced the review step

The brief requires that each section be reviewed by someone other than its author,
and that each member review at least one other member's module. A one-person team
cannot satisfy either. Three things were put in their place, and I record them here
because the substitution is a real design decision with real consequences.

**The test suite as a second opinion.** 216 test functions producing 262 cases, run
before every commit. Not a colleague, but an opinion that never tires and never
assumes it already knows the answer.

**The commit log as a defect register.** One change per commit, with a message
stating in English what was wrong rather than which lines moved. Writing those
messages forced the cause to be articulated, on several occasions a defect was
properly understood only while its commit message was being written.

**Written invariants as the standing argument.** With nobody to argue with, the
written rules did that job. *A check that could not be performed is never reported as
a check that passed* is the one that was argued against most often, and it won every
time.

**What this did not replace.** The review step exists to catch errors at the seams
between one person's work and another's. It was not replaced, and the project's
defect record shows exactly where that told: of the seven defects worth recording,
**four sat at module boundaries**, precisely the class a second reader catches in
seconds. That analysis is in Document VII, the Final Project Evaluation.

# 5 · Deliverables and milestones

| Week | Due | Deliverable | Binder document |
| ----- | ------- | ----------------------------------------- | ------------------ |
| 1 | 2 Sep | Team organization | I |
| 3 | 9 Sep | Requirements/specification draft | II |
| 5 | 1 Oct | Enhanced specification | II |
| 6 | 8 Oct | Realization and activity diagrams | III |
| 8 | 29 Oct | Detailed design specification | IV |
| 10 | 12 Nov | Test plan, initial draft | V |
| 11 | 19 Nov | Top-level code and final test plan | V and IX |
| 13 | 3 Dec | User manual draft | VI |
| 14 | 10 Dec | Demonstration and final submission | VII, VIII |

---

**Author and sole contributor:** Darryl Carpenter. No outside consultants.
**Source:** https://github.com/daintegriit/RxOnHand
