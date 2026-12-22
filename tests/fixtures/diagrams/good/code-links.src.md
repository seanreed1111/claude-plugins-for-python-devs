# Fixture: an architecture source file whose labels hold builder references

```mermaid
flowchart TB
    accTitle: Container diagram for the hook script
    accDescr: The hook script and the rules file it reads.

    subgraph plugin["System: python-dev-toolkit"]
        gate["{{hooks/gate.py|def main(}}<br/>[Container: Python 3.11+]<br/>Runs every hook"]
        rules["{{hooks/standing-rules.md}}<br/>[File: Markdown]<br/>The standing rules"]
    end

    gate -->|"Reads at session start"| rules
```

The builder turns each `{{...}}` reference into a link; the checker reads it as the bare path.
