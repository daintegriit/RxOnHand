<div class="cover">
<div class="cover-kicker">Document VII</div>
<div class="cover-title">Final Project Evaluation</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Project</strong>: RxOnHand: An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System</p>
<p><strong>Team</strong>: RxOnHand</p>
<p><strong>Course</strong>: CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong>: Dr. H. A. Johnson</p>
<p><strong>Institution</strong>: Montclair State University</p>
<p><strong>Milestone</strong>: Week 14, due 10 December 2026</p>
<p><strong>Contributors to this document</strong>: Darryl Carpenter (author and editor)</p>
</div>
</div>

## Contents

- 1. Assessment: "functional" performance
- 2. The design process
- 3. Testing
- 4. Management
- 5. The real world
- 6. Closing

---

## 1. Assessment: "functional" performance

### How well the system satisfies the original specification

The project description asked for a system that would:

> allow a pharmacist to keep track of the store's inventory – supply on hand,
> identify expired/soon-to-be expired products, re order items, allow customers to
> check availability and price of an item such as prescribed medication, check the
> distance of the nearest pharmacy at which an item is available, etc.

Taking those clauses one at a time:

| Required | Delivered | Where |
| ------------------- | --------------------------- | --------------------------- |
| Supply on hand | Lot-level inventory with an append-only transaction ledger; the on-hand figure is a cached projection of that ledger, not an independently edited number | `services/inventory.py`, Inventory screen |
| Identify expired / soon-to-expire | Expiry projection per lot, ranked by value at risk, plus a nightly job that raises expiry alerts | `ai/risk.py`, Alerts screen |
| Reorder items | Demand forecast → reorder point → suggestion → draft order → submitted → received, with lot and expiry captured at receipt | `ai/forecasting.py`, `services/purchasing.py`, Ordering screen |
| Customer checks availability | Public, unauthenticated lookup returning availability bands | `api/routes/public.py`, `/` |
| Customer checks price | Real acquisition costs from the CMS NADAC weekly file | `import_nadac.py` |
| Distance to nearest pharmacy with the item | Haversine distance from the browser's location, 50-mile default radius widening to 200 on request | `services/geo.py`, Customer lookup |

Every clause is implemented and demonstrable. The "etc." is where the project
actually went.

### What was added, and why

Five things were built that the description did not ask for. Each was added because
building the required feature honestly forced it.

**A fill workflow state machine.** The description says "supply on hand", which
sounds like a number in a column. But a number in a column is wrong the moment you
ask *when* it changes. If stock decrements when a prescription is queued, the shelf
and the system disagree for every prescription that is never collected. So the fill
had to become a state machine, queued, in progress, awaiting verification, ready,
picked up, with hold and cancel paths, and stock had to commit at the moment it is
physically pulled. The separation of duties (whoever pulled it cannot verify it)
came from the same place: once there is a verification step, who performs it is a
real question.

**An append-only ledger.** Cancelling a fill has to return units to the lot they came
from, carrying the expiry date back with them, and it has to exclude the cancelled
quantity from demand history without erasing the record. That is not something a
mutable quantity column can do. The ledger was the only honest representation.

**Clinical checks.** Once the system knows which drug is going to which customer, it
is in a position to notice an allergy conflict, a duplicate therapy, or an early
refill, and declining to look, when the data is right there, is a decision rather
than a neutrality.

**Grounding in public federal data.** The description does not require real data.
But a price is a claim about the world, and an invented price looks exactly like a
real one on screen. Pulling pharmacies from NPPES, drug products from the openFDA
NDC directory and acquisition costs from CMS NADAC made the claims checkable.

**A natural-language assistant over a fixed query whitelist.** The course title puts
"AI-driven" in the project name, and the obvious reading, let a model query the
database, is the wrong one. The assistant chooses from eight pre-written,
parameter-validated read-only queries. It cannot compose SQL, and the two queries
that touch patient data never return their rows to the model.

### What was deliberately left out, and why

**Drug-drug interaction checking.** This is the largest omission and it is
intentional. Interaction severity requires a licensed clinical database. An
approximation would be right most of the time, which is worse than absent, because
it would teach a pharmacist to stop looking. The verification screen states in plain
text that interactions are not checked and must be verified separately. That line
stays until it is untrue.

