---
name: create-investigation
description: Use when the user asks for an investigation, deep-dive, explainer, reference architecture or a "how to set up X with Y and Z" document about a technical topic (an architecture style, a stack of tools used together, a pattern, a technology choice), researched from outside sources. Not for documenting the code in the current repository; use architecture-reference for that. Researches the topic from current sources and writes one markdown document with text, tables, Mermaid diagrams, illustrative code and cited sources.
argument-hint: <topic> [audience/angle] [target folder]
---

# create-investigation

Produce one well-researched, diagram-heavy markdown document that explains how a technical topic works and how to put it into practice.

For a reference on how the code in this repository works, use `architecture-reference` instead.

## 0. Read the project first

- The project's `CLAUDE.md` for where documents go and for its conventions (language versions, build tool, type checker).
- If the project already has investigations (an `investigations/` or `docs/` folder), open one and match its structure, depth and tone.

## Input

`$ARGUMENTS` is the topic, optionally followed by an audience or angle (e.g. "for a platform team", "production focus") and a target folder.
- If the topic is empty, ask for one.
- If the topic is ambiguous (e.g. a product name shared by unrelated things), resolve it with a quick web search before asking. Ask only if the search doesn't settle it.
- Otherwise don't ask clarifying questions. Choose a sensible angle (default: "how to set this up for production in an enterprise") and say which angle you chose in the final reply.

## Output location

- Default root: `investigations/` in the current project (create it if missing), unless `CLAUDE.md` names another docs folder.
- Subfolder: a short kebab-case slug of the topic (e.g. `event-driven-ingestion`).
- File: a descriptive kebab-case name (e.g. `reference-architecture.md`), and a title, that say plainly what the document is, as the user's standing rule on document names asks; never a generic name like `doc.md`, `notes`, `Untitled` or `v2`.
- If the file already exists, don't overwrite it unless the user asked for a regeneration. Otherwise add `-2`, `-3`, and so on.
- If the user gave a target folder, use it instead.

## Step 1: Research (required, never from memory alone)

1. Get today's date from the terminal (`date +%F` or `Get-Date -Format yyyy-MM-dd`), not from context.
2. Run web searches for every component of the topic **in parallel in one turn**, in the standard search mode. Use the extended mode only for niche, very new or thin-result items. For each component, cover:
   - what it is and what it's for
   - current status and version (GA, preview, deprecated), with dates
   - how it integrates with the other components (official integrations, plugins, adapters)
   - constraints, gotchas and limitations from the official docs
   - credible alternatives or criticisms
3. If a result is thin, fetch the official docs page (with whatever web fetch tool the session has) for the key facts.
4. Record which facts are verified and which come from marketing or third-party pages. Competitor comparison pages are not neutral; say so.
5. Never invent API names, import paths, config keys, URLs or version numbers. If you can't verify one, use a clearly marked placeholder (`<your-gateway-url>`) and say "check with the vendor docs".

## Step 2: Write the document

Start from an architecture brief made from sources: run `python-dev-toolkit:architecture-analysis` on the topic, with each fact backed by a link from Step 1 instead of a `path::line`. Its reader questions, boundaries by kind and diagram plan decide which diagrams the document needs.

Copy `${CLAUDE_PLUGIN_ROOT}/skills/create-investigation/templates/investigation-skeleton.md` to the output path first, then fill it, replacing every `TODO:` line and every example diagram.

Use this section skeleton. Adapt the headings to the topic, but keep the order and keep every section that applies.

