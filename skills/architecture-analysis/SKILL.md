---
name: architecture-analysis
description: Use before drawing any architecture or system diagram, before writing an architecture reference, investigation, tutorial overview or design plan, and when asked how a system is structured, what its parts or boundaries are, or to analyze an architecture. Produces an architecture brief (the reader's questions, the parts, the boundaries by kind, the flows and what shapes the design) with every fact backed by a path::line or a source link, and a diagram plan that architecture-diagrams draws from.
argument-hint: [what to analyze: the whole repo, a package, a subsystem or a topic] [who will read the result]
---

# architecture-analysis

Work out what a reader must understand about a system before anything is drawn or written. The output is an **architecture brief**: facts about the system, each with evidence, sorted so that the few things that matter stand out, and a plan for the diagrams that will show them.

Diagrams that render but explain nothing almost always start from the file tree. This skill puts the thinking first: who is reading, what they need to know, which parts and boundaries answer that, and what can be left out. `architecture-diagrams` then draws from the brief, and `architecture-reference`, `create-investigation`, tutorials and plans use it for their prose.

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project and copy the brief template (section 0).
2. Name the reader and the 3 to 5 questions they bring (section 1).
3. Write one sentence on what the system is for, and draw its boundary (section 2).
4. Gather facts, each with a `path::line` or a source link (section 3).
5. Give every boundary one kind: code, run time, deployment or trust (section 4).
6. Find the quality drivers, decisions and key flows (section 5).
7. Rank what a reader must see and list what you leave out (section 6).
8. Write the diagram plan: one diagram per question (section 7).
9. Run the checks in section 9.

**Done when:** every element in the diagram plan has evidence in the brief, and every planned diagram answers one named question.

For one small diagram (a README's "How it works", one tutorial step), write only the short form in section 8.

## 0. Read the project first

- `CLAUDE.md`, `AGENTS.md`, the README and `pyproject.toml` (or the language's manifest): what the system is, its layout, its commands.
- `docs/`: an existing architecture reference, ADRs in `docs/decisions/`, a docs site. An existing reference is evidence; check it against the code, because it may be stale.
- The project's own rules win over this skill where they differ.

Copy `${CLAUDE_PLUGIN_ROOT}/skills/architecture-analysis/templates/architecture-brief.md` to a scratch file (`/tmp/architecture-brief-<system>.md`, or wherever the user keeps working notes). It has one section per step below and a filled example at the end. The brief is working material: commit it only when the user asks.

## 1. Name the reader and their questions

Everything after this step is chosen against these questions, so write them down before reading any code.

- **Who reads it:** a new contributor, a reviewer, a hiring manager, an on-call engineer, the user themselves, an agent about to change the code.
- **The 3 to 5 questions they bring**, in their words: "Where does an order go after the customer pays?", "What can talk to the database?", "What happens when the payment provider is down?".

If the user didn't say who the reader is, pick the likeliest from the request (an architecture reference: a new contributor; a README: a hiring manager first) and say which you picked.

## 2. Set the scope and the system boundary

- One sentence on what the system is for, in plain words.
- What is **inside**: the parts you own and will describe.
- What is **outside**: the people who use it and the external systems it calls or is called by, each with the protocol.

This sets the boundary every diagram depends on. If you can't say what is outside, you can't draw a context diagram.

## 3. Gather facts, with evidence

Every fact is one row in the brief with its evidence: a `path::line` for code, a link for an outside source. A fact with no evidence is marked "not confirmed". Never describe a part from its file name or signature alone.

**From code:**

1. **Entry points:** `[project.scripts]`, `__main__.py`, the app factory or `main()`, CLI commands, request handlers, scheduled jobs, hooks. Follow each one inward.
2. **Run-time units:** each process, job, function, database, cache and queue. Look in `compose.yaml`, Dockerfiles, deploy workflows, Procfiles, Kubernetes manifests and the settings class.
3. **Modules and what imports what:** packages, their responsibilities, and where the composition root is (where concrete adapters are wired to Protocols). `rg "^from |^import " src/` shows the import graph.
4. **Stores of record:** each database or file store, what it holds, and which part writes it.
5. **External calls:** every outbound HTTP, SQL, queue or SDK call, with its protocol and where the client is built.
6. **Async hops:** queues, background tasks, webhooks, schedules: anywhere a flow stops and resumes elsewhere.
7. **Tests that pin behaviour:** they are the best evidence for a claim about what the code does.
8. **Git hotspots:** `git log --format= --name-only | sort | uniq -c | sort -rn | head -20` lists the files that change most, which are the parts a reader is most likely to need. If the `code-health` plugin is installed, its hotspot tool does this better.
9. **Invisible rules:** things that must never happen (a layer that must not import another, a client that must be shared, a function that must stay pure). They show up as absences, so check each with a search and record the search as its evidence.

**From sources** (an investigation, or a system you can't read): the same list, each fact with a link to the official docs or the source it came from, and a note when the source is a vendor's own marketing.

For a large repository, read in parallel (one subagent per top-level part, each returning rows with evidence), then sort the rows yourself.

## 4. Sort boundaries by kind

A box drawn around things means something only if its kind is known. There are four kinds, and one boundary has exactly one:

| Kind | What it separates | Evidence | Diagram label |
|---|---|---|---|
| **Code** | Packages or layers, with the allowed import direction | Imports, import-linter or ruff rules, the composition root | `Layer:` |
| **Run time** | Processes and containers: things that start, stop and fail on their own | `compose.yaml`, Dockerfiles, `main()`, process managers | `Container:` (and `System:` for the whole system) |
| **Deployment** | Hosts, clusters, accounts, regions, managed services | Deploy workflows, infrastructure code, cloud settings | `Deployment:` |
| **Trust** | Where untrusted input enters, where secrets live, where auth is checked | Request handlers, auth middleware, secret loading, network rules | `Trust:` |

A package, a process and a network are different boxes. When two kinds share an edge (one container per package, say), record both and pick the one the reader's question is about.

## 5. Find what shapes the design

These are the salient features a reader must leave with; file names are not.

1. **Quality drivers and constraints:** latency, throughput, idempotency, cost, security, availability, regulations, mandated technology, team limits.
2. **Write each driver as a scenario:** source, stimulus, environment, artifact, response, response measure. "A customer (source) submits the same order twice (stimulus) during normal load (environment); the Orders API (artifact) stores one order (response), checked by the idempotency-key test (measure)."
3. **Rank them** and keep the top 3 to 5. The parts those scenarios touch get shown.
4. **Decisions and what was given up:** why it is this way, what was rejected, links to ADRs.
5. **Single points of failure and sharp edges.**
6. **The 2 to 4 flows that matter most:** the ones that answer a reader's question or carry a top scenario.

## 6. Choose what a reader must see

Rank every element from section 3 by whether a question from section 1 or a top scenario from section 5 needs it.

- An element earns a place on a diagram when it serves a reader's question, carries a top scenario, crosses a boundary, or holds state that matters.
- Merge the rest into named black boxes ("Admin tools", "Reporting jobs").
- **List what you left out and why** in the brief's "Left out on purpose" section. A reader who knows something was left out on purpose trusts the rest.

Abstract only after the facts are in. Choosing first and gathering second finds what you expected, not what is there.

## 7. Write the diagram plan

One row per question from section 1:

| Question | View | Elements (at most 15) | Boundaries shown | Flows |
|---|---|---|---|---|

- **Plan top down:** a context view first for any system, then containers, then components only where a question needs them, then one dynamic view (`sequenceDiagram`) per key flow, and a deployment view only when where it runs matters.
- **At most 15 elements per diagram.** More means two questions, or a level of zoom too deep: split it.
- **Check the flows touch each diagram:** every key flow from section 5 appears in at least one planned diagram, and every planned diagram shows part of a key flow or answers a question about structure.

Hand the brief to `architecture-diagrams` to draw.

## 8. The short form, for one small diagram

A README's "How it works", one tutorial step or a PR description needs four lines, not the whole brief:

```text
Reader:     hiring manager skimming the README
Question:   what happens to a request, end to end?
Elements:   browser, API (FastAPI), worker (Python), PostgreSQL, payments provider   (at most 15)
Boundaries: System: the service (run time); the payments provider sits outside it
```

## 9. Check before you finish

- [ ] Section 1 names the reader and 3 to 5 questions.
- [ ] Every row in sections 3 to 5 has a `path::line`, a link, or "not confirmed".
- [ ] Every boundary has exactly one kind.
- [ ] The top quality drivers are written as scenarios and ranked.
- [ ] "Left out on purpose" is filled in.
- [ ] Every planned diagram names its question, its view and at most 15 elements.
- [ ] Spot-check five evidence links: each line says what the brief claims.

Tell the user, or the skill that called this one, where the brief is, the reader and questions you chose, and anything you could not confirm.

## Where each step comes from

Every step adapts a practice written for human architects. The step says what the agent does with it:

| Practice for people | Idea | The agent step |
|---|---|---|
| ISO/IEC/IEEE 42010 | Stakeholders have concerns; each view comes from a viewpoint that frames some of those concerns | Section 1: list the readers and their questions first; section 7: each planned diagram names the question it answers |
| Kruchten's 4+1 views | Several views (logical, process, physical, development) tied together by scenarios | Sections 3 and 7: gather facts for several views, then check the key flows touch each planned diagram |
| SEI Views and Beyond | Module, component-and-connector and allocation structures are different things | Section 4: give every boundary one kind |
| arc42 | Quality goals, constraints, context, solution strategy, building blocks, runtime, deployment, crosscutting concepts, decisions, risks, glossary | The brief's section names, so it feeds `architecture-reference`'s skeleton directly |
| C4 model | Zoom levels, top down; most teams need only context and container | Section 7: plan context first, containers next, components only where a question needs them |
| Quality attribute scenarios (Bass, Clements, Kazman) | Source, stimulus, environment, artifact, response, response measure | Section 5: write each quality driver as one scenario tied to the part it stresses |
| ATAM utility tree (SEI) | Quality attributes refined into scenarios, then prioritized | Section 5: rank the scenarios and keep the top 3 to 5 |
| Architecturally significant requirements | Broad effect, strict, assumption-breaking, high risk or value | Section 6: an element earns a place when it serves one of these or a reader's question |
| Architecture reconstruction (Bass, Clements, Kazman) | Extract facts, store them in a standard form, fuse views, then abstract; iterative, not automatic | Section 3: every fact is a row with evidence; section 6 abstracts only after the facts are in |
| matklad, ARCHITECTURE.md | A codemap, and invariants, especially absences | Section 3, step 9: record the rules the code shows by what is missing |

## Dos and don'ts

✅ Do write down the reader and their questions before reading any code.

✅ Do back every element and boundary with a `path::line` or a source link, and mark the rest "not confirmed".

✅ Do name each boundary's kind: code, run time, deployment or trust.

✅ Do write quality drivers as scenarios and keep the top 3 to 5.

✅ Do list what you left out and why.

✅ Do plan top down: context, then containers, then components only where needed, then one sequence diagram per key flow.

❌ Don't start from the file tree, or describe a part from its name.

❌ Don't put a package, a process and a network in one box.

❌ Don't plan a diagram with more than 15 elements; split it by question.

❌ Don't choose what matters before the facts are in.

❌ Don't commit the brief unless the user asks; it is working material.

## Sources

- ISO/IEC/IEEE 42010:2022 summary (TRAK): <https://trak.sourceforge.io/iso_42010.html>; catalogue page: <https://www.iso.org/standard/74393.html>
- Kruchten's 4+1 views, in a Wiley excerpt: <https://catalogimages.wiley.com/images/db/pdf/9781119963998.excerpt.pdf>
- Documenting Software Architectures: Views and Beyond, 2nd edition: <https://www.pearson.com/en-us/subject-catalog/p/Clements-Documenting-Software-Architectures-Views-and-Beyond-2nd-Edition/P200000000186/>; a lecture summary of its viewtypes: <https://www.engr.uvic.ca/~seng371/lectures/L16-371-S13-bw.pdf>
- arc42 overview, twelve sections: <https://arc42.org/overview>
- The C4 model: <https://c4model.com/diagrams>
- Bass, Clements, Kazman, quality attribute scenarios: <https://people.ece.ubc.ca/matei/EECE417/BASS/ch04lev1sec3.html>; architecture reconstruction: <https://people.ece.ubc.ca/matei/EECE417/BASS/ch10lev1sec1.html>
- ATAM utility tree (DZone, 2012): <https://dzone.com/articles/what-heck-utility-tree>
- Architecturally significant requirements: <https://en.wikipedia.org/wiki/Architecturally_significant_requirements>
- How to create architecture overviews from existing code (DEV): <https://dev.to/anoop_kumar_paul/how-to-create-architecture-overviews-from-existing-code-3enm>
- matklad, ARCHITECTURE.md (2021): <https://matklad.github.io/2021/02/06/ARCHITECTURE.md.html>

## Versions this skill was checked against

Checked on 2026-12-22. The standards change slowly, but check the current edition before quoting one.

| Standard or book | Version | Note |
|---|---|---|
| ISO/IEC/IEEE 42010 | 2022 edition | Current edition; replaced the 2011 one |
| Documenting Software Architectures: Views and Beyond | 2nd edition (2010) | Module, component-and-connector and allocation viewtypes |
| Software Architecture in Practice | 4th edition (2021) is current | The linked chapters are from an earlier edition; scenarios and reconstruction are unchanged in substance |
| arc42, C4 model | no version numbers used | Section names and zoom levels |
| git | any 2.x | For the hotspot command in section 3 |