**Auto-ordering.** The forecaster proposes; a person commits. The model has not been
watched across a season, and its backtest confidence is surfaced on every suggestion
precisely so that a weak recommendation is visibly weak at the moment money is spent.

**Exact public stock counts and controlled-substance locations.** The public API
reports availability in bands and declines on controlled substances entirely. A
precise public count tells a thief whether a trip is worthwhile.

**Real patient data.** The system has not been through HIPAA compliance work. Every
record in it is synthetic, and a banner on every staff screen says so.

### Predicted versus actual performance

Here I have to be straight about a methodological failure: **I never wrote down
numeric predictions, so there is nothing rigorous to compare against.** I held
expectations, but expectations I did not record are not predictions; they are
memories, and memories adjust themselves to whatever happened. That is itself the
most useful finding in this section.

What I can report is the actual shape of the system:

| Measure | Actual |
| ------------------------ | ------------------------------------------------ |
| Backend application code | 7,962 lines of Python |
| Test code | 3,391 lines across 17 files |
| Frontend | 3,085 lines of TypeScript/TSX, 1,538 lines of CSS |
| Total | ≈ 16,000 lines |
| HTTP endpoints | 50 |
| Database tables | 16 |
| Schema migrations | 5 |
| Test functions / cases | 216 functions, 262 cases, all passing |
| Commits | 42 |

Against my unrecorded expectations, two things were badly off. I expected the
**frontend to be the small part**; it is nearly 4,600 lines with CSS, almost 30% of
the system, and the last day of work was almost entirely visual. And I expected
**testing to be perhaps a quarter of the code**; it is 30% of the backend by volume,
and that ratio bought back more time than it cost, for reasons in section 3.

Response time was never measured under load. The system is responsive in local use
and the forecasting path is the only computation heavy enough to be worth measuring,
but I have no numbers, and I am not going to invent them for a document whose whole
purpose is honest assessment.

### Advice to the next group

**Write the invariant before the feature.** Nearly every good decision in this
project came from writing down a rule the system must never violate, then letting
the implementation fall out of it. "Stock commits when it is physically pulled" is
one sentence, and it determined the entire fill workflow. Features argued from
screens produce screens; features argued from invariants produce systems.

**Decide early what you will refuse to do.** My single most useful artifact is the
list of things this system will not do. It made several design questions trivial
that would otherwise have been long arguments.

**Look at the running screen.** Every visual fault I shipped and later fixed, text
the same colour as its background, a label clipped by an overflow rule, a badge
stretched across a card, an element positioned off-screen on wide displays, passed
the build and passed the tests. None of them were findable except by loading the
page and looking at it. Compilation is not observation.

**Start the documents in week three and keep them in the repository.** See section 4.

### Suggested improvements to the project description

**Say whether data may be invented.** The description does not address it, and the
answer changes the project substantially. I ended up building both, a demonstration
chain and a real-data mode, and the switch between them turned out to be one of the
more interesting things in the system, because the difference between the two
*is* the answer to "what does public data actually publish?" But I got there by
accident. Naming the question would help.

**Say what "AI-driven" is meant to mean.** It can mean statistical forecasting, or a
language-model interface, or both. I built both. A sentence of guidance would stop a
team from assuming the wrong one and discovering in week eleven that they built a
chatbot where a forecaster was wanted.

**Mention the regulatory shadow.** A pharmacy system touches PHI, controlled
substances and clinical decision support. Students will not think about any of it
unless prompted, and a sentence in the description, *consider what your system
should refuse to tell the public*, would produce much better projects.

---

## 2. The design process

### Was the process satisfying?

Mostly, and in a specific way: the parts of the design I wrote out in prose before
building came out right, and the parts I designed at the keyboard came out wrong and
had to be rebuilt.

The fill state machine was designed in prose first, the states, the transitions,
and the three rules the machine exists to enforce. It has not needed structural
change since. The forecasting pipeline was designed at the keyboard, and I am still
not happy with it: the damping parameter is too aggressive, so a single zero-demand
day drops a four-day projection from 40 units to 25 (section 3 explains how I found
this), and nothing gates a suggestion on its own backtest confidence even though the
confidence is computed and displayed. Both are known, documented, and unfixed. The
difference between those two modules is the difference between designing and typing.

