---
description: Check whether the current change made Python code worse (codehealth delta against the base branch)
argument-hint: "[staged | <base-ref>]"
---

Follow the code-health-review skill for the current change. Arguments: $ARGUMENTS
If the arguments say "staged", use `target: "staged"`; if they name a ref, use it as `base`.
