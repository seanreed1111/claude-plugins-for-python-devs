---
name: writing-tech-posts
description: Use when asked to write, draft, plan or outline a software blog post, a project write-up or a portfolio project page, above all for an Astro site with posts in src/content/. Agrees a one-sentence thesis, reader and post type first, writes a plain-language project brief that a hiring manager can follow before any developer depth, drafts from real repo evidence with commit-pinned links and cited versions, runs the plain-prose and reader checks, and saves the post as a draft on a branch.
argument-hint: <topic or repo> [post type]
---

# writing-tech-posts

Write a technical post that a software developer finds worth reading and that a hiring manager or recruiter understands from its first few paragraphs. The work follows six steps, with one stop for the author's approval after step 2.

Copy this checklist into your notes and tick it as you go:

```text
- [ ] 1. Intake: thesis, reader, post type, subject repo
- [ ] 2. Brief and outline (author approves before drafting)
- [ ] 3. Evidence from the repo
- [ ] 4. Draft
- [ ] 5. Check: plain-prose-pass, site build, blog-reader
- [ ] 6. Hand off: draft on a branch
```

## 0. Read the blog repo first

The plugin knows nothing about any one site. Before step 1, learn the blog's own rules, in this order:

1. The blog repo's `CLAUDE.md`, and any instructions the user gave for the blog. They win over this skill wherever they differ.
2. If they don't say where posts live or what frontmatter they take: `src/content.config.ts` (the collections and their schemas), then one existing file in the same collection, to match its frontmatter style.
3. The blog's README, for how to build and preview it (usually `npm run build`).

Write frontmatter that the collection's schema accepts. The plugin's hook checks only a few fields; the site's build validates the rest, so step 5 runs it.

## 1. Intake

Ask one question at a time, each with your best guess, so the author can answer with a word. Look in the repo and the conversation first and skip any question they already answer.

1. **Thesis:** the post's point in one sentence. "Not a topic, a claim": "A keyword baseline is wrong exactly where lenders and shareholders disagree", not "About my credit simulator".
2. **Reader:** software developers by default, and for a project post, also hiring managers and recruiters reading the opening.
3. **Post type:** explanation, how-to, tutorial, build log or postmortem. See [`reference/post-types.md`](reference/post-types.md) for what each one is for and its shape. Pick one and keep the post from drifting into another.
4. **Subject:** the repo, project or change the post is about, and whether it has a live demo.

A good subject is something the author struggled with, not something they already mastered: the struggle is what other developers search for.

## 2. Brief and outline

Write these two things and show them to the author before drafting anything else:

1. **The opening.** For a project post or project page, this is the plain-language **project brief**: two or three short paragraphs, before any code, command or acronym, that say what the project is, what problem it solves and for whom, what was built or decided (with the one most interesting technical choice), and where it stands, with links. [`reference/project-brief.md`](reference/project-brief.md) has the structure and a good and a bad example. For any other post, the opening still states the scope, the reader and the key point in plain sentences.
2. **The outline:** section headings in sentence case, each with one line on what it shows.

Stop and wait for the author's approval or changes. Don't draft until they've approved both.

## 3. Evidence

Every fact in the post comes from something you read: the code, `git log`, the repo's docs, a command you ran, or a page you opened. Collect it before drafting:

- **Code to show:** read the files the outline needs and note the lines. Link them at a pinned commit, never a branch, so the link keeps pointing at the code you describe: `https://github.com/<owner>/<repo>/blob/<full sha>/<path>#L10-L24`. Get the SHA with `git rev-parse HEAD` in the subject repo, and check that commit is on GitHub (`git branch -r --contains <sha>`); if it isn't, ask the author to push it or use a commit that is.
- **History:** `git log --oneline` for the order things happened and the reasons in commit messages.
- **Real output:** run the commands you'll show and keep their actual output. Trim it, and say when you did.
- **Versions:** the version of every package and tool the post names, from the lock file or the tool itself (`uv.lock`, `package.json`, `--version`).

Anything you can't find becomes a question for the author, never a guess. **Never invent a result, benchmark, metric, user count or quote** because a post type seems to expect one. A post with no numbers is fine; a post with made-up numbers is not.

## 4. Draft

Write the post in the blog's collection folder, as the file name the blog uses for its URL (for example `src/content/blog/<slug>.md`), with the blog's frontmatter and `draft: true` (or the blog's own draft marker).

- **Opening first.** Use the approved brief as written. No heading, code fence or table before it ends; the hook rejects one in the first 120 words.
- **Lead each section with the artifact,** then explain it: the code, the output, the diagram or the number, then what it shows and why it matters. Every Mermaid diagram meets the checklist in `reference/diagrams.md`: one question per diagram, `flowchart TB`, at most 15 nodes, `accTitle` and `accDescr`, and prose after it.
- **Snippets under 20 lines.** Link to the full file at the pinned commit for the rest. Every code fence names its language (```` ```python ````, ```` ```bash ````, ```` ```text ```` for output).
- **Versions cited** the first time each package or tool appears: "FastAPI 0.167.0", "Astro 7.5.1".
- **Tutorials and how-tos end with a dos and don'ts section**, with ✅ for each do and ❌ for each don't, about current practice.
- **One idea per sentence, active voice, terms defined once and used the same way after.** Each paragraph's first sentence states its point.
- **Short by default:** 600 to 1,200 words. Go longer only when the outline needs it, and say so to the author.
- **Links inside the site** use root-relative paths (`/blog/<slug>/`, `/projects/<slug>/`) and images live under `public/images/`; the hook checks that each one names a file that exists.
- For a project page (for example `src/content/projects/<slug>.md`), the brief's first sentence also becomes the `summary` field.

## 5. Check

Run these in order and fix what each finds before the next:

1. **`plain-prose-pass`** on the file (this plugin's editing skill). Read its report; answer anything it flags for the author.
2. **The site's build** (`npm run build`, or what the blog's README says). It validates the frontmatter against the collection schema. Fix any error it reports for this file.
3. **The `blog-reader` subagent** on the file, with nothing else in its prompt but the path and the post type, so it reads as a stranger would. It reports from two seats: a hiring manager reading only the opening, and a developer reading the whole post. Fix every "fails" finding; weigh the rest with the author.

The plugin's hook has also checked the file on every save; its problems must already be fixed.

## 6. Hand off

1. Keep `draft: true`.
2. Commit the post (and any images) on a new branch named for the post, such as `post/<slug>`.
3. Pushing and opening a pull request reach GitHub, so do them when the author asks. Never merge, and never push to the blog's main branch: the author's merge is what publishes.
4. Tell the author, in a few lines: the thesis, the post type, the word count, what `blog-reader` said about the opening, and any question still open.

## Dos and don'ts

- ✅ Agree the thesis, reader and post type before drafting.
- ✅ Open every project post with the plain-language project brief, and get it approved first.
- ✅ Take every fact from the repo, a command's output or a page actually read, and link code at a pinned commit.
- ✅ Cite the version of every package and tool the post names.
- ✅ End tutorials and how-tos with dos and don'ts.
- ✅ Save as a draft on a branch; let the author's merge publish.
- ❌ Don't put code, commands, acronyms or headings in the opening of a project post.
- ❌ Don't invent results, metrics, benchmarks or quotes.
- ❌ Don't link code at a branch name; branches move.
- ❌ Don't let a post drift between types, such as a tutorial that turns into an essay halfway.
- ❌ Don't merge or push to main.