### How helpful was writing out the specification?

Writing the invariants was enormously helpful. Writing prose *about screens* was
not, that work was discarded as soon as real data was in front of me.

The useful unit was not "the inventory module shall display current stock levels."
It was "a check that could not be performed must never be reported as a check that
passed." The first is a restatement of the obvious. The second is a constraint that
reaches into six different modules and settles arguments in all of them: the recall
feed reports *not checked* rather than *zero recalls*; the allergy checker returns
*unknown* rather than *clear* when it meets a term it cannot interpret; adherence
returns no value rather than 0.0 when days-supply data is missing; an unreadable lot
code goes to a pharmacist rather than being quarantined on a guess.

I would write far more of the first kind of sentence and almost none of the second
next time.

### Use cases and activity diagrams

Honestly: the activity diagram for the fill workflow was useful, and the rest were
not.

The fill workflow has genuine branching with real consequences, partial fills,
holds for two different reasons that must not be treated alike, a cancel path that
reverses inventory without deleting history. Drawing it caught the mistake that
receiving a shipment should release fills held *for stock reasons only*, which I
would otherwise have implemented as "release all held fills" and would not have
noticed was wrong until a clinical hold came back to the bench by itself.

The other diagrams described flows with no branching, search, display, select, and
restating a straight line as a diagram adds nothing. I would draw diagrams only
where there is a decision to get wrong.

### How I would run the design process next time

**Design the data model and the state machines on paper; design the screens in the
browser.** The first kind of design is expensive to change and benefits enormously
from being argued in prose. The second kind is cheap to change and benefits from
being looked at.

**Write the "will not do" list in week three**, as a formal part of the
specification rather than as a discovery.

### Proposed differences to the overall and detailed design assignments

The brief asks for an overall design document of 30–50 pages and a detailed design
document of up to 70–100. I want to raise an honest objection rather than pretend
otherwise.

For a system of this size, a 100-page detailed design document would contain more
words than the system contains code, and far more than the 7,962 lines of backend
Python it would describe. Much of it would be pseudo-code that the real code
supersedes the day it is written, and the two would drift apart immediately.

What I would propose instead: **a shorter design document with a stated contract for
staying true.** Interfaces, invariants, state machines and error handling in prose,
the things that are expensive to change and must be agreed before coding. Then the
module-level detail generated from, or checked against, the code itself. The present
assignment optimises for a document that is complete on the day it is submitted; I
would optimise for one that is still correct in week fourteen.

---

## 3. Testing

### Integration order

I integrated **bottom-up**, and it was the right choice for this system.

The dependency structure is a stack. Models and the inventory ledger sit at the
bottom; the fill workflow, purchasing and the forecaster sit on top of them; the API
routes sit on those; the frontend sits on the API; the assistant sits across several
of them. Each layer is meaningless without the one below; there is no useful test
of "reorder a drug" that does not involve real stock movements, so testing upward
in dependency order meant that every failure at a given layer was a failure *in that
layer*, because everything underneath already had tests.

The one place this cost me was the frontend, which sits at the top and therefore got
integrated last, on the final day. Several faults that had existed for a while
surfaced all at once. A top-down skeleton with stubbed data would have surfaced them
earlier, and that is the one change I would make.

### Did I stick to the schedule?

No, and the honest version is in section 4. The test suite grew alongside the code
rather than following a dated schedule, and almost all of it was written in the same
sitting as the feature it covers.

### How test results were recorded

`make test`, in the terminal, with the suite expected to be green before every
commit. 262 cases, all passing, at submission.

This is weaker than it should be: there is no stored history of runs, no CI, and no
coverage measurement. I know the suite is green now; I cannot show you a record of
when any given test first passed or whether it ever flaked. Adding GitHub Actions
would have cost twenty minutes and would have produced that record automatically.
Not doing it is a straightforward omission, not a judgment call.

### Was debugging easier or harder than expected?

Easier than I expected, and the reason is specific: **the tests did not mostly catch
bugs, they localised them.** When something broke, the failing test named the layer,
and because of the bottom-up order everything below that layer was already covered.
Most debugging sessions were minutes, not hours.

