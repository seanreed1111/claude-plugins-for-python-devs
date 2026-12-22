---
name: architecture-diagrams
description: Use when drawing, fixing or reviewing an architecture, system, container, component, deployment or data-flow diagram, or any Mermaid diagram in a README, architecture reference, investigation, tutorial, plan, PR description or blog post, and when a diagram renders too small to read or doesn't explain the system. Starts from an architecture brief (architecture-analysis), plans one diagram per question, draws C4-style views with Mermaid flowchart and sequenceDiagram from tested recipes, and checks each one renders large enough to read on GitHub.
argument-hint: [what to draw, or the file whose diagrams to fix] [who will read it]
---

# architecture-diagrams

Draw diagrams that a person can read at a glance on GitHub and that explain the system rather than list its files. Every diagram here answers one question from an architecture brief, shows one level of zoom, labels every part and every arrow, and renders large enough to read.

The two most common failures this skill prevents: a diagram drawn from the file tree, which renders but explains nothing, and a wide `flowchart LR` that GitHub shrinks to fit the page until its text is 5 px tall. The first is fixed by analyzing before drawing (`architecture-analysis`); the second by layout rules and a render check.

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project (section 0).
2. Start from the architecture brief, or write its short form (section 1).
3. Plan the set of diagrams top down, one per question (section 2).
4. Draw each one from a recipe in `references/mermaid-recipes.md`, against the checklist (sections 3 and 7).
5. Look at the text render as a person would and fix crowding (section 4).
6. Run the checker, with `--render` where the `mermaid` CLI is available (section 5).
7. Write the heading, key and prose around it (section 6).

**Done when:** every diagram renders, answers a question from the brief, meets the readability checklist, and is followed by prose that says what it shows.

## 0. Read the project first

- `CLAUDE.md` and the README: where diagrams go and any house style for them.
- The document the diagram goes into: its existing diagrams, its headings, what it already explains.
- The project's own rules win over this skill where they differ. A docs site with its own Mermaid setup (MkDocs, Docusaurus) may render differently from GitHub; check there too.

## 1. Start from the brief

A diagram drawn before anyone decided what matters shows the file tree. So:

