---
name: unslop
description: Use when asked to "unslop", "deslop", "humanize", "tighten", make prose "plain English" or "cut the fluff", or when text "sounds like AI". Removes generic, padded, AI-sounding patterns from prose while keeping every fact. Also use it on your own initiative, before you hand over or save prose that other people will read, such as a README, doc, tutorial, PR description, commit message, release note, issue, email or UI copy. Skip it for code, logs, quoted text, legal or medical wording, non-English text, and blog posts or project pages when the dev-blog plugin is installed (plain-prose-pass handles those).
---

# Unslop

"Slop" is fluent, generic, padded text produced in bulk by an LLM. To unslop is to edit it until each sentence says something specific, in plain words, with every fact intact. Stripping the usual phrases is half the job. Text with the tells removed and nothing behind them is still slop.

Full pattern lists with examples are in [references/patterns.md](references/patterns.md). Read it when you edit or audit a text longer than a few lines.

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the whole text and note each paragraph's point (Procedure, step 1).
2. Scan with `references/patterns.md`: phrases, structure, plain speech (Procedure, step 2).
3. Decide for each hit: fix, leave or flag (Procedure, step 3; The contract).
4. Rewrite the hits with a concrete noun and a plain verb (Procedure, step 4).
5. Run the preservation check (Preservation check).
6. Self-audit once and stop (Procedure, step 6).
7. Report in the shape the mode asks for (Modes).

**Done when:** the preservation check passes and the report matches the mode.

## Run it yourself, without being asked

Apply this skill on your own before you deliver prose that a person other than the user's current chat will read:

- files you create or edit: README, docs, tutorials, ADRs, changelogs, release notes
- text you send out: PR descriptions, commit messages, issue and review comments, emails, Slack messages
- user-facing strings: error messages, CLI help, UI copy

For a commit message or a text under five lines, check only the patterns marked H in `references/patterns.md`.

Do it as a silent pass: write the draft, run the checks below on it, fix what they find, then deliver. Do not announce it, and do not ask permission. Mention it only in one short line if you changed something the user might want to review ("cut two unsupported claims in the intro").

Do not run it on:

- code, config, logs, command output, stack traces, test data
- quotes, blockquotes, code fences, and examples that teach bad writing (leave them untouched)
- legal, medical, safety and scientific wording, where hedges, negations and scope words carry meaning ("never store secrets", "may cause drowsiness", "does not establish causation")
- non-English text
- blog posts and project pages when the `dev-blog` plugin is installed: use its `plain-prose-pass` skill
- short chat replies to the user in this session; just write them plainly
- text that is already plain. Making no change is a correct result. If you cannot name a concrete defect, leave the sentence alone.

If the user gave you their own wording or style rules for a piece, those win over everything here.

## The contract

1. **Facts are fixed.** Numbers, names, dates, versions, units, paths, line numbers, flags, links, code and quotes survive unchanged. `$47.3M` does not become `$47.3 billion`, and `150 km` does not become `150 miles`.
2. **No new claims.** Do not add a fact, consequence or example the source lacks. If a sentence is vague because the fact is missing, flag it: `[needs a fact: what does "faster" mean here?]`.
3. **Edit, do not rewrite.** Change the smallest span that fixes a defect. Keep the author's meaning, order and register. A README stays a README.
4. **Do no harm.** A pattern is a flag, not a verdict. Em dashes, a list of three, or "landscape" in a real geography text prove nothing alone. Fix a sentence only when it is worse for the pattern.
5. **Cut what carries no meaning.** If deleting a sentence changes nothing the reader needs, delete it.

A worked example in rewrite mode, with one fix, one thing left alone and one flag:

> Before: It is worth noting that the new cache cuts p95 latency from 180 ms to 40 ms. We tested three workloads: reads, writes and mixed. The rollout will be seamless.
>
> After: The new cache cuts p95 latency from 180 ms to 40 ms. We tested three workloads: reads, writes and mixed. The rollout will be seamless [needs a fact: what makes it seamless, for example no downtime?].