The exceptions were the bugs the tests could not see at all, and those were by far
the most expensive.

### Types of bugs encountered

Five categories, and they were not evenly distributed:

**1. Bugs the tests caught immediately.** The ordinary kind. Cheap.

**2. Bugs that hid inside a passing test.** The worst category, and the most
instructive. Two purchasing tests failed one evening with zero suggestions returned.
The reorder point was 6.4 against a mean daily demand of 9.78, which made no sense
until I looked at the demand series and found it ending `[10, 10, 10, 0, 0]`.

The trailing zeros were the current day, which was incomplete, and the day before it,
dragged in by a timezone error (see category 3). Holt's method reads a trailing run
of zeros as a downward trend and projects it forward. I measured it: with no trailing
zeros a four-day projection is 40.0 units; with one, 25.3; with two, 14.4; with
three, 6.5.

The test had been passing on 25.3 against a threshold of 20. It had *always* been one
quiet day away from failing, and it had never once told me so. I fixed the window and
filed the sensitivity itself as a known weakness, because 40 → 25.3 from a single
genuine zero-demand day is too much movement regardless of what caused it.

**3. Bugs in assumptions, not in code.** `date.today()` returns the machine's local
date; every timestamp in this system is UTC. West of UTC, for the evening hours, the
local day is already yesterday, so any query bounded by "the end of today" silently
dropped rows. Nothing was syntactically wrong. The regression test for it forces
timezones with `TZ` and `tzset()` rather than waiting for the evening to come round
again.

**4. Bugs that no test could ever have caught.** The visual layer, entirely. Dark
text on a dark rail. A lead-time marker whose label was clipped by an `overflow:
hidden` on its container, leaving a line with no number. A gradient positioned off
the edge of wide displays. A badge stretched across a card by a flex rule. The fill
queue shipping with no CSS at all for several of its classes. And, memorably: the
project rename, done with a careful search-and-replace, missed the wordmark in the
page header, because it is split across two HTML elements as `Rx<span>OnHand</span>`
and "RxPulse" was therefore never a contiguous string in the file. My verification
grep searched for the same absent string and came back clean. I found it by loading
the page.

**5. Bugs I introduced by fabrication.** One, and I am recording it because it is the
most important thing I learned about working with AI assistance. The NADAC importer
was written against a URL for an undated "latest" file that does not exist, a
plausible-looking address constructed by pattern rather than looked up. It 404'd on
first run. The fix was to query the CMS metastore catalogue and discover the current
file's real URL. The lesson generalises: **a URL you constructed is a hypothesis, not
an address**, and the same is true of an API signature, a field name, or a CSV column
header.

### Specification-to-code divergence

A fifth category appeared only at the end, during a final review of the binder
against the running system, and it is the one I would watch for earliest next
time. Twice, a document described behaviour the code did not have. Neither was a
coding defect. Both were places where the specification was written first,
the implementation then made a deliberate and better choice, and the document
was never brought back into line.

| Where | The document said | The code does |
| --------------------------- | ------------------------------------- | ----------------------------------- |
| Receiving against an order | Over-receiving accepted, overage recorded | Refused, naming the quantity still outstanding |
| Lookup with location denied | Availability returned, distance marked unavailable | States that location is off and returns no branch list |

In both cases the code is right and the document was wrong, which is the
comfortable direction for this kind of divergence but not a reason to dismiss it.
A reader trusting the specification would have described the system incorrectly,
and in the first case would have assumed a safeguard existed that did not.

What makes this category different from the other four is that no test could have
caught it. The test suite checks that the code does what the code intends;
`test_over_receiving_is_refused` passes precisely because refusal is the
implemented behaviour. Nothing in the suite compares the prose against the
program. The divergence was found by reading one and then operating the other,
which is slow and depends on someone bothering to do it.

Next time I would re-read the affected section of the specification whenever a
deliberate behavioural decision is made during implementation, and amend it in the
same commit as the code. That is cheap at the moment of the decision and expensive
four weeks later, when finding it at all depends on a line-by-line review.

### Were the bugs limited to one component? Were they interface errors?

Not limited to one component, and the pattern is worth naming: **the expensive bugs
were all at boundaries, and none of them were caught by the type system.**

