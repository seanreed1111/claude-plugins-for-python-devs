# Unslop pattern reference

Scan in this order: phrases, structure, plain speech. Each entry gives the tell, an example and the usual fix. A hit is a candidate. Read it in context before you change it. Literal and domain uses stay: "a rich tapestry" in a textile catalog, "navigate" in a sailing manual, "landscape" in a geography text.

Quoted spans, blockquotes and code fences are masked: do not flag or edit them.

Severity: **H** = hard, always a defect. **S** = soft, a default guard the author's own voice may override.

## 1. Phrases

### Chatbot residue (H)
"I hope this helps", "Certainly!", "Of course!", "Great question!", "You're absolutely right", "Let me know if you'd like...", "As an AI language model", "as of my knowledge cutoff", "Found the smoking gun!". Delete. Replace a cutoff disclaimer with a source, or delete it.

Reasoning leaks (H): "Let me think step by step", "Breaking this down", "Here's my thought process". Delete.

### Openers and emphasis crutches (H)
- Throat-clearing: "Here's the thing:", "The uncomfortable truth is", "Let me be clear", "It turns out", "Let's dive in", "Let's unpack". Start with the point.
- Emphasis: "Full stop.", "Let that sink in.", "Make no mistake", "Read that again.", "This cannot be overstated." Delete.
- "X is real" closers: "The struggle is real." "The stakes are real." Delete. Keep the literal sense ("is the signature real?").
- Reader flattery: "Here's what's interesting", "worth your time", "Whether you're a seasoned developer or just starting out". Delete.

### Significance inflation (H)
"pivotal moment", "stands as a testament to", "enduring legacy", "rich tapestry", "cornerstone of", "evolving landscape", "setting the stage for", "indelible mark", "holds great promise", "plays a crucial role", "in today's fast-paced world", "it is worth noting that". State what happened or what the thing does.

False agency (H): "the numbers speak for themselves", "the data tells a story", "paints a clear picture". Name the number and what it shows.

### Promotional and hype words (S)
"robust", "seamless", "powerful", "comprehensive", "cutting-edge", "groundbreaking", "vibrant", "stunning", "world-class", "state-of-the-art", "a hidden gem", "nestled", "breathtaking". Replace with a measurable fact, or cut. In a README every claim must match the code.

### Fancy ways to say "is" (S)
"serves as", "stands as", "boasts", "features", "offers" (as a filler verb). Use "is" or "has".

### AI-leaning vocabulary (S)
additionally, crucial, delve, enduring, enhance, foster, garner, interplay, intricate, pivotal, showcase, tapestry, testament, underscore, myriad, realm, navigate (abstract). These are hints, not proof; the evidence for single words is weak. Replace with a plain word when the sentence is vaguer for it.

### Business jargon (S)
"navigate challenges", "leverage synergies", "deep dive", "circle back", "move the needle", "low-hanging fruit", "unlock value", "streamline". Say the concrete thing.

### Abstract metaphor nouns (S)
substrate, wedge, vector, locus, nexus, primitive (noun), bedrock, scaffolding, modality, paradigm, gold-plating, ratchet, evacuate (for moving code), endgame, north star, flywheel, "API surface". Use the concrete word: base, add, way, method, "more than the job needs", move out, last phase.

### Plain words (S)
utilize, leverage, facilitate -> use or help. numerous -> many. "in the event that" -> if. "in order to" -> to. "due to the fact that" -> because. "a variety of" -> several or the list. "it is important to note that" -> delete.

### Vague attribution (H)
"Experts argue", "Studies show", "Industry reports suggest", "Some critics", "Research indicates", "many developers". Name the source, or remove the claim. A named, possessive or cited form ("Smith (2024) found") is fine.

### Hedge stacks (S)
"could potentially possibly be argued that it might", "(arguably ...)", "(and perhaps more importantly, ...)", "While X is promising, Y remains a challenge". Reduce to one hedge, or none. Keep a hedge that reflects real uncertainty or a scope limit.

## 2. Structure

