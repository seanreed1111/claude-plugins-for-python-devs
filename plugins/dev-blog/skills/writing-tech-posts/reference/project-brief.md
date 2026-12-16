# The project brief

Every project post and project page opens with a project brief: two or three short paragraphs, before any code, command, heading or acronym, that a hiring manager or recruiter can read in 30 seconds and come away knowing what the project is and why it exists. Developers read it too, so it must also be accurate.

The idea comes from a basic rule of technical writing: open a document by stating its scope, its audience and its key points. The brief does that for one project.

## Structure

Answer these four, in this order, in plain words:

1. **What it is**, in one sentence a non-engineer can repeat. Name the kind of thing ("a simulated corporate lender", "a command-line tool", "a plugin for Claude Code"), not the stack.
2. **The problem it solves and who has that problem.** A real situation, not "developers need better tools".
3. **What you built or decided**, including the one most interesting technical choice, explained by what it does rather than by its name.
4. **Where it stands**: live demo, repo, status (prototype, in use, finished), with links.

Rules:

- No code, commands, headings, tables or unexplained acronyms. A tool name is fine if the sentence says what it does ("Streamlit, a Python library for data dashboards").
- Aim for 120 to 200 words in total. The plugin's hook rejects a heading, code fence or table before the first 120 words of prose, so a brief shorter than that runs into the next section; lengthen it with substance (the problem, the status), not padding.
- The first sentence doubles as the project page's `summary` field.
- Every fact comes from the repo or the author. Never invent users, adoption, performance numbers or outcomes.
- After the brief, write for developers: depth, code, trade-offs.

## A good brief

> The Credit Desk Simulator is a practice version of a bank's corporate lending desk: it reads a stream of business news and decides, for each story, whether it makes the bank's loans safer or riskier, and explains why.
>
> Lenders and shareholders often read the same news differently. A big share buyback can please shareholders while leaving a lender worse off, because the company now has less cash to repay its debt. Simple tools that just score whether a headline sounds positive get it wrong in exactly these cases.
>
> I built the simulator in Python with three interchangeable analysts: a simple keyword scorer, a rule-based stand-in that needs no AI account, and an AI analyst that works in three stages (find the affected borrowers, assess each one, then combine the results by loan size). Every story is simulated and comes with a hidden correct answer, so each analyst can be scored. The code is [on GitHub](https://github.com/seanreed1111/credit-risk-simulator) and runs locally with no API key; a hosted demo is next.

Why it works: a recruiter can restate the project, the problem, what was built and its status after one read, and an engineer learns the interesting design choice (scorable, swappable analysts) without any jargon.

## A bad brief

> ## Overview
>
> credsim is a LangGraph-based multi-agent pipeline leveraging LLMs for sentiment classification of synthetic news against a portfolio of facilities, exposing a Streamlit UI and a `uv run credsim` CLI.

Why it fails: it opens with a heading; "LangGraph", "multi-agent", "LLMs", "facilities" and "CLI" are unexplained; it names the stack instead of the problem; nobody outside the field learns who would use it or why; and there's no status.