The timezone bug sat at the boundary between Python's `date` and the database's
timestamps. The trailing-zero bug sat between the demand query and the forecaster,
both correct in isolation, the handoff wrong. The NPI lookup bug (`for (npi,) in ...`
unpacking a string) sat between SQLModel's return shape and my expectation of it, and
survived only because it had never run against a table with data in it. The business
name in the street address sat between NPPES's address format and mine.

Every one of these is an interface specification error in the classic sense. Both
sides were individually defensible; the contract between them was never written down.
This is the strongest argument I can make for the design assignment's emphasis on
interface definitions, but it argues for interface *contracts*, not for pseudo-code.

### How bugs were fixed

One commit per fix, with a message that states what was wrong rather than what was
changed, and a test whenever the bug was in a layer tests can reach. The commit log
is readable as a defect record for that reason: *Stop a local named today from
shadowing the function*, *Fix the NPI lookup that only worked on an empty table*,
*Stop the demand series at the last complete day*.

---

## 4. Management

### Structure

**I worked alone.** That was not the plan at the start of the semester, and I want to
be straightforward about both the reason and the cost rather than presenting it as a
preference.

Several things collided this semester: car trouble that made getting to campus
unreliable, a heavy paper-submission load across concurrent research projects, and
an application of my own going live on the App Store. Coordinating meeting times
with a team under those constraints proved impossible, and rather than be the member
who was never available, I built the project myself.

### What being solo cost

**No code review.** Every bug in section 3 reached the repository because one person
wrote it and the same person checked it. A second reader catches the NPI unpacking
error in thirty seconds.

**No second author on interface specifications.** The design assignment's requirement
that *each person review at least one other person's section* exists precisely to
catch the boundary errors that dominated my defect list. A solo project cannot
perform that step, and my bug distribution shows the hole exactly where the process
predicts it.

**Documentation last, and compressed.** This is the real cost. The implementation
outran the documents, and the documents were produced at the end rather than along
the way. I am not going to dress that up: a system this size deserved its
specification written in week five and amended as it changed, and producing them
afterward means they describe the system rather than having shaped it.

### What substituted for a team

Three things, and they worked better than I expected:

**The test suite as the reviewer.** 262 cases is not a colleague, but it is a second
opinion that never gets tired, and it is why the bottom-up integration held.

**Commit discipline as the record.** One change per commit, with a message stating
the problem in English. The log is the project's history and the defect record at
once, and writing those messages forced me to articulate what had actually been wrong,
several times I understood a bug properly only while writing its commit message.

**Invariants as the standing argument.** With no one to argue with, the written rules
did that job. "A check that could not be performed is never reported as passed" was
the thing I argued against when I wanted to take a shortcut, and it won every time.

### Time spent versus predicted

I made no formal predictions, for the same reason I made no numeric performance
predictions: a failure of process, not of estimation. What I can report is the
distribution, which surprised me:

| Activity | Share of effort |
| ---------------------------------------- | -------------------------------- |
| Design and implementation of backend logic | ≈ 45% |
| Testing (writing tests, not debugging) | ≈ 20% |
| Frontend and visual design | ≈ 20% |
| Debugging | ≈ 10% |
| Documentation | ≈ 5%, almost all of it at the end |

Two surprises. **Debugging was a much smaller share than I expected**, I had
budgeted for it to dominate, and it did not, which I attribute directly to the test
investment above it in the table. And **the visual layer took five times the
documentation**, the last working day was almost entirely design, which I had
mentally filed as a finishing touch.

### Suggestions to future students

**Do not go solo if you can avoid it.** I managed it, but the process requirements in
this course are built around review, and a solo project cannot satisfy them properly.
What I lost was not labour; it was the second pair of eyes.

**If you do end up solo, make the tests your reviewer and the commit log your
record.** Both scale down to one person; meetings do not.

**Write the documents in the repository, in Markdown, alongside the code.** Mine
live in `docs/` and are versioned with the system they describe. A specification in a
word processor on one person's laptop is already drifting.

**Build the ugly version early and look at it.** Everything I learned about this
project's interface, I learned by loading a page, and all of it could have been
learned two weeks sooner.

---

