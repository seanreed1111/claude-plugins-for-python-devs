# Diagrams in posts

Every Mermaid diagram in a post meets this checklist, so a reader sees it at full size on the blog and on GitHub and learns something from it. python-dev-toolkit's `architecture-analysis` and `architecture-diagrams` skills hold the full method (analyze first, plan one diagram per question, tested recipes and a checker); this file keeps the checklist here because dev-blog installs on its own.

Before drawing, write four lines: the reader, the one question the diagram answers, the elements it needs (at most 15) and its boundaries. In a tutorial, the first diagram shows the simplest working version, and each later one is the same diagram with one step added.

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

A post's diagrams are usually process flowcharts (steps, a request's path) rather than architecture diagrams: they need `accTitle`, `accDescr`, `flowchart TB` and labels on the arrows that leave a decision, and no boundaries or element types. Use the boundary and element rules when the post shows a system's parts.

When the `mermaid` CLI (npm package `mermaid` 13.0.0) is available, `mermaid render <file> --format ascii` shows the layout as text before publishing, and `--format svg` gives the width: a diagram wider than about 1,050 px shrinks its 14 px text below 12 px in a 900 px column.