### Constructions
- Negative parallelism (H): "It's not X, it's Y", "Not only X but also Y", "Not merely X, but Y", "No X, no Y, just Z", "X isn't a Y, it's a Z". Say Y. Keep a real correction nobody can mistake for a flourish: "Use pnpm, not npm."
- Self-answered questions (H): "Why does this matter? Because...", "What does this mean for you?" State the answer.
- Cliffhanger fragments (H): "[Noun]. That's it. That's the [thing]."
- Rule of three (S): ideas forced into groups of three. Use the real number.
- Superficial -ing tails (S): "..., highlighting the importance of X", "..., ensuring a smooth experience", "..., fostering collaboration". Delete or give the real consequence.
- Synonym cycling (S): protagonist, main character, central figure, hero in one paragraph. Pick one word and repeat it.
- False ranges (S): "from X to Y" where X and Y are not on one scale. List the items.
- Formulaic challenge arcs (S): "Despite challenges, X continues to thrive." Replace with specific facts.
- Generic conclusions (H): "The future looks bright." "Overall, ..." State a specific plan or fact, or end earlier.
- Moralizing coda (H): "Ultimately, this reminds us that..." Delete.
- Summary sandwich (S): an intro that previews, then a body, then a recap. Keep the body.

### Document shape (judgment, S)
Check these over the whole text, not one sentence:
- sentence length nearly uniform; every paragraph the same size
- runs of one-line paragraphs outside social copy
- paragraphs that all open on a connective: "However,", "Moreover,", "Additionally,", "Furthermore,"
- signposts: "In this section we will", "As we will see", "Now let's turn to"
- the same few words opening many paragraphs
- opening vocabulary or a metaphor that disappears mid-document and returns at the end (callback)
- section headings that just restate the intro's outline
- bold-label bullets that repeat the label ("**Performance:** Performance improved")

Fix by merging, cutting, or letting the real content set the length. Do not add variety for its own sake.

Genre carve-outs: bold-label lists are correct in reference docs. Short-line cadence is correct in social copy. A section-roadmap in an academic abstract is convention.

## 3. Punctuation and formatting

- Em dashes (H at 2 or more in a paragraph): replace with a period or a comma. Keep one only if the author's samples use them. En dashes and hyphens used as dashes are the same defect.
- Colon as a mid-sentence connector (S): "If you come from X: you do Y". Rewrite as a plain sentence. Colons before a list or example are fine.
- Bold on every proper noun or acronym (S). Bold only what the reader must not miss.
- Title Case headings (S): use sentence case.
- Decorative emoji in headings or bullets (H).
- Curly quotes (S): use straight quotes, unless the document already uses curly ones throughout.
- Parentheses as a dash substitute: not a defect. Some guides ban them; this skill does not.

## 4. Plain-speech rules

1. **Say what it does, not how it feels.** "the database stays close at hand" -> "`.toSQL()` returns the exact string sent to the database." If you cannot restate a sentence as an instruction, fact or number, cut it. If it could sit unchanged in another project's docs, cut it.
2. **One idea per sentence.** If the reader backtracks to parse it, split it or drop a clause.
3. **Active voice.** Name the actor: "queries are validated" -> "the compiler validates queries". Keep the passive when the actor is unknown or does not matter.
4. **Cut adverbs, or use a stronger verb.** "runs quickly" -> "is fast", or give the number. "significantly improves" -> the measured change.
5. **Spell out telegraphic notes.** Arrow chains and clipped fragments ("auth -> token -> cache") in prose for other readers become whole sentences with articles and verbs.
6. **Specific over general.** "this is concerning" -> what exactly is concerning.

## 5. Leave alone

- Register guards in legal, medical, security and scientific text: hedges, negations, absolutes, scope words.
- Literal domain uses of gated words (construction, law, medicine, finance, sailing, code).
- Quoted examples, blockquotes, code fences.
- Numbers, names, dates, units, references like "Section 12(b)", and `and/or` scope.
- Prose that is already plain. Making no change is a correct result.
- Non-English text. Say so and stop.

## 6. Report shapes

**flag mode**

```
Issues
1. "plays a pivotal role in" (para 2) | significance inflation | H | say what it does: "routes requests to the right worker"
2. "Experts agree that..." (para 4) | vague attribution | H | name the source or cut

Verdict: 2 confirmed defects, 1 judgment call (the three-item list in para 3 matches the real count).
```

**rewrite mode**: the edited text, then:

```
Changed: cut 2 chatbot closers, replaced 3 "serves as", removed 1 unsupported claim (para 4).
Flagged: [needs a fact] para 2 "improves performance": by how much?
Checked: all numbers, names and links unchanged.
```