- **For an architecture reference, an investigation, a design plan or any set of diagrams:** run `python-dev-toolkit:architecture-analysis` first. Its brief ends with a diagram plan: one row per reader question, with the view, at most 15 elements, the boundaries and the flows.
- **For one small diagram** (a README's "How it works", one tutorial step, a PR description), write the brief's short form in four lines before drawing:

```text
Reader:     who reads this
Question:   the one question this diagram answers
Elements:   the parts it needs, at most 15
Boundaries: which boxes, and what kind each is (code, run time, deployment, trust)
```

If you can't fill in the question, you don't yet know what to draw.

## 2. Plan the set, top down

Follow the C4 model's levels of zoom, and stop as soon as the reader's questions are answered:

1. **Context** for any system: the system as one box, the people who use it, the systems it talks to.
2. **Container** next: what runs inside the system (apps, services, databases, queues) and how they talk.
3. **Component** only where a question needs one container's insides.
4. **Dynamic:** one `sequenceDiagram` per key flow from the brief.
5. **Deployment** only when where it runs matters (cost, failure, scaling, network access).

One question and one level of zoom per diagram. Most systems need a context and a container diagram and one or two dynamic ones; most teams never need a code-level diagram.

## 3. Draw from a recipe

Copy the matching recipe from `${CLAUDE_PLUGIN_ROOT}/skills/architecture-diagrams/references/mermaid-recipes.md` and replace its example system with yours. Each recipe is tested: it renders under 900 px wide and meets every rule in the checklist (section 7). For a whole set, start from `${CLAUDE_PLUGIN_ROOT}/skills/architecture-diagrams/templates/diagram-set.md`, which has the context, container, component and dynamic diagrams with `UPPERCASE` placeholders.

While you draw:

- **Name every element in three parts:** its name, its `[type: technology]` and one line on what it does, joined with `<br/>`. People and external systems show their name and role.
- **Every subgraph is a boundary** with a label that starts with its kind: `System:`, `Container:` (run time), `Layer:` (code), `Deployment:` or `Trust:`. Nest a box only when the inner thing runs or lives inside the outer one.
- **Every arrow points one way** and carries a verb phrase, plus the protocol when it crosses a process: `api -->|"Charges cards, REST"| payments`.
- **Use the fixed `classDef` set** from the recipes for element kinds, and put a key table under the diagram.

A step-by-step process diagram (a hook's decision flow, a pipeline, a tutorial's steps) is not an architecture diagram: it needs no boundaries or element types, and labels only the arrows that leave a decision. Section 9 of the recipes shows one.

## 4. Look at it as a person would

Render the diagram as text and read the layout before anyone else sees it:

```bash
npx --yes mermaid@13.0.0 render diagram.mmd --format ascii
```

The `mermaid` package (13.0.0 and later) ships this CLI and needs Node 20 or later and no browser. Run it where Node is set up and the user is fine with it; otherwise say the diagram wasn't rendered. To render one block from a Markdown file, copy the block's lines (without the fences) into a scratch `.mmd` file, or pipe them in with `-` in place of the file name.

In the text render, look for:

- **Long rows:** more than 4 boxes side by side means the diagram will be wide. Change the layout or split it.
- **Crossings and long detours:** usually a sign that two questions share one diagram.
- **Crowding:** labels that wrap to five or more lines. Shorten them; the detail goes in the prose.

## 5. Run the checker

The plugin ships a standard-library checker for the rules in section 7 that a script can check:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/hooks/diagram_check.py check <file.md>
python3 ${CLAUDE_PLUGIN_ROOT}/hooks/diagram_check.py check --render <file.md>   # when `mermaid` is on PATH
```

It reads every ```` ```mermaid ```` block in `.md` and `.mdx` files (and whole `.mmd` files), prints one line per finding, `path:line: DG004 error: edge "api --> db" has no label`, and exits 1 when any error is left. Fix every error; fix each warning or say in the prose why it stays.

- **With `--render`** it also renders each block with the `mermaid` CLI: `DG100` when the block doesn't render (a syntax error, with Mermaid's message), `DG101` when its text would be under 12 px. GitHub shrinks any diagram wider than the page column to fit, text included, so the text a reader sees is the font size the render declares (14 px in Mermaid 13) × 900 ÷ the diagram's width: a diagram up to about 1,050 px wide keeps 12 px text. Without the CLI it prints a note and skips those two rules. `--mermaid-cli PATH` points at a CLI that isn't on `PATH`, such as `node_modules/.bin/mermaid`.
- **A deliberate exception** goes inside the block, with a reason: `%% python-dev-toolkit: allow[DG002] the full pipeline is the point of this diagram`. Without a reason it doesn't apply.

| Code | Rule |
|---|---|
| DG000 | A line the checker can't read (warning), or an allow comment with no reason (error) |
| DG001 | No `accTitle` or `accDescr` |
| DG002 | More than 15 nodes (a warning above 12) |
| DG003 | More than 20 edges |
| DG004 | An arrow with no label: every arrow in an architecture flowchart, only arrows leaving a decision in a process flowchart |
| DG005 | A two-way arrow: `<-->`, `o--o`, `x--x` |
| DG006 | A subgraph with no quoted label starting `System:`, `Container:`, `Layer:`, `Deployment:` or `Trust:` |
| DG007 | `architecture`, `C4*`, `block`, `%%{init}%%` or `layout: elk` |
| DG008 | An architecture node with no `[type: technology]` line (warning) |
| DG009 | `LR` or `RL` with more than 6 nodes (warning) |
| DG010 | A `style` line, or recipe colours with no key table under the diagram (warning) |
| DG011 | More than 5 sequence participants (warning) |
| DG012 | No prose after the diagram (warning) |
| DG100, DG101 | With `--render`: doesn't render; text under 12 px |

Then check the rules the script can't (5 and 8 in section 7) by eye.

