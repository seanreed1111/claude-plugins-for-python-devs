# SYSTEM NAME: architecture diagrams

<!-- A starting set from python-dev-toolkit:architecture-diagrams: context, container, component and
     dynamic views. Replace every UPPERCASE placeholder from the architecture brief, delete the views
     the brief's diagram plan doesn't need, and render each block before handing it over. Keep each
     diagram to 15 nodes; add a node by copying a line, and split the diagram when it grows past that.
     The recipes in references/mermaid-recipes.md show the same views filled in, and a deployment view. -->

## Context: what SYSTEM NAME is and what is around it

```mermaid
flowchart TB
    accTitle: System context diagram for SYSTEM NAME
    accDescr: Who uses SYSTEM NAME and which external systems it talks to.

    user(["PERSON<br/>[Person]<br/>WHAT THEY DO"]):::person
    system["SYSTEM NAME<br/>[Software system]<br/>WHAT IT DOES"]:::system
    extA["EXTERNAL SYSTEM A<br/>[External system]<br/>WHAT IT DOES"]:::external
    extB["EXTERNAL SYSTEM B<br/>[External system]<br/>WHAT IT DOES"]:::external

    user -->|"VERB PHRASE, PROTOCOL"| system
    system -->|"VERB PHRASE, PROTOCOL"| extA
    extB -->|"VERB PHRASE, PROTOCOL"| system

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Blue | The system this document is about |
| Grey | External system, outside our control |

WHAT TO NOTICE: one to three sentences on what this diagram shows and the point a reader should take from it.

## Containers: what runs inside SYSTEM NAME

```mermaid
flowchart TB
    accTitle: Container diagram for SYSTEM NAME
    accDescr: The containers inside SYSTEM NAME and how they talk to each other and to the systems around them.

    user(["PERSON<br/>[Person]<br/>WHAT THEY DO"]):::person

    subgraph system["System: SYSTEM NAME"]
        app["APP<br/>[Container: TECHNOLOGY]<br/>WHAT IT DOES"]:::container
        worker["WORKER<br/>[Container: TECHNOLOGY]<br/>WHAT IT DOES"]:::container
        db[("DATABASE<br/>[Container: TECHNOLOGY]<br/>WHAT IT HOLDS")]:::datastore
    end

    extA["EXTERNAL SYSTEM A<br/>[External system]<br/>WHAT IT DOES"]:::external

    user -->|"VERB PHRASE, PROTOCOL"| app
    app -->|"VERB PHRASE, PROTOCOL"| db
    worker -->|"VERB PHRASE, PROTOCOL"| db
    app -->|"VERB PHRASE, PROTOCOL"| extA

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Mid blue | Container: something that runs |
| Mid blue cylinder | Database |
| Grey | External system |
| Box with a `System:` label | Everything SYSTEM NAME runs |

WHAT TO NOTICE: one to three sentences on what runs where and which part talks to what.

## Components: inside APP

```mermaid
flowchart TB
    accTitle: Component diagram for APP
    accDescr: The components inside APP and the containers and systems they call.

    user(["PERSON<br/>[Person]<br/>WHAT THEY DO"]):::person

    subgraph app["Container: APP"]
        entry["ENTRY COMPONENT<br/>[Component: TECHNOLOGY]<br/>WHAT IT DOES"]:::component
        core["CORE COMPONENT<br/>[Component: TECHNOLOGY]<br/>WHAT IT DOES"]:::component
        adapter["ADAPTER<br/>[Component: TECHNOLOGY]<br/>WHAT IT DOES"]:::component
    end

    db[("DATABASE<br/>[Container: TECHNOLOGY]<br/>WHAT IT HOLDS")]:::datastore

    user -->|"VERB PHRASE, PROTOCOL"| entry
    entry -->|"VERB PHRASE"| core
    core -->|"VERB PHRASE"| adapter
    adapter -->|"VERB PHRASE, PROTOCOL"| db

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Light blue | Component inside APP |
| Mid blue cylinder | Database |
| Box with a `Container:` label | Everything inside the APP process |

WHAT TO NOTICE: one to three sentences on which component decides things and which only translate.

## Dynamic: KEY FLOW NAME

```mermaid
sequenceDiagram
    accTitle: Dynamic diagram for KEY FLOW NAME
    accDescr: The calls SYSTEM NAME makes, in order, when KEY FLOW NAME happens.

    actor U as PERSON
    participant A as APP
    participant D as DATABASE
    participant X as EXTERNAL A

    U->>A: VERB, PROTOCOL
    A->>D: VERB, PROTOCOL
    A->>X: VERB, PROTOCOL
    X-->>A: REPLY
    A-->>U: REPLY
```

WHAT TO NOTICE: one to three sentences on the order of the calls and the step that matters most.
