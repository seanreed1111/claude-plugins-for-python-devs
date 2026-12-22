# <System name> architecture reference

<!-- One paragraph: what the system is, what problem it solves, who uses it, and what this document
     lets a reader do (find their way around, change a part safely, add a new one). -->

**Covers:** <what is in scope, for example "the `yourpkg` service and its worker">, as of commit `<short sha>` (<YYYY-MM-DD>). <What is out of scope, and where it is documented.>

**How to read the code references.** A reference looks like `path::line`, for example {{src/yourpkg/__init__.py}}. The path is relative to the repository root. Each one is a relative link, so it opens that line on GitHub on the branch you are viewing and resolves in a local checkout. Agents can turn `path::line` into a read of `<path>` starting at `line`.

**Why the line numbers are right.** This file is generated. Its source, `<name>.src.md`, names each reference by a piece of text on the line rather than by a number, and `build_architecture.py` finds the current line for each one; CI fails when this file is out of date. [The last section](#13-keeping-this-document-accurate) explains how to edit it.

## Contents

1. [The big picture](#1-the-big-picture)
2. [Where things live](#2-where-things-live)
3. [Building blocks and their boundaries](#3-building-blocks-and-their-boundaries)
4. [Key flows](#4-key-flows)
5. [<First major part>](#5-first-major-part)
6. [Data and state](#6-data-and-state)
7. [Cross-cutting concerns](#7-cross-cutting-concerns)
8. [Invariants and rules the code doesn't show](#8-invariants-and-rules-the-code-doesnt-show)
9. [Decisions and trade-offs](#9-decisions-and-trade-offs)
10. [Extending the system](#10-extending-the-system)
11. [Known limits and sharp edges](#11-known-limits-and-sharp-edges)
12. [Quick index for agents](#12-quick-index-for-agents)
13. [Keeping this document accurate](#13-keeping-this-document-accurate)

---

## 1. The big picture

<!-- The bird's eye view: the problem, the system's boundary, the people and systems around it, and
     the one or two ideas that explain the design. A reader who stops here should still know what
     the system is for and roughly how it works. -->

```mermaid
flowchart TB
    accTitle: System context diagram for SYSTEM
    accDescr: Who uses SYSTEM, which external systems it talks to, and over what.

    user(["PERSON<br/>[Person]<br/>ROLE"]):::person
    sys["SYSTEM<br/>[Software system]<br/>WHAT IT DOES"]:::system
    ext["OTHER SYSTEM<br/>[External system]<br/>WHAT IT DOES"]:::external

    user -->|"Uses, HTTPS"| sys
    sys -->|"Reads orders from, REST and JSON"| ext

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Blue | The system this document describes |
| Grey | External system |

<!-- After every diagram, a few sentences saying what it shows and what to notice. Draw the rest of
     the diagrams with python-dev-toolkit:architecture-diagrams, from the architecture brief's diagram plan. -->

## 2. Where things live

<!-- The codemap: answers "where is the thing that does X?" and "what does this thing do?".
     Coarse-grained: modules and folders, not every file. -->

| Path | What it is | Layer |
|---|---|---|
| {{src/yourpkg/__init__.py}} | <purpose> | <layer> |

## 3. Building blocks and their boundaries

<!-- The parts inside the system and the rules between them: what may call or import what, and
     what must never. Each arrow says what it does, in the direction it points. -->

## 4. Key flows

<!-- Two to four scenarios that matter most, as sequence diagrams, each followed by prose that walks
     the steps with code references at the lines where the decisions happen. -->

## 5. <First major part>

<!-- One section per major part: what it is responsible for, how it works step by step, why it is
     built that way, and where to look. Copy this section for each part and renumber. -->

## 6. Data and state

<!-- The main types and what owns them, where state lives (memory, disk, database, cache), and its
     lifecycle (a stateDiagram-v2 or erDiagram where it helps). -->

## 7. Cross-cutting concerns

<!-- Configuration, errors, logging and tracing, concurrency, security, performance: the approach
     that every part shares, once, with references to where it is set up. -->

## 8. Invariants and rules the code doesn't show

<!-- Rules a reader can't infer from one file, above all absences ("the domain layer imports nothing
     from the web layer", "no request handler opens its own HTTP client"). Say how each is enforced,
     or that it isn't. -->

## 9. Decisions and trade-offs

<!-- Why the design is this way: each significant choice, what was rejected and why. Link to ADRs in
     docs/decisions/ where they exist. Any options end with a recommendation and its reason. -->

## 10. Extending the system

<!-- How to add the common things (an endpoint, an adapter, a command), as short procedures that
     name the files to touch. -->

## 11. Known limits and sharp edges

<!-- What surprised you while reading the code, with options and a recommendation for each. -->

## 12. Quick index for agents

| If you need to... | Start at |
|---|---|
| <task> | {{src/yourpkg/__init__.py}} |

## 13. Keeping this document accurate

This file is generated; edit `<name>.src.md` next to it and rebuild:

```bash
python3 docs/build_architecture.py          # rebuild every docs/*.src.md
python3 docs/build_architecture.py --check  # what CI runs
```

A code reference is written in the source as `\{{path|text on the line}}`, or `\{{path|text|n}}` for the n-th line that contains the text, or `\{{path}}` for the whole file. The build stops, listing every problem, when a file is gone, a piece of text is no longer found or matches more than one line, a link in the contents points to no heading, or a section is missing from the contents.

When you change <the parts this document covers>, keep these in step: <the README, a schema, a diagram source>.