Changes: cut "It is worth noting that" (significance inflation, hard); left the list of three, because there really are three workloads (rule of three, soft); flagged "seamless", which states no fact.

## Procedure

1. Read the whole text. Write the point of each paragraph in a few words. A paragraph with no point is cut or flagged.
2. Scan with [references/patterns.md](references/patterns.md): phrases, then structure, then plain-speech rules.
3. For each hit, read the sentence in context and decide: fix, leave (literal or domain use), or flag (needs a fact from the author).
4. Rewrite the hits with a concrete noun and a plain verb. Do not swap one cliché for another.
5. Run the preservation check below.
6. Self-audit once: "what still reads as machine-written?" Fix it and stop. Do not polish in loops.
7. Report in the shape the mode asks for.

## Preservation check

Compare the original and the edit before delivering. All of these must hold:

- every number, date, version, name, path, flag and link in the original is in the edit, unchanged
- every negation and scope word ("not", "never", "only", "at least", "and/or") is still there
- nothing was added that the original did not say
- quotes and code fences are byte-identical

For files, `diff` the two versions, or run `git diff` on the file, and read the whole diff. For numbers, a quick mechanical check:

```bash
diff <(grep -oE '[0-9][0-9.,:%$/-]*' original.md | sort) <(grep -oE '[0-9][0-9.,:%$/-]*' edited.md | sort)
```

Any line that differs needs an explanation or a fix.

## Modes

Pick from the request. With no clear signal, use **rewrite** for text you wrote, and **flag** for text the user wrote and did not ask you to change.

| Mode | Triggers | Output |
| --- | --- | --- |
| rewrite | "unslop this", "tighten", "make it plain" | The edited text, then a short list of what changed. |
| flag | "check", "review", "does this sound like AI", "audit" | No edits. A list of issues: the quoted span, the pattern, `hard` or `soft`, and a suggested fix. End with a verdict: confirmed defects vs judgment calls. |
| suggest | "propose edits", "let me accept or reject" | Each edit as span, replacement, severity, reason. Change nothing in the file. |
| voice | the user gives samples of their own writing | Read the samples first. Match sentence length, contractions, punctuation and how they open paragraphs. Do not invent a voice without samples. |

Severity: **hard** means always a defect (chatbot residue, "pivotal moment", 2 or more em dashes in a paragraph). **soft** means a default-register guard that the author's real voice may override.

Register: default to short, direct and plain, which suits technical writing and docs. Use a warmer tone only for emails, posts and similar when the user or the surrounding text calls for it.

## Defaults for text you write

- No em dashes. Use a period or a comma.
- Sentence-case headings, no emoji in headings, straight quotes.
- Bold only for what the reader must not miss; not on every term.
- Say what the thing does, with the mechanism or the number. If a sentence could appear unchanged in another project's docs, it says nothing about this one.
- If the user's own documents use a different convention, follow theirs.

## Limits to state when it matters

- It does not check facts. If the draft has a wrong flag, unslop makes the wrong flag plainer. Say so when the text makes factual claims you did not verify.
- A clean pass does not prove who wrote the text. Do not claim the result is "undetectable" or "human".
- Community evaluations of similar skills found they improve recall and repair but can still hit false positives and damage good text. That is why this skill makes no-change a valid result and asks for a diff read.

## Sources

Built from a review of the public skills and guides: [theclaymethod/unslop](https://github.com/theclaymethod/unslop) (commands, protection rules, preservation gates, severity), the [pstack unslop skill](https://github.com/cursor/plugins/tree/main/pstack/skills/unslop) as described in [Flavio Copes's guide](https://flaviocopes.com/unslop.md) (numbered rules, plain-speech rules, explicit-invocation limit), and [wcz-layout's unslop](https://unpkg.com/wcz-layout@10.1.0/skills/unslop/SKILL.md) (always-apply trigger, pattern groups). Caution about single tells comes from Wikipedia's "Signs of AI writing" as [covered by TechCrunch](https://techcrunch.com/2025/11/20/the-best-guide-to-spotting-ai-writing-comes-from-wikipedia/).