1. **Title + date line**: `# Investigation: <Topic>` then `*Date: YYYY-MM-DD*`.
2. **Summary**: 2–4 sentences on the core idea. Include a table mapping each concern or question to the component that handles it. Add a one-line rule that sums up the split (e.g. "X decides…, Y makes sure…, Z controls…"). Add a small overview Mermaid diagram.
3. **What each component is**: one subsection each, covering what it is, key capabilities as bullets, and current status. Include verified constraints from the docs. Add a blockquote note wherever facts are unverified or vendor-sourced.
4. **Reference architecture**: a context diagram (the system as one box, the people and external systems around it), then one diagram per group of tiers (for example entry points and app tier; platform and workers; identity and observability), each at most 15 nodes, with `subgraph`s labelled by boundary kind (`System:`, `Container:`, `Deployment:`, `Trust:`). Then a numbered list of boundary rules.
5. **Lifecycle / request flow**: a Mermaid `sequenceDiagram` tracing one realistic end-to-end use case, including the interesting parts (approval waits, policy checks, retries).
6. **Core design**: the main logical model of the topic, such as a `stateDiagram-v2` for agents or state machines, a data model, or a pipeline DAG. Add variants (e.g. multi-agent, sharded) as a second diagram.
7. **Failure handling / reliability**: a Mermaid decision flowchart of failure modes and responses, followed by concrete guidelines (idempotency, retries, timeouts, payload size, etc.).
8. **Security and identity**: a Mermaid sequence diagram of the authN/authZ flow with an `alt` block for allow and deny. Follow it with a security checklist (secrets, least privilege, untrusted input, audit correlation, encryption in transit and at rest).
9. **Deployment topology**: a Mermaid flowchart (VPC, cluster, managed services), plus scaling and environment guidance.
10. **Implementation sketch**: project layout and illustrative code for the key seams. Follow the project's conventions from `CLAUDE.md`; with none, use the `python-dev-toolkit` defaults: Python 3.12+, uv, hatchling in any `pyproject.toml` mention, ruff, and `ty` (never mypy) for type checking. Mark code as illustrative when any API is preview or unverified, and prefer stable APIs. Where there is a real choice between approaches, add a Mermaid decision flowchart and say which approach you recommend for this project and why.
11. **Setup steps / rollout plan**: a Mermaid `gantt` chart (start dates after today), then a numbered step list.
12. **Operational concerns**: a table (cost, versioning, evaluation/testing, multi-tenancy, incident response, data retention, or whatever fits).
13. **Trade-offs and alternatives**: honest downsides, simpler options for smaller teams, competing products, and vendor-bias caveats. End with a labelled recommendation: the option you'd pick for the reader's setup and why.
14. **Sources**: a markdown link list of every URL used.

Draw one diagram per question in the brief's diagram plan, usually 6 to 12, using several diagram types, each with `python-dev-toolkit:architecture-diagrams`. Length should be proportional to the topic; a thorough investigation is typically 400 to 600 lines.

### Writing rules
- Write plain, direct technical prose. Bold the key term in a bullet, then explain it.
- Don't pad, and don't use marketing language. Every section should help someone build or decide.
- Keep facts dated ("public preview as of July 2026").
- Put opinions and recommendations in clearly labelled guidance, separate from facts.
- **Options always come with a recommendation.** Give only options that are architecturally sound and fit the project's current codebase (its structure, boundaries and conventions), or with no codebase, the setup the document targets. Every set of options, including possible code additions, deletions or updates, ends with your recommendation and the reason for it.

### Diagrams

Draw every diagram with `python-dev-toolkit:architecture-diagrams`: its recipes, its readability checklist (one question per diagram, at most 15 nodes, `flowchart TB`, labelled one-way arrows, `accTitle` and `accDescr`, prose after each) and its Mermaid rules for renderers.

## Step 3: Validate

1. Run `python3 ${CLAUDE_PLUGIN_ROOT}/hooks/diagram_check.py check --render <file>`. `--render` needs the `mermaid` CLI (npm package `mermaid` 13.0.0, Node 20 or later): where `npx` is available and the user is fine with it, install it to a scratch folder with `npm install --prefix /tmp/mermaid-cli --ignore-scripts mermaid@13.0.0` and pass `--mermaid-cli /tmp/mermaid-cli/node_modules/.bin/mermaid`. Fix every error, and every warning you can. If rendering isn't possible, run the check without `--render` and say that the diagrams weren't rendered.
2. Check that every URL in Sources was actually returned by research, and that every placeholder is marked.
3. Check before you report:
   - [ ] All 14 sections are present, or marked "not applicable" with a reason.
   - [ ] Every version has a date and a source.
   - [ ] Every placeholder is marked (`<your-gateway-url>`, "check with the vendor docs").
   - [ ] `grep -n 'TODO:' <file>` prints nothing: no skeleton text or example diagram is left.
   - [ ] Every Sources link came from the research.
   - [ ] The file name follows the output rules above.
   - [ ] The diagram check in step 1 prints no errors.

## Step 4: Report

Reply briefly with:
- the full absolute path of the document
- the angle chosen and a 3–5 bullet summary of the core findings, with your recommendation where the document compares options
- what's verified vs. vendor-sourced, and anything left as a placeholder
- whether the Mermaid diagrams were rendered and validated
- a "Sources:" list of markdown links