## 6. Write around it

- **A heading above** that says what the diagram is about.
- **A key table** right under any diagram that uses the `classDef` colours or shapes, holding only the kinds that diagram shows (the recipes have one for each view).
- **One to three sentences after it** saying what it shows and what to notice: the point a reader should take away, not a list of its boxes. An agent reads the prose more reliably than the diagram, and a diagram can't explain why.

## 7. The readability checklist

This list is the contract: the recipes meet it, and dev-blog's `reference/diagrams.md` holds an identical copy. Rules marked "(checked)" are enforced by `hooks/diagram_check.py` (section 5).

<!-- diagram-checklist:start -->
1. One question and one C4 level per diagram, named in `accTitle` ("Container diagram for Orders"), with `accDescr` saying what it shows. (checked: `accTitle` and `accDescr` present)
2. At most 15 nodes; split above that. At most 20 edges. (checked)
3. Every node shows its name, `[type: technology]` and one line on what it does. People and external systems show name and role. (checked: warns on a node with no `[`)
4. Every subgraph is a boundary with a label that starts with its kind: `System:`, `Container:` (run time), `Layer:` (code), `Deployment:` or `Trust:`. Nest a box only when it runs or lives inside the outer one. (checked)
5. The system in scope is one visible boundary; external systems sit outside it.
6. Every arrow points one way and has a label: a verb phrase, plus the protocol when it crosses a process. Never "uses" alone, never `<-->`. In a process flowchart with no boundaries or element types, only the arrows leaving a decision need a label. (checked)
7. `flowchart TB` by default. `LR` only when no row holds more than 4 nodes. At most 5 participants in a `sequenceDiagram`, with messages under about 25 characters. (checked: warns on `LR` with more than 6 nodes, and on more than 5 participants)
8. Labels wrap with `<br/>` at about 30 characters a line; no sentences inside nodes.
9. Element kinds use the fixed `classDef` set from the recipes (person, system, container, component, datastore, external), never ad-hoc `style` lines. A key table follows any diagram that uses them. (checked: warns)
10. Only `flowchart` (or its alias `graph`), `sequenceDiagram`, `stateDiagram-v2`, `erDiagram`, `classDiagram`, `gantt`. No `architecture` or `architecture-beta`, `C4*`, `block`, `layout: elk` or `%%{init}%%`. (checked)
11. At a 900 px column, the rendered text is at least 12 px: the font size × 900 ÷ the diagram's width. (checked with a render)
12. Prose after the diagram says what it shows and what to notice; the diagram never carries the explanation alone. (checked: warns when no prose follows)
<!-- diagram-checklist:end -->

## 8. Mermaid safety rules

Renderers are strict, and GitHub shows a broken diagram as an error box.

- Quote every label that holds parentheses, colons, `#`, `;`, `<br/>` or a `[type]` line: `api["Orders API<br/>[Container: FastAPI]"]`.
- Use `<br/>` for line breaks only inside quoted labels.
- Don't use `end` as a node id, and keep node ids unique across subgraphs.
- In `sequenceDiagram`, keep participant aliases short and put long text in `Note over`.
- In `gantt`, use `dateFormat YYYY-MM-DD` and `after <id>` dependencies.
- A Mermaid comment is `%%`; nothing inside a diagram is a heading or a link.
- Settings go in a `config:` frontmatter block, never a `%%{init}%%` directive (deprecated since Mermaid 10.5.0).

## 9. Which Mermaid diagram types to use

| Diagram type | Use for architecture? | Why |
|---|---|---|
| `flowchart` with `subgraph` | **Yes, the default** | Labelled edges, labelled subgraphs as boundaries, `classDef` for element kinds, renders everywhere. A subgraph's own `direction` is ignored once any of its nodes links outside it |
| `sequenceDiagram` | Yes, for dynamic views | One scenario in time order; each participant adds a column |
| `stateDiagram-v2`, `erDiagram`, `classDiagram` | For their own jobs | Lifecycles, data, types; not system boundaries |
| `gantt` | For plans | Rollout steps over time |
| `C4Context`, `C4Container` and friends | No | Layout follows statement order, not automatic placement; no legend or tags |
| `architecture` (was `architecture-beta`) | No | No edge labels in the documented syntax; icon packs can't be registered on GitHub; siblings can overlap |
| `block` (was `block-beta`) | No | Manual columns; docs incomplete |

