# Fixture: a process flowchart labels only the arrows leaving a decision

```mermaid
flowchart TB
    accTitle: How a pull request gets merged
    accDescr: The checks a pull request passes before it can be merged.

    open["Pull request opened"]
    ci{"CI passes?"}
    fix["Author pushes a fix"]
    merge["Squash-merged to main"]

    open --> ci
    ci -->|"yes"| merge
    ci -- no --> fix
    fix --> ci
```

Only the arrows out of the decision carry a label.
