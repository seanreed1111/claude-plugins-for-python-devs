---
name: architecture-reference
description: Use when the user asks for an architecture reference, architecture doc, ARCHITECTURE.md, blueprint, system overview, codebase map, deep dive or "explain how this code works" write-up for code in the current repository, or wants one updated. Writes a generated deep-dive reference with a linked table of contents, clear prose on how and why it works, filepath::linenum code links that a build step keeps correct and CI checks, and Mermaid diagrams, for both people and agents. Saves to docs/ at the repository root unless told otherwise.
argument-hint: [what to cover: the whole repo, a package or a subsystem] [destination folder]
---

# architecture-reference

Write a deep-dive architecture reference for code in this repository: a document that lets a person or an agent who has never seen the code find their way around, understand why it is built the way it is, and change a part safely. Two worked examples live in the python-dev-toolkit repository: its own `docs/ARCHITECTURE.md` and `plugins/code-health/docs/ARCHITECTURE.md`.

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project and pick the destination folder (sections 0 and 1).
2. Copy the builder and the skeleton (section 2, steps 1 and 2).
3. Read the entry points, the tests and the git hotspots (section 3).
4. Write the `.src.md`, every code reference as `{{path|needle}}` (section 2).
5. Run the builder, then `--check` (section 7).
6. Add the CI job (section 2, step 3).
7. Spot-check ten links and report (section 7).

**Done when:** `python3 <destination>/build_architecture.py --check` says the file is up to date and the CI job exists.

The user's rule, which everything here builds on:

- It is a deep dive, with a table of contents at the top that links to each section.
- The prose is insightful and clear and explains how the code works.
- Code references are links in the form `filepath::linenum`.
- It has Mermaid diagrams.
- Both agents and people can understand how the code works from it.
- With no destination given, it goes in `docs/` at the repository's top level, created if missing.

This skill is for the repository's own code. For a researched write-up about a technology, a stack or a pattern in general, use `create-investigation` instead.

## 0. Read the project first

