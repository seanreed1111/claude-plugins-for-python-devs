# project-name

One plain sentence: what the project does and who it is for.

## Why this exists

One or two short paragraphs on the problem it solves, written so someone who doesn't write code can follow them. Say who has the problem, what it costs them today, and what this project changes. No hype: every claim here must match what the code does now.

## Tech stack at a glance

| Technology | Version | Why it's here |
| --- | --- | --- |
| Python | 3.x | a few words on why |
| uv | x.y.z | environments, dependencies and the lockfile in one tool |
| pydantic-settings | x.y.z | one typed place for configuration and CLI flags |
| ... | ... | ... |

Take each version from `uv.lock` or `pyproject.toml`, not from memory.

## How it works

A short explanation of the main pieces and how a request or a run flows through them. A diagram is optional; draw it with the `architecture-diagrams` skill from its four-line short form (reader, question, elements, boundaries):

```mermaid
flowchart TB
    accTitle: How a run of project-name works
    accDescr: The input project-name reads, the core logic, and the output it writes.

    input["Input<br/>[File: CSV]<br/>What the user supplies"]
    subgraph app["System: project-name"]
        core["Core logic<br/>[Python package]<br/>What it decides"]
    end
    output["Output<br/>[File: JSON]<br/>What the user gets"]

    input -->|"Read by"| core
    core -->|"Writes"| output
```

One to three sentences on what the diagram shows and what to notice.

Label anything still in progress as in progress.

## Setup

```bash
uv sync
```

## Usage

```bash
uv run project-name --help
```

## Testing and CI

```bash
uv run pytest
uv run ruff check . && uv run ty check
```

Say what CI runs on each push and pull request.

## License

Name the project's license and link its file, for example: MIT. See [LICENSE](LICENSE).
