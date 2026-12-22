---
name: plain-prose-pass
description: Use when editing or de-slopping a blog post or project page for the Astro site, and as step 5 of writing-tech-posts. For other prose (READMEs, docs, PR text) the unslop skill handles it. Edits against a catalog of AI writing tells while leaving quotes, names, numbers, versions, claims and the author's conclusions exactly as written, then lists every change so each one can be undone.
argument-hint: <file to edit>
---

# plain-prose-pass

An editing pass that makes prose read as if a person wrote it, without changing what it says. It works on any prose; for blog posts it is step 5 of `writing-tech-posts`.

## 1. The protect list: never change these

Before changing a sentence, check it against this list. Anything here stays exactly as written, character for character, even when it contains a tell:

- **Quotes**, and any text inside quotation marks or block quotes.
- **Names**: people, products, projects, packages, commands, files, functions.
- **Numbers and versions**: amounts, timings, counts, percentages, dates, version numbers.
- **Claims and conclusions**: what the author says is true, what they decided and why, and their opinion. Make a claim plainer; never stronger, weaker or different.
- **Code**: fenced blocks, inline code, commands and their output.
- **Links**: targets stay the same, and link text keeps naming the same thing.
- **The project brief's facts** (the first paragraphs of a project post): what it is, the problem, who has it, what was built, where it stands. Plainer words are fine; the facts stay.
- **Frontmatter**, except the `description` or `summary` line, which may be edited like prose.

If a fix would need any of these to change, leave the sentence and say why in the report (section 4).

## 2. How to edit

1. Read the whole piece once before changing anything, so you know its point and its voice.
2. Read the catalog: [`reference/tells.md`](reference/tells.md). Work through it in order: words, sentence shapes, paragraph and post shapes, punctuation and formatting.
3. Change a sentence only when the plain version says the same thing at least as well. A tell is a reason to look, not a rule to apply blindly.
4. Keep the author's voice: their person (I or we), their tense, their jokes, their sentence length where it's deliberate. Don't swap one house style for another.
5. **Invented specifics are not a style fix.** If you find a number, benchmark, user count or quote that nothing in the repo or the conversation backs up, don't reword it: flag it in the report and ask the author for the real figure.
6. Don't add content: no new examples, claims, headings or sections. Cutting is allowed; padding isn't.
7. Edit the file in place with small edits, so the diff shows each change.

A worked example. Before, lines 12 to 14 of a post:

> In conclusion, code-health serves as a safety net for every pull request. It flagged 3 declines in our first week, and the team fixed all of them. The tool is incredibly robust.

After:

> code-health is a safety net for every pull request. It flagged 3 declines in our first week, and the team fixed all of them. The tool is robust.

```text
plain-prose-pass: posts/code-health-first-week.md
Changed (3):
- line 12: cut "In conclusion," (meta-commentary)
- line 12: "serves as a safety net" -> "is a safety net" (copula dodge)
- line 14: cut "incredibly" (empty intensifier)
Left as is (1):
- line 13: "3 declines" is a number; it stays as written
Needs the author:
- line 14: "robust" is the author's claim with nothing behind it; what does it survive?
```

## 3. Defaults

- Aim to cut, not rewrite. A good pass usually removes 5 to 15 percent of the words and changes few sentences outright.
- Leave the first two or three paragraphs of a project post plain and jargon-free. If the pass would add a term there, don't.
- When unsure whether a phrase is a tell or the author's real voice, leave it and list it under "left as is".

## 4. Report

After editing, reply with a short report, not the whole text:

```text
plain-prose-pass: <file>
Changed (N):
- line 12: "serves as a buffer" -> "is a buffer" (copula dodge)
- line 30: cut "In conclusion," (meta-commentary)
Left as is (M):
- line 44: "robust" is inside a quote from the library's docs
Needs the author:
- line 51: "3x faster" has no benchmark in the repo; what was measured?
```

Each change names its catalog entry, so the author can undo any one of them. If nothing needed changing, say so in one line.

## Dos and don'ts

- ✅ Check every change against the protect list before making it.
- ✅ Keep the author's person, tense and deliberate rhythm.
- ✅ Flag unsupported numbers and quotes for the author.
- ✅ Report every change with its line and catalog entry.
- ❌ Don't change quotes, names, numbers, versions, code, links or conclusions.
- ❌ Don't add claims, examples or sections.
- ❌ Don't rewrite a whole paragraph when cutting one phrase fixes it.
- ❌ Don't add jargon to the opening of a project post.