## 5. The real world

### What I would do differently inside a development organisation

**Code review on every change, without exception.** My entire category-3 and
category-5 defect list dies at review. This is the single largest difference and it
is not close.

**Continuous integration from the first commit.** The absence of CI is the clearest
process gap in the project. Twenty minutes of setup, and I would have a run history
instead of a claim.

**A staging environment with real traffic shape.** Every performance characteristic I
have is from local use with seeded data. I do not know how the forecaster behaves
across a thousand drugs and twelve branches at once because I have never run it that
way.

**A clinical reviewer.** The decision to omit interaction checking is, I believe,
correct, but I made it alone, and in an organisation shipping a pharmacy system, a
pharmacist signs off on that, not a developer. The same applies to the allergy
matching logic, which currently matches against pharmacologic class and would benefit
from someone who dispenses for a living telling me where that breaks.

**Written interface contracts between modules, owned by named people.** My boundary
defects say this plainly.

### How much additional work to reach the specified level

I would estimate **three to five months of one full-time engineer** to take this from
a demonstrable system to one a pharmacy could actually run on. The work divides into
four blocks:

**Compliance and security, 6 to 8 weeks.** HIPAA technical safeguards, encryption at
rest, a complete audit trail with retention policy, access reviews, penetration
testing. The audit logging exists in skeleton; the policy framework around it does
not.

**Clinical integration, 4 to 6 weeks.** A licensed interaction database, properly
licensed allergy and class mappings, and clinical review of every rule. This is
mostly procurement and integration rather than invention.

**Operational hardening, 4 weeks.** Backups and restore drills, monitoring and
alerting on the system itself rather than on the inventory, migration safety under
load, rate limiting tuned against real traffic, and CI.

**Integration with what pharmacies actually use, 6 to 8 weeks, and the most
uncertain estimate here.** Real pharmacies run dispensing systems, e-prescribing
networks, insurance adjudication and wholesaler ordering APIs. RxOnHand currently
assumes it is the only system in the building, which no real pharmacy system can
assume. I am least confident about this block because I have not seen the inside of
one of those integrations.

### What I would sell it for, and whether it is worth it

As it stands, a working system with synthetic data, no compliance work and no
integrations, **the honest answer is that it is not sellable.** Selling pharmacy
software that has not been through HIPAA review would be reckless regardless of what
anyone offered.

Completed to the level above, the realistic market is independent pharmacies and very
small chains, where the incumbents are expensive and largely built in the 1990s. A
defensible price would be in the region of **$250 to $600 per branch per month**,
putting a twelve-branch chain at roughly $40,000 to $85,000 a year.

Is it worth that? For this specific customer, I think yes, on a narrow and checkable
argument. The expiry module alone identified several hundred dollars of projected
waste across twelve synthetic branches in a single nightly run. Scale that to real
volume across a year and the waste avoided plausibly exceeds the licence cost on its
own, before counting the stockouts avoided by the forecaster, the transfers that
move stock between branches instead of ordering it, or the time the fill queue saves
at the counter.

The part I would not charge for is the part I am proudest of: the refusals. A system
that tells a pharmacist "the recall feed could not be read" instead of "0 recalls"
is worth more than one that does not, and there is no line item for that. It shows
up as the absence of a bad day.

---

## 6. Closing

The system does what the project description asked for, and the parts that go beyond
the description are there because implementing the required parts honestly made them
necessary. Supply on hand turned into a ledger because a mutable count cannot survive
a cancellation. A price turned into a federal data import because an invented price
looks exactly like a real one.

The software is stronger than the process that produced it. The implementation is
tested, the invariants are consistent across modules, and the system's refusals are
deliberate and documented. The process, solo, with documentation produced at the end
rather than along the way, and no review step at all, is the part I would change,
and the defect distribution in section 3 shows precisely where the absence of review
cost me.

If I had one page of this document to keep, it would be the list of things this
system will not do. Everything good in the project came from writing down a rule it
must never break and then refusing to break it.

---

**Author:** Darryl Carpenter. Sole developer; author and editor of every section of
this document and of the specification, design, test plan, user manual and
demonstration materials accompanying it. No outside consultants.

**Source code:** https://github.com/daintegriit/RxOnHand