## 10. Check before you finish

- [ ] Every diagram names its question in `accTitle` and answers a question from the brief.
- [ ] `python3 ${CLAUDE_PLUGIN_ROOT}/hooks/diagram_check.py check --render <file>` prints no errors (without the `mermaid` CLI, run it without `--render` and say the diagrams weren't rendered).
- [ ] Every rule in the checklist (section 7) holds, or the prose says why one doesn't.
- [ ] Every diagram that uses colours or shapes has a key table under it.
- [ ] Every diagram is followed by one to three sentences saying what to notice.
- [ ] Where the file is on GitHub, open it in light and dark mode and confirm the colours read in both.

Tell the user where the diagrams are, which questions they answer, and whether they were rendered.

## Dos and don'ts

✅ Do start from an architecture brief, or its four-line short form.

✅ Do plan top down: context, then containers, then components only where needed, then one sequence diagram per key flow.

✅ Do use `flowchart TB`, at most 15 nodes, labelled one-way arrows and labelled boundaries.

✅ Do give every node its name, `[type: technology]` and one line on what it does.

✅ Do look at the ASCII render and run the checker before handing a diagram over.

✅ Do follow every diagram with prose that says what to notice, and a key when colours or shapes mean something.

❌ Don't start drawing from the file tree.

❌ Don't put a package, a process and a network in one box, or nest boxes that don't run inside each other.

❌ Don't use `flowchart LR` for anything with a row wider than 4 nodes.

❌ Don't use Mermaid's `architecture`, `C4*` or `block` types, `layout: elk` or `%%{init}%%` for diagrams people will read on GitHub.

❌ Don't label an arrow "uses", or leave it bare, or point it both ways.

❌ Don't rely on frontmatter `fontSize` to fix a diagram that is too wide; change its layout or split it.

## Sources

- The C4 model: diagrams <https://c4model.com/diagrams>, notation <https://c4model.com/diagrams/notation>, review checklist <https://c4model.com/diagrams/checklist>, FAQ <https://c4model.com/faq>
- arc42 FAQ D-7, 5 to 15 elements per diagram: <https://faq.arc42.org/questions/D-7/>
- Ilograph, diagram mistakes: <https://www.ilograph.com/blog/posts/diagram-mistakes/>
- InfoQ, Crafting architectural diagrams: <https://www.infoq.com/articles/crafting-architectural-diagrams>
- Mermaid docs: flowchart <https://mermaid.js.org/syntax/flowchart.html>, C4 <https://mermaid.js.org/syntax/c4.html>, architecture <https://mermaid.js.org/syntax/architecture.html>, block <https://mermaid.js.org/syntax/block.html>, directives <https://mermaid.js.org/config/directives.html>, accessibility <https://mermaid.js.org/config/accessibility.html>
- Mermaid 13.0.0 release: <https://github.com/mermaid-js/mermaid/releases/tag/mermaid%4013.0.0>
- GitHub, creating diagrams: <https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/creating-diagrams>

## Versions this skill was checked against

Checked on 2026-12-22. Before stating version-specific behaviour, check the current release notes.

| Tool | Version | Note |
|---|---|---|
| `mermaid` (npm) | 13.0.0 (2026-12-16) | Ships the `mermaid render` CLI, no browser needed; needs Node 20 or later; default font 14 px |
| Node.js | 20 or later | Checked on 22.24.0 |
| `@mermaid-js/mermaid-cli` (`mmdc`) | 12.2.0 | Still Mermaid 12 and needs Puppeteer and a Chrome download; not used here |
| Mermaid on GitHub | not published | GitHub renders in the reader's browser; render an `info` block to see the version |
