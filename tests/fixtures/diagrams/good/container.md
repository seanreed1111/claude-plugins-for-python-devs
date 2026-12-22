# Fixture: a container diagram that passes every rule

```mermaid
flowchart TB
    accTitle: Container diagram for Notes
    accDescr: The two containers of Notes and the person who uses it.

    user(["Writer<br/>[Person]<br/>Writes notes"]):::person
    subgraph notes["System: Notes"]
        api["Notes API<br/>[Container: FastAPI 0.168]<br/>Stores notes"]:::container
        db[("Notes DB<br/>[Container: PostgreSQL 17]<br/>Notes")]:::datastore
    end

    user -->|"Saves notes, HTTPS"| api
    api -->|"Reads and writes, SQL"| db

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Mid blue | Container or database |
| Box with a `System:` label | Everything Notes runs |

The API is the only part that touches the database.
