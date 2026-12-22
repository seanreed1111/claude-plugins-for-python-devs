# dev-blog

A Claude Code plugin for writing a software blog that works for two readers at once: developers, who want depth and real code, and hiring managers or recruiters, who need to understand from the first few paragraphs what each project is and what problem it solves. It drafts posts from real repository evidence, edits out AI-sounding phrasing, tests each post from both readers' seats, and checks every post on save.

It is built for an [Astro](https://astro.build/) site with posts in `src/content/` (tested against the layout of an Astro 7.5.1 site), and knows nothing else about any one site: it reads the blog repo's `CLAUDE.md` and `src/content.config.ts` for paths and frontmatter. It is one of three plugins in the `seanreed1111` marketplace; the [repository README](../../README.md) covers all three.

## Contents

- [Install](#install)
- [What you get](#what-you-get)
- [How the pieces fit](#how-the-pieces-fit)
- [Writing a post](#writing-a-post)
- [The project brief](#the-project-brief)
- [The save hook](#the-save-hook)
  - [What it checks](#what-it-checks)
  - [Turn it off in one repo](#turn-it-off-in-one-repo)
  - [Run it from a shell or CI](#run-it-from-a-shell-or-ci)
- [Evaluations](#evaluations)
- [Known limits](#known-limits)
- [Working on it](#working-on-it)
- [Dos and don'ts](#dos-and-donts)
- [Sources](#sources)

## Install

In a Claude Code session:

```text
/plugin marketplace add seanreed1111/claude-plugins-for-python-devs
/plugin install dev-blog@seanreed1111
```

Or from a shell:

```bash
claude plugin marketplace add seanreed1111/claude-plugins-for-python-devs
claude plugin install dev-blog@seanreed1111
```

If you added the marketplace before this plugin existed, run `claude plugin marketplace update seanreed1111` first. The hook needs `python3` (3.11 or newer) on `PATH` and nothing else. Like the other plugins here, it pins no version: each install tracks the latest commit on `main`.

## What you get

| Part | Name | What it does |
|---|---|---|
| Skill | `/dev-blog:writing-tech-posts` | Intake (thesis, reader, post type), the project brief and an outline for your approval, evidence from the repo with commit-pinned links, the draft, the checks, and a hand-off as a draft on a branch |
| Skill | `/dev-blog:plain-prose-pass` | An editing pass against a catalog of AI writing tells, with a protect list: quotes, names, numbers, versions, claims and conclusions stay exactly as written. Reports every change |
| Subagent | `blog-reader` | A read-only, fresh-context reader test from two seats: a hiring manager reading only the opening, and a developer reading the whole post. Returns findings with line numbers; never edits |
| Hook | `PostToolUse` on `Edit` and `Write` | [`scripts/check_post.py`](scripts/check_post.py) checks a post's frontmatter, opening, code fences and internal links each time Claude saves it, and flags tell phrases |

Files:

```text
plugins/dev-blog/
  .claude-plugin/plugin.json
  skills/
    writing-tech-posts/SKILL.md
    writing-tech-posts/reference/post-types.md     # the five post types and their shapes
    writing-tech-posts/reference/project-brief.md  # the opening structure, with a good and a bad example
    writing-tech-posts/reference/diagrams.md       # the diagram readability checklist (kept in step with python-dev-toolkit's)
    plain-prose-pass/SKILL.md
    plain-prose-pass/reference/tells.md            # the tell catalog; its last section feeds the hook
  agents/blog-reader.md
  hooks/hooks.json
  scripts/check_post.py                            # standard library only
  evals/evals.json                                 # three evaluation prompts
```

## How the pieces fit

Scripted checks live in the hook, judgment lives in the subagent, and the tell catalog lives in one file that both the editing skill and the hook read.

```mermaid
flowchart TB
    accTitle: How dev-blog turns a request into a checked post
    accDescr: The six steps from the author's request to a pull request, with the save hook and the reader subagent sending a draft back when it fails a check.

    A[Author asks for a post] --> W[writing-tech-posts]
    W -->|1. intake| Q[Thesis, reader, post type]
    Q -->|2. brief and outline| OK{Author approves?}
    OK -->|changes| Q
    OK -->|yes| E[3. Evidence: code, git log, real output, versions]
    E --> D[4. Draft with draft: true]
    D -.->|every save| H[check_post.py hook]
    H -.->|problems: exit 2| D
    D --> P[5a. plain-prose-pass]
    P --> B[5b. site build validates frontmatter]
    B --> R[5c. blog-reader subagent]
    R -->|fails| D
    R -->|passes| PR[6. Branch, then a PR when the author asks]
    T[(tells.md)] --> P
    T --> H
```

Each layer holds one kind of thing, so nothing is written twice:

| Where | Holds | Examples |
|---|---|---|
| Your instructions for the blog (a Claude channel or project) | Who the blog is for and your rules for it | Project brief on every project post, PR-only publishing, versions cited |
| The blog repo's `CLAUDE.md` | Facts about the site's code | `src/content/blog/`, frontmatter fields, `npm run build` |
| This plugin | How to write and check any technical post | Intake questions, tell catalog, reader test, `check_post.py` |

## Writing a post

Ask Claude for a post, or run `/dev-blog:writing-tech-posts <topic or repo>`. The skill:

1. **Intake.** Asks, one at a time with a best guess, for the one-sentence thesis, the reader, the post type (explanation, how-to, tutorial, build log or postmortem; see [`post-types.md`](skills/writing-tech-posts/reference/post-types.md)) and the repo it's about.
2. **Brief and outline.** Writes the opening (for a project post, the project brief) and a section outline, then stops for your approval.
3. **Evidence.** Reads the code, `git log` and docs; links code at a full commit SHA (`/blob/<sha>/path#L10-L24`); runs the commands it will show; records every package's version. What it can't find becomes a question, never a guess.
4. **Draft.** Saves the post with `draft: true`. Each section leads with its artifact, snippets stay under 20 lines, every fence names a language, tutorials and how-tos end with dos and don'ts, and the default length is 600 to 1,200 words.
5. **Check.** Runs `plain-prose-pass`, then the site's build, then the `blog-reader` subagent, fixing what each finds.
6. **Hand off.** Commits on a branch. Pushing and opening a PR happen when you ask; it never merges or pushes to `main`.

The same skill writes project pages (`src/content/projects/`), where the brief's first sentence becomes the `summary` field.

## The project brief

Every project post and project page opens with two or three short paragraphs, before any code, command, heading or acronym, that answer four questions in plain words: what it is, what problem it solves and for whom, what you built or decided (with the one most interesting technical choice), and where it stands, with links. The skill drafts it first and gets your approval, the hook rejects a heading, fence or table before the first 120 words, and the `blog-reader` subagent tries to restate all four answers from the opening alone. [`project-brief.md`](skills/writing-tech-posts/reference/project-brief.md) has a good and a bad example.

## The save hook

`check_post.py hook` runs after every `Edit` or `Write`. It acts only on a `.md` or `.mdx` file inside a `src/content/` folder and returns at once for anything else, so it costs nothing in other repos. Problems go back to Claude with exit code 2 and get fixed in the same turn; tell phrases go back as context that never blocks.

### What it checks

| Check | Result |
|---|---|
| Frontmatter starts the file, closes, and has `key: value` lines | Problem |
| A `title`, and a `description` (posts) or `summary` (projects) | Problem |
| No heading, code fence or table before the first 120 words of prose (HTML comments and MDX `import` lines don't count) | Problem |
| Every code fence names a language and closes | Problem |
| Root-relative links to `/blog/<slug>` and `/projects/<slug>` name a `.md`, `.mdx` or `index` file in `src/content/` | Problem |
| `/images/...` paths in links, images, `<img src>` and the `image` field name a file in `public/` | Problem |
| Phrases from the last section of [`tells.md`](skills/plain-prose-pass/reference/tells.md), outside code | Warning, at most 15 |

The full frontmatter schema stays with `astro build`, which validates every collection against `src/content.config.ts`, so the hook never copies the schema. It doesn't require `draft`: the blog's schema defaults it, and a published post may leave it out.

### Turn it off in one repo

Set `DEV_BLOG_SKIPS_HOOKS` to `true` in the repo's `.claude/settings.json` (or `.claude/settings.local.json`, or the environment):

```json
{
  "env": { "DEV_BLOG_SKIPS_HOOKS": "true" }
}
```

Unset or `false`, the hook runs; any other value also runs it. The name says what `true` does, and `false` is the safe default.

### Run it from a shell or CI

```bash
python3 check_post.py check src/content/blog/*.md src/content/projects/*.md
```

It prints `path:line: error: ...` and `path:line: warning: ...` lines and exits 1 when any file has a problem (warnings alone exit 0). Pass `--site-root DIR` for a file outside `src/content/`. A blog's CI can fetch the script from this repo at a pinned commit SHA, the way other repos pin code-health's action. That job isn't set up in the blog repo yet.

## Evaluations

[`evals/evals.json`](evals/evals.json) holds three prompts with what a good run does: a project deep dive, a how-to, and a reader test of a project page whose opening starts with a heading. They are meant to be run by hand in a Claude Code session with the plugin installed, in a clone of the blog. They haven't been run yet.

## Known limits

- **Not yet run in a live Claude Code session.** The hook's script is tested here by piping hook JSON into it, the same way Claude Code calls it; the skills, the subagent and the hook wiring haven't been tried in a real session.
- The hook's frontmatter reader is a small line parser, not a YAML parser: it checks the top-level shape and leaves full validation to `astro build`.
- Links are checked only for `/blog/`, `/projects/` and `/images/`. Other site pages (`/about/`) and outside links aren't, so a link checker such as lychee in the blog's CI is still worth having.
- The opening check applies to every post, not just project posts: any post should open with plain prose, and a short post with no headings passes.

## Working on it

```bash
python3 -m unittest tests.test_dev_blog_check_post -v   # from the repository root
echo '{"tool_input":{"file_path":"/path/to/site/src/content/blog/x.md"}}' | python3 plugins/dev-blog/scripts/check_post.py hook
claude --plugin-dir plugins/dev-blog                     # try your local copy for one session
```

The tests run in CI's `hooks` job with the rest of `tests/`, and ruff lints the script. To add a tell phrase the hook flags, add a `- phrase: plain alternative` line between the markers at the end of `tells.md`; the skill and the hook both read it.

## Dos and don'ts

- ✅ Open every project post with the plain-language project brief and approve it before drafting.
- ✅ Keep the frontmatter schema in the blog repo and let `astro build` validate it.
- ✅ Keep the tell catalog in one file; add hook phrases there, not in the script.
- ✅ Link code at a pinned commit and cite the version of every package and tool.
- ✅ Publish only by merging a pull request.
- ❌ Don't put code, commands, headings or acronyms in a project post's first 120 words.
- ❌ Don't invent metrics, results or quotes to fill a section.
- ❌ Don't turn the hook off globally to get past one post; fix the post, or set `DEV_BLOG_SKIPS_HOOKS` in that repo only.
- ❌ Don't add a model-based `Stop` hook: the reader test runs at step 5 instead.

## Sources

The skills restate these in their own words:

- [Technical Writing One](https://developers.google.com/tech-writing/one/summary), Google: one idea per sentence, active voice, open with scope, audience and key points.
- [Diátaxis](https://www.diataxis.fr/start-here/): tutorials, how-to guides, reference and explanation as separate kinds of writing.
- [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), Anthropic.
- [Hooks reference](https://code.claude.com/docs/en/hooks.md), Claude Code: PostToolUse exit code 2 and `additionalContext`.
- Published skills whose ideas this plugin borrows (none of their text): samber's technical-article-writer, richtabor's technical-writing, jbaruch's blog-writer, AgriciDaniel's claude-blog, affaan-m's article-writing, blader's humanizer, 3pointross's avoid-ai-writing, stephenturner's deslop and Anthropic's doc-coauthoring.