- `CLAUDE.md`, `AGENTS.md`, the README and `pyproject.toml` (or the language's manifest): what the system is, its layout, its conventions and commands.
- `docs/`: is there already an architecture reference, a `build_architecture.py`, ADRs in `docs/decisions/`, or a docs site (MkDocs, Sphinx) with its own conventions? An existing reference is updated in place, keeping its structure, not replaced.
- `.github/workflows/`: where a check job would go.
- The project's own rules win over this skill where they differ.

## 1. Where it goes

1. A destination the user names wins.
2. Otherwise a docs folder that the project's `CLAUDE.md` or docs site names for architecture docs.
3. Otherwise `docs/` at the repository root (`git rev-parse --show-toplevel`), created if missing.

The file is `ARCHITECTURE.md` for the whole repository. For one part of it, add a suffix (`ARCHITECTURE-ingest.md`) and link it from the main reference if there is one. Its source is the same name ending in `.src.md`, next to it. If the target file exists and the user didn't ask for a rewrite, update it.

A package that installs on its own (a plugin, a separately published library) may keep its reference inside its own folder, as `plugins/code-health/docs/` does, when the user or the project asks for that.

## 2. Make the line numbers stay right

`filepath::linenum` links are the most useful thing in the document and the first thing to go stale: matklad's ARCHITECTURE.md advice is to name files rather than link them for exactly that reason. This skill keeps the links and removes the staleness with a build step.

Options, and the recommendation:

| Option | Fits when | Trade-off |
|---|---|---|
| **Generated reference with a CI check** (the source names each line by a piece of its text; a script writes the links; CI runs `--check`) | Any reference that will live in the repository | One small standard-library script and one CI job to add |
| Hand-written `path::line` links, checked once | A one-off snapshot the user will not keep, such as a review attachment | Every link drifts with the next edit above it; nothing notices |
| Names only, no line links (matklad's approach) | Never for this user: his rule asks for `filepath::linenum` | Robust, but agents and people have to search for each name |

**Recommendation:** the generated reference with a CI check. It meets the rule and gives the document the same guarantee as code: CI fails when it is wrong. For a one-off snapshot, use hand-written links to a commit (`https://github.com/<owner>/<repo>/blob/<sha>/<path>#L<line>`), which never move, and say which commit it describes.

Set it up:

1. Copy `${CLAUDE_PLUGIN_ROOT}/skills/architecture-reference/templates/build_architecture.py` to the destination folder, unless the project already has one. It needs only Python 3.12+ and builds every `*.src.md` next to it.
2. Copy `${CLAUDE_PLUGIN_ROOT}/skills/architecture-reference/templates/ARCHITECTURE.src.md` as the starting skeleton, renamed to match the target.

   The builder resolves `{{path|text}}` to the one line of `path` that contains `text` (`{{path|text|n}}` for the n-th, `{{path}}` for the file) and writes `[path::line](relative/path#Lline)`. Relative links open the line on GitHub on whichever branch the reader is viewing and work in a local checkout. It fails, naming each problem, when a file is gone, the text is not found or is ambiguous, a link in the contents points to no heading, or a `##` section is missing from the contents. Write `\{{...}}` to show the syntax literally.

   Two examples: the first links a whole file, as the skeleton does; the second links the one line that contains
   `def create_app(`.

   ```markdown
   {{src/yourpkg/__init__.py}}
   {{src/yourpkg/app.py|def create_app(}}
   ```

3. Add a CI job. If the project uses the `ci-checks` workflow, add it there; otherwise to the project's existing workflow, using the same pinned actions it already uses:

   `<destination>` is the folder from section 1; `docs` when the user named none.

   ```yaml
     architecture:
       runs-on: ubuntu-latest
       steps:
         - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
           with:
             persist-credentials: false
         - name: <destination>/ARCHITECTURE.md is current
           run: python3 <destination>/build_architecture.py --check
   ```

## 3. Read the code before writing a word

The document is only as good as the reading behind it. Never describe a part from its file name.

1. **Get the date and commit** for the Covers line: `date +%F` and `git rev-parse --short HEAD`.
2. **Find the entry points**: console scripts and `[project.scripts]`, `__main__.py`, the app factory or `main()`, CLI commands, request handlers, scheduled jobs, hooks. Follow each one inward.
3. **Map the parts and their dependencies**: packages and modules, what imports what, where the composition root is (where concrete adapters are wired to Protocols). Use `rg` and the project's own tools; read the code, not only signatures.
4. **Read the tests**: they show the intended behaviour and the edge cases, and are the best evidence for a claim.
5. **Find where change happens**: `git log --format= --name-only | sort | uniq -c | sort -rn | head -20` shows the hotspots a reader is most likely to need. If the `code-health` plugin is installed, its hotspot tool does this better.
6. **Look for the invisible rules**: things that must never happen (a layer that must not import another, a client that must be shared, a function that must stay pure). They show up as absences, so check them with a search.
7. **Write down what surprised you** as you go. Each surprise is either a sharp edge for section 11 or a sign that the document needs to explain something.

For a large repository, read in parallel (one subagent per top-level part, each returning facts with `path::line` evidence), then write the document yourself so it has one voice.

## 4. The shape of the document

Start from the skeleton. The sections combine arc42's views (context, building blocks, runtime, deployment, crosscutting concepts, decisions, risks), the C4 model's levels of zoom, and matklad's codemap and invariants. Keep every section that applies, merge or drop the rest, and add one section per major part. For a repository under about 2,000 lines of code, always write sections 1 to 4, the invariants, the quick index for agents and keeping it accurate; write the others only where the code has something real to say there, and never pad a section to fill it.

| Section | What it answers | Usual diagram |
|---|---|---|
| Header | What this is, what it covers (scope, commit, date), how to read code references, why the line numbers are right | none |
| Contents | Every `##` section, linked | none |
| 1. The big picture | What problem it solves, who and what is around it, the one or two ideas behind the design | Context: a `flowchart` with the system as one box, people and external systems around it |
| 2. Where things live | "Where is the thing that does X?" and "What does this thing do?" | A codemap table: path, what it is, layer |
| 3. Building blocks and boundaries | The parts inside, what may depend on what, and what must not | Containers or components: a `flowchart` with `subgraph`s |
| 4. Key flows | How two to four important scenarios run, step by step | `sequenceDiagram` per scenario |
| 5+. One section per major part | Responsibility, how it works, why it is built that way | Whatever fits: `flowchart`, `stateDiagram-v2`, `classDiagram` |
| Data and state | The main types, who owns them, where state lives and its lifecycle | `erDiagram` or `stateDiagram-v2` |
| Cross-cutting concerns | Config, errors, logging, concurrency, security, performance: the shared approach, once | Optional |
| Invariants | Rules the code doesn't show, above all absences, and how each is enforced | none |
| Decisions and trade-offs | Why it is this way, what was rejected; links to ADRs | A decision `flowchart` where there is a real fork |
| Extending | How to add the common things, naming the files to touch | none |
| Known limits and sharp edges | What surprised you, with options and a recommendation each | none |
| Quick index for agents | "If you need to... start at" with a code reference each | A table |
| Keeping it accurate | How to rebuild, what CI checks, what to keep in step | none |

Add a deployment section (a `flowchart` of processes, containers and managed services) when how the code runs matters to understanding it, and a short glossary when the domain has terms a newcomer won't know.

Length follows the system: a few hundred lines for a small service, more for a large one. A system too big for one readable document gets a top-level reference that covers sections 1 to 4 and links to one reference per part.

## 5. How to write it

The reference explains; it is not an API listing or a tutorial. Diátaxis calls this kind of document "explanation": it answers *why*, makes connections and is allowed to have a point of view.

- **Lead each section with its point.** One or two sentences a reader could stop after, then the detail.
- **Explain why, not only what.** "The client is created once in the lifespan because each `AsyncClient` holds a connection pool" teaches; "the client is created in the lifespan" only describes.
- **Put a code reference on every claim a reader might want to check**, at the line where the thing happens or is decided, not at the top of the file. Point at definitions and decision points, not at incidental lines.
- **Choose needles that survive edits**: a `def`/`class` line, a distinctive string or a unique call. Avoid needles that are common (`return`), likely to be reworded, or that appear in comments elsewhere.
- **Use tables for facts with the same shape** (settings, env vars, commands, files, error codes). Agents and people both answer "what is the default for X" faster from a table than from prose.
- **Give exact commands** in fenced code blocks, as the project runs them.
- **State the negatives.** "Nothing under `domain/` imports from `web/`" is worth more to a newcomer, and to an agent about to add that import, than another paragraph of description.
- **Keep instructions and reference out of the explanation.** A step-by-step procedure goes in the "Extending" section; a long option list stays in the code or a reference page and is linked.
- **Every term once.** Define a term the first time, then use the same word for the same thing throughout.
- **Say what is unknown.** If you could not confirm something, write that, rather than guessing.
- **Options come with a recommendation.** Any choice you lay out (in sharp edges, decisions or extending) offers only options that are architecturally sound and fit this codebase's structure and conventions, and ends with your recommendation and the reason.

**For agents as well as people:**

- Headings that say what the section is about, numbered, so a reference like "section 7" is unambiguous.
- Each section readable on its own: name the files and parts it talks about rather than "as above".
- Every diagram followed by prose that says what it shows and what to notice. An agent reads the text more reliably than the diagram.
- The quick index for agents maps tasks to starting points.
- The source of truth stays in the repository: no links to private wikis or chats that an agent cannot open.

## 6. Diagrams

Mermaid renders on GitHub and GitLab and is text an agent can read. Use the stable diagram types: `flowchart`, `sequenceDiagram`, `stateDiagram-v2`, `classDiagram`, `erDiagram`. Mermaid's `architecture-beta` is still marked beta (its syntax may change incompatibly), and its `C4Context`/`C4Container` syntax lists unfinished features and renders unevenly between viewers, so draw C4-style views with `flowchart` and `subgraph` instead.

Apply the C4 model's diagram review checklist to every diagram:

- **A title and a clear scope.** Put `accTitle:` and `accDescr:` (Mermaid's accessible title and description) at the top of each diagram, so screen readers and agents get a text version.
- **Every element named, with its purpose** and its technology where relevant (`"API<br/>FastAPI"`).
- **Every arrow labelled with what it does**, in the direction it points, with the protocol where relevant (`-- "publishes OrderPlaced, AMQP" -->`).
- **A key** when shapes, colours or line styles carry meaning; otherwise keep them uniform.
- **One idea per diagram.** Split a crowded diagram into several that each tell part of the same story.

Mermaid safety rules:

- Quote any label with parentheses, colons, `#`, `;` or `<br/>`: `A["parse (strict)"]`.
- Don't use `end` as a node id, and keep node ids unique across subgraphs.
- In `sequenceDiagram`, keep participant aliases short and put long text in `Note over`.
- A Mermaid comment is `%%`; nothing inside a diagram is a heading or a link.

## 7. Check before you finish

```bash
python3 <destination>/build_architecture.py          # writes <destination>/ARCHITECTURE.md
python3 <destination>/build_architecture.py --check  # what CI runs; must say "up to date"
```

- The build reports no broken references, no contents links without a heading and no section missing from the contents.
- **Every diagram renders.** View the file on GitHub, or, where Node is already set up and the user is fine with it, run `npx -p @mermaid-js/mermaid-cli mmdc -i <destination>/ARCHITECTURE.md -o /tmp/architecture-check.md`, which fails on a syntax error.
- **Spot-check the claims**: open ten code links at random and confirm each line says what the text claims.
- **Run every command** the document quotes, or say it was not run.
- **Read the first paragraph of each section alone**: does it say what the section is about?
- The CI job is added and the toolkit's standing rules hold (options come with a recommendation).
- Tell the user where the files are, what the document covers, any sharp edges found, and anything you could not confirm.

## 8. Keeping it accurate

- The CI check catches moved and deleted lines, not wrong prose. The "Keeping this document accurate" section lists what else to keep in step (the README, schemas, the parts this document describes), so whoever changes those parts updates it in the same change.
- When you change code that a reference describes, rebuild it and update the prose in the same commit.
- Change the Covers line's commit and date when you make a substantive update.
- Delete what is no longer true. Stale explanation misleads agents more than a missing one.

## Dos and don'ts

✅ Do read the entry points, tests and git history before writing, and put a code link on every checkable claim.

✅ Do generate the links from content needles and check them in CI, so `path::line` stays right.

✅ Do lead every section and diagram with its point, and follow every diagram with prose.

✅ Do state invariants and boundaries, above all the things that must never happen.

✅ Do give every diagram `accTitle`, `accDescr`, named elements and labelled arrows.

✅ Do update an existing reference in place and keep its structure.

❌ Don't describe a module from its name or signature alone.

❌ Don't hand-write line numbers in a document that will live in the repository.

❌ Don't paste long code listings; link to the line and explain it.

❌ Don't use `architecture-beta` or Mermaid's C4 syntax for diagrams that must render everywhere.

❌ Don't fill the document with reference material (every setting, every endpoint) that belongs in the code or a reference page.

❌ Don't offer options without a recommendation, or options that don't fit this codebase.

## Sources

- arc42 template and its twelve sections: <https://docs.arc42.org/home/>
- The C4 model: <https://c4model.com/> and its diagram review checklist: <https://c4model.com/diagrams/checklist>
- Diátaxis, explanation: <https://diataxis.fr/explanation/>
- matklad, ARCHITECTURE.md (2021): <https://matklad.github.io/2021/02/06/ARCHITECTURE.md.html>
- Microsoft ISE, "Documentation is the new source code" (2026): <https://devblogs.microsoft.com/ise/documentation-is-the-new-source-code/>
- Mermaid accessibility (`accTitle`, `accDescr`): <https://mermaid.js.org/config/accessibility.html>; architecture diagrams (beta): <https://mermaid.js.org/syntax/architecture>; C4 diagrams: <https://mermaid.js.org/syntax/c4.html>
- MADR, for ADRs in `docs/decisions/`: <https://adr.github.io/madr>
- GitHub permanent links: <https://docs.github.com/en/repositories/working-with-files/using-files/getting-permanent-links-to-files>

## Versions this skill was checked against

Checked on 2026-12-12. Before stating version-specific behaviour, check the current release notes.

| Tool or standard | Version | Note |
|---|---|---|
| Python (for `build_architecture.py`) | 3.12+ | Standard library only |
| Mermaid | 12.4.1 | `architecture-beta` is still beta (since 11.1.0) |
| `@mermaid-js/mermaid-cli` | 12.2.0 | Optional local render check |
| MADR | 4.0.0 | ADR template, `docs/decisions/NNNN-title.md` |
| arc42, C4 model | no version numbers | Used for structure and the diagram checklist |
