# Catalog of AI writing tells

The `plain-prose-pass` skill works through this list. Each entry names a habit that makes prose read as machine-written, shows what it looks like, and says what to do instead. Written in this plugin's own words; the ideas come from the published catalogs listed in the dev-blog README.

A tell is a reason to look, not a rule to apply blindly. Change a sentence only when the plain version says the same thing at least as well. Never change anything on the protect list in `../SKILL.md`.

## Contents

1. [Words](#1-words)
2. [Sentence shapes](#2-sentence-shapes)
3. [Paragraph and post shapes](#3-paragraph-and-post-shapes)
4. [Punctuation and formatting](#4-punctuation-and-formatting)
5. [Phrases the hook flags](#5-phrases-the-hook-flags)

## 1. Words

1. **Inflated vocabulary.** "Delve", "leverage", "utilize", "robust", "seamless", "tapestry", "landscape", "realm", "pivotal", "crucial", "vibrant", "intricate", "meticulous", "embark", "showcase", "underscore", "foster", "elevate". Use the everyday word: look at, use, solid, smooth, field, key, careful, start, show, stress, help, improve. If no everyday word fits, the sentence may have nothing to say.
2. **Copula dodges.** "Serves as", "stands as", "functions as", "acts as a testament to" where "is" works. "The cache serves as a buffer" is "The cache is a buffer".
3. **Empty intensifiers and hedges.** "Truly", "incredibly", "deeply", "arguably", "it's worth noting that", "it's important to note that". Cut them; if the point matters, the sentence shows why.
4. **Vague significance.** "Plays a crucial role in", "is a game-changer", "marks a significant milestone", "in today's fast-paced world". Say what it does, with a number or an example.
5. **False agency.** "The data tells us", "the code wants to", "the results speak for themselves". People conclude; data and code don't. Say who concluded what, from what.

## 2. Sentence shapes

6. **"Not X, but Y" and "It's not just X, it's Y".** A contrast with something nobody claimed. State Y.
7. **Reflexive triads.** Three adjectives or three parallel clauses by habit ("fast, reliable and scalable"). Keep the one the post backs up with evidence, or keep all three only if each gets its own proof.
8. **Rhetorical question then answer.** "So what does this mean? It means...". State the answer.
9. **"-ing" tails that claim meaning.** "..., highlighting the importance of tests", "..., showcasing its flexibility". Cut the tail, or make it a sentence that names the evidence.
10. **Stacked openers.** "Additionally,", "Furthermore,", "Moreover,", "Ultimately," at the start of sentence after sentence. Most can go.
11. **Signposting the reader's feelings.** "You might be wondering", "Let's be honest", "Here's the thing". Cut.

## 3. Paragraph and post shapes

12. **Meta-commentary.** "In this post, we'll explore", "Let's dive in", "As we've seen", "In conclusion". The post's opening says what it is about by saying it; the end needs no label.
13. **One-line closers.** A short, quotable sentence at the end of each paragraph or section that restates it ("And that changes everything."). Cut it; the paragraph already made the point.
14. **Summary that repeats the post.** A closing section that lists what each section said. End on the last real point, a next step, or a link to the code.
15. **Balanced-on-every-side endings.** "Ultimately, the right choice depends on your needs." Say which choice you made and why, or what would change it.
16. **Uniform rhythm.** Every paragraph the same length, every sentence of medium length. Vary it the way you would speaking: a short sentence after a long one is fine.
17. **Invented specifics.** A number, benchmark, user count or quote that no source in the repo or the conversation backs up. This is not a style fix: delete it and ask the author for the real figure.

## 4. Punctuation and formatting

18. **Em-dash habit.** Several em dashes in a paragraph, used where a comma, colon, full stop or brackets would do. Keep at most one in a paragraph, and only where it reads best.
19. **Bold scattered through prose.** Bold for emphasis in running sentences. Keep bold for terms being defined or for list labels.
20. **Lists for things that are prose.** A reasoning chain chopped into bullets. Use a list for parallel items or steps; write an argument as sentences.
21. **Title Case Headings.** Write headings in sentence case, unless the blog's existing posts do otherwise.
22. **Emoji as decoration.** Emoji in headings or bullets. The dos and don'ts section's check and cross marks are the exception.

## 5. Phrases the hook flags

The plugin's hook (`scripts/check_post.py`) reads the list between the two markers below and warns when a post uses one of these phrases outside code. It never blocks. Keep one `- phrase: plain alternative` per line; matching ignores case and whole words only.

<!-- hook-phrases:start -->
- delve: look at, dig into
- delves: looks at, digs into
- leverage: use
- leverages: uses
- utilize: use
- utilizes: uses
- robust: solid, or say what it survives
- seamless: smooth, or say what no longer breaks
- seamlessly: smoothly
- tapestry: say what the parts are
- testament to: shows
- serves as: is
- stands as: is
- plays a crucial role: say what it does
- pivotal: key, or say why it matters
- game-changer: say what changed
- in today's fast-paced world: cut it
- it's worth noting that: cut it
- it's important to note that: cut it
- let's dive in: cut it
- in this post, we'll: start with the point
- in this post we'll: start with the point
- in this article: start with the point
- in conclusion: end on the last real point
- the data tells us: say who concluded what
- speaks for itself: give the evidence
- ever-evolving: changing
- unlock the power: say what it lets you do
- embark on: start
- navigate the complexities: say which problem
<!-- hook-phrases:end -->
