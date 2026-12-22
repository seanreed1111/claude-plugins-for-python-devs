# Post types

Five kinds of post, each for a different reader need. The first four follow the Diátaxis framework's split between learning, doing, looking up and understanding (described here in this plugin's own words); a build log and a postmortem are explanations with a fixed shape. Reference material (API docs, option tables) belongs in a repo's docs, not on a blog.

Pick one type at intake and keep the post inside it. When a draft starts teaching step by step in the middle of an explanation, or arguing in the middle of a how-to, move that part to its own post or cut it.

| Type | The reader wants | Shape | Ends with |
|---|---|---|---|
| Explanation | to understand why something works the way it does, or why a choice was made | Context, the idea, the evidence, the trade-offs, what it means | What changed, or what would change the decision |
| How-to | to get one real task done, and already knows the basics | Goal, prerequisites with versions, numbered steps, how to check it worked | Dos and don'ts |
| Tutorial | to learn something new by doing it, start to finish | What they'll build, setup with versions, small steps that each work, a finished result | Dos and don'ts, and where to go next |
| Build log | to see how a project was built and what was learned | The project brief, then the build in the order it happened, each stage with its artifact | Where it stands and what's next |
| Postmortem | to learn from a failure without blame | Summary, impact, timeline, cause, what fixed it, what changes | Action items with owners |

## Explanation

Most project deep dives and design-decision posts. Lead with the decision or the idea, then the evidence for it (code, measurements the repo actually holds, commit history). Name the alternatives that were considered and why they lost. No numbered steps: if the reader needs to do something, link a how-to.

## How-to

For a reader who has a goal and some background: "Run code-health in GitHub Actions", "Turn a two-value env var into a boolean". Start with what they'll have at the end and what they need first (with versions). One action per numbered step, each with a command or snippet and what they should see. Finish with how to check it worked, then dos and don'ts about current practice.

## Tutorial

For a reader new to the topic who learns by doing. Every step must work as written on a clean machine; run them yourself before publishing. Explain the why in plain words as you go; it is a deep dive in simple language, not a quick recipe. The shape:

- One running example from start to finish.
- Each section says first, in plain words, what it will do, then does it.
- Start from the simplest working version and show its flow in a diagram, then add one step at a time, with an updated diagram after each step. Every diagram meets the checklist in `reference/diagrams.md`.
- Write so a seasoned Python developer who is new to the topic understands exactly what is going on, using current best practice and citing the version of every package.
- A dos and don'ts section, with ✅ for each do and ❌ for each don't.

Finish with the complete result and one or two next steps.

## Build log

A project post told in the order it happened. It opens with the project brief like any project post, then walks through stages: the first version, what broke or surprised you, what you changed and why. Each stage leads with its artifact (a commit, a diff, a screenshot, an output). The heuristic that makes these worth reading: write about what you struggled with, not what you already mastered.

## Postmortem

A blameless write-up of something that failed. If the python-dev-toolkit plugin is installed, its `postmortem-writing` skill has the full method; use it for the body and keep this skill's intake, evidence and check steps. On a public blog, leave out anything private to an employer or client.
