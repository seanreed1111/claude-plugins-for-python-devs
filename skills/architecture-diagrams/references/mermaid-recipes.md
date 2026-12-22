# Mermaid recipes for architecture diagrams

Tested recipes for the five C4-style views, the `classDef` set and key table they share, how to split a diagram that grows past 15 nodes, and why wide diagrams render too small to read. Every recipe here was rendered with the `mermaid` 13.0.0 CLI and is under 900 px wide, so GitHub shows its text at full size. Copy a recipe, replace the example system (Order Service, a small shop's back end) with yours, and keep its shape.

All of them follow the readability checklist in `architecture-diagrams`' `SKILL.md`. Wrong examples are shown in `text` fences so that no checker reads them as diagrams.

## Contents

1. [The classDef set and the key](#1-the-classdef-set-and-the-key)
2. [Context](#2-context)
3. [Container](#3-container)
4. [Component](#4-component)
5. [Dynamic](#5-dynamic)
6. [Deployment](#6-deployment)
7. [How to split a diagram over 15 nodes](#7-how-to-split-a-diagram-over-15-nodes)
8. [Sizing: why LR shrinks](#8-sizing-why-lr-shrinks)
9. [Process flowcharts](#9-process-flowcharts)

## 1. The classDef set and the key

Element kinds get one fixed set of classes, in the C4 model's colours. White text on the dark fills and black text on the light component fill read in both GitHub's light and dark themes. Paste the classes you use at the end of the diagram, and never colour one node with a `style` line.

```text
classDef person fill:#08427b,stroke:#052e56,color:#ffffff
classDef system fill:#1168bd,stroke:#0b4884,color:#ffffff
classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Kind | Shape | Mermaid | Class |
|---|---|---|---|
| Person | Rounded ends | `id(["Name<br/>[Person]<br/>Role"])` | `person` |
| The system in scope, as one box | Rectangle | `id["Name<br/>[Software system]<br/>What it does"]` | `system` |
| Container: something that runs | Rectangle | `id["Name<br/>[Container: technology]<br/>What it does"]` | `container` |
| Component: a part inside one container | Rectangle | `id["Name<br/>[Component: technology]<br/>What it does"]` | `component` |
| Database | Cylinder | `id[("Name<br/>[Container: PostgreSQL 17]<br/>What it holds")]` | `datastore` |
| Queue or topic | Double-edged box | `id[["Name<br/>[Container: RabbitMQ 4]<br/>What it carries"]]` | `datastore` |
| External system | Rectangle | `id["Name<br/>[External system]<br/>What it does"]` | `external` |

Put a key table straight under every diagram that uses the classes, holding only the kinds that diagram shows. It is a table whose first header cell is `Key`:

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Mid blue | Container inside the system |
| Mid blue cylinder or double-edged box | Database or queue inside the system |
| Grey | External system, outside our control |
| Box with a `System:` label | Boundary of the system in scope |

## 2. Context

The first diagram for any system: the system as one box, the people who use it and the systems it talks to. It answers "what is this, and what is around it?".

```mermaid
flowchart TB
    accTitle: System context diagram for Order Service
    accDescr: Who uses Order Service and which external systems it calls to take payments, book couriers and send emails.

    customer(["Customer<br/>[Person]<br/>Places and tracks orders"]):::person
    agent(["Support Agent<br/>[Person]<br/>Refunds and fixes orders"]):::person
    orders["Order Service<br/>[Software system]<br/>Takes orders and sends<br/>them to shipping"]:::system
    payments["Payments Provider<br/>[External system]<br/>Takes card payments"]:::external
    shipping["Shipping Partner<br/>[External system]<br/>Books couriers"]:::external
    email["Email Service<br/>[External system]<br/>Sends emails"]:::external

    customer -->|"Places orders, HTTPS"| orders
    agent -->|"Refunds orders, HTTPS"| orders
    orders -->|"Charges cards, REST"| payments
    orders -->|"Books shipments, REST"| shipping
    orders -->|"Sends confirmations, SMTP"| email

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Blue | The system this diagram is about |
| Grey | External system, outside our control |

Order Service is one box: what is inside it is the next diagram's job. Every arrow says what flows and over which protocol, and points from the side that starts the call.

## 3. Container

Zoom into the system: the things that run (apps, services, databases, queues) inside one `System:` boundary, with the people and external systems from the context diagram around it. It answers "what runs, and how do the parts talk?".

```mermaid
flowchart TB
    accTitle: Container diagram for Order Service
    accDescr: The containers inside Order Service, the person who uses it and the two external systems it calls.

    customer(["Customer<br/>[Person]<br/>Places and tracks orders"]):::person

    subgraph orders["System: Order Service"]
        web["Web App<br/>[Container: React 19]<br/>Order screens in the browser"]:::container
        api["Orders API<br/>[Container: FastAPI 0.168]<br/>Validates and stores orders"]:::container
        worker["Fulfilment Worker<br/>[Container: Python 3.13]<br/>Sends paid orders to shipping"]:::container
        db[("Orders DB<br/>[Container: PostgreSQL 17]<br/>Orders and payments")]:::datastore
        queue[["Order Events<br/>[Container: RabbitMQ 4]<br/>OrderPaid messages"]]:::datastore
    end

    payments["Payments Provider<br/>[External system]<br/>Takes card payments"]:::external
    shipping["Shipping Partner<br/>[External system]<br/>Books couriers"]:::external

    customer -->|"Uses, HTTPS"| web
    web -->|"Calls, JSON over HTTPS"| api
    api -->|"Reads and writes orders, SQL"| db
    api -->|"Charges cards, REST"| payments
    api -->|"Publishes OrderPaid, AMQP"| queue
    queue -->|"Delivers OrderPaid, AMQP"| worker
    worker -->|"Books shipment, REST"| shipping

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Mid blue | Container: something that runs |
| Mid blue cylinder or double-edged box | Database or queue |
| Grey | External system |
| Box with a `System:` label | Everything Order Service runs |

The Orders API is the only container that talks to the payments provider, and the worker reaches shipping only through the queue, so a slow courier booking never holds up a customer's payment. That is the point a reader should take from this diagram.

## 4. Component

Zoom into one container, only when a reader's question needs its insides. The `Container:` boundary holds its components; the containers and systems it talks to sit outside. It answers "how is this one part built?".

```mermaid
flowchart TB
    accTitle: Component diagram for the Orders API
    accDescr: The components inside the Orders API container and the database, queue and payments provider they call.

    web["Web App<br/>[Container: React 19]<br/>Order screens"]:::container

    subgraph api["Container: Orders API"]
        routes["Order Routes<br/>[Component: FastAPI router]<br/>Validates requests"]:::component
        service["Order Service<br/>[Component: Python class]<br/>Places and pays orders"]:::component
        repo["Order Repository<br/>[Component: asyncpg]<br/>Reads and writes orders"]:::component
        client["Payments Client<br/>[Component: httpx2]<br/>Calls the provider"]:::component
        publisher["Event Publisher<br/>[Component: aio-pika]<br/>Publishes OrderPaid"]:::component
    end

    db[("Orders DB<br/>[Container: PostgreSQL 17]<br/>Orders and payments")]:::datastore
    queue[["Order Events<br/>[Container: RabbitMQ 4]<br/>OrderPaid messages"]]:::datastore
    payments["Payments Provider<br/>[External system]<br/>Takes card payments"]:::external

    web -->|"Calls, JSON over HTTPS"| routes
    routes -->|"Passes a validated order"| service
    service -->|"Saves the order"| repo
    service -->|"Asks for a charge"| client
    service -->|"Announces payment"| publisher
    repo -->|"Reads and writes, SQL"| db
    client -->|"Charges cards, REST"| payments
    publisher -->|"Publishes OrderPaid, AMQP"| queue

    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Light blue | Component inside the Orders API |
| Mid blue | Another container of Order Service |
| Mid blue cylinder or double-edged box | Database or queue |
| Grey | External system |
| Box with a `Container:` label | Everything inside the Orders API process |

Only the Order Service component decides anything; the three components below it are adapters, each the one place its protocol is spoken. Arrows inside one process carry no protocol, because nothing crosses the network.

## 5. Dynamic

One scenario in time order: a key flow from the architecture brief. Use a `sequenceDiagram` with at most 5 participants (4 is safer), because each one adds a column about 200 px wide. Keep each message under about 25 characters, name the protocol on each message that crosses a process, and put anything longer in a `Note`: one long message widens the gap between two columns for the whole diagram.

```mermaid
sequenceDiagram
    accTitle: Dynamic diagram for paying for an order
    accDescr: The calls Order Service makes, in order, when a customer pays for an order.

    actor C as Customer
    participant A as Orders API
    participant D as Orders DB
    participant P as Payments Provider

    C->>A: Pays, HTTPS
    A->>D: Locks the order, SQL
    A->>P: Charges the card, REST
    P-->>A: Payment accepted
    A->>D: Marks it paid, SQL
    Note over A: Publishes OrderPaid, AMQP
    A-->>C: 200 OK, order paid
```

The order row stays locked from the first SQL call until it is marked paid, so a double click cannot charge the card twice. The Web App, which only passes the click on, and the shipping booking, which starts later from the queue, are left out to keep the diagram to four columns.

## 6. Deployment

Where each container runs, only when that matters to a reader (cost, failure, scaling, network access). Nested `Deployment:` boxes mean "runs inside": the containers run in the cluster, and the cluster runs in the account.

```mermaid
flowchart TB
    accTitle: Deployment diagram for Order Service in production
    accDescr: Where each container of Order Service runs in its AWS account, and what reaches it from outside.

    customer(["Customer<br/>[Person]<br/>Uses a browser"]):::person

    subgraph aws["Deployment: AWS account, eu-west-1"]
        cdn["Web App<br/>[Container: React 19 on CloudFront]<br/>Static files"]:::container
        lb["Load Balancer<br/>[Container: AWS ALB]<br/>Ends TLS"]:::container
        subgraph ecs["Deployment: ECS Fargate cluster"]
            api["Orders API<br/>[Container: FastAPI 0.168]<br/>2 to 6 tasks"]:::container
            worker["Fulfilment Worker<br/>[Container: Python 3.13]<br/>1 task"]:::container
        end
        db[("Orders DB<br/>[Container: RDS PostgreSQL 17]<br/>Multi-AZ")]:::datastore
    end

    payments["Payments Provider<br/>[External system]<br/>Takes card payments"]:::external

    customer -->|"Loads the app, HTTPS"| cdn
    customer -->|"Calls the API, HTTPS"| lb
    lb -->|"Forwards requests, HTTP"| api
    api -->|"Reads and writes, SQL over TLS"| db
    worker -->|"Reads paid orders, SQL over TLS"| db
    api -->|"Charges cards, REST"| payments

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Mid blue | Container, with what it runs on |
| Mid blue cylinder | Managed database |
| Grey | External system |
| Box with a `Deployment:` label | An account, region or cluster the boxes inside it run in |

Only the load balancer and the static files are reachable from the internet; the API tasks and the database sit inside the account. The queue is left out of this view because where it runs changes no answer here.

## 7. How to split a diagram over 15 nodes

A diagram past 15 nodes is answering two questions, or showing two levels of zoom at once. Split it; never shrink the text to fit.

1. **Go back to the brief's diagram plan.** Find the questions the crowded diagram answers; each becomes its own diagram.
2. **Split by zoom level first.** Keep the context and container levels apart: the context diagram shows the system as one box, the container diagram opens it.
3. **Then split by area.** Group nodes by the boundary they sit in (one container's components, one pipeline's stages) and give each group its own diagram.
4. **Collapse what the question doesn't need** into one named black box ("Reporting jobs", "Admin tools"), and say in the prose what it stands for.
5. **Link the diagrams in prose:** "The Orders API box above is opened up in section 4."

A two-way arrow is two diagrams' worth of meaning in one line. Split it into two one-way arrows, each with its own label, or decide which side starts the call.

## 8. Sizing: why LR shrinks

With `useMaxWidth` on, the default, Mermaid writes `width="100%"` and `max-width: <natural width>px` on the SVG. GitHub then shrinks any diagram wider than the page column to fit it, text included, and never enlarges a small one. So the text a reader sees is:

```text
effective text size = font size × column width ÷ diagram width
```

Direction and node count decide the width. The container recipe in section 3 renders 500 px wide as `flowchart TB`, full size in a 900 px column. The same block as `flowchart LR` renders 2,151 px wide, which shrinks its text from Mermaid 13's default 14 px to about 5.9 px. Text under 12 px is too small to read without zooming.

- Use `flowchart TB`. Use `LR` only when no row holds more than 4 nodes, as in a short pipeline.
- Keep a `sequenceDiagram` to 5 participants, and its messages short: each participant adds a column about 200 px wide, so 6 render about 1,250 px wide and shrink the text to about 10 px.
- Wrap labels at about 30 characters with `<br/>`, so one long label doesn't widen a whole row.
- Don't fix width with config. `%%{init}%%` directives are deprecated, and whether GitHub honours a frontmatter `fontSize` is unconfirmed: change the layout or split the diagram.

The wrong shape, a long `LR` chain that renders over 2,000 px wide:

```text
flowchart LR
    a --> b --> c --> d --> e --> f --> g --> h
```

## 9. Process flowcharts

Not every flowchart is an architecture diagram. A step-by-step process (a hook's decision flow, a build pipeline, a tutorial's steps) has no boundaries and no element kinds, so it needs no `classDef`, no subgraph and no `[type]` line. It still gets `accTitle` and `accDescr`, stays under 15 nodes, runs `TB`, and labels the arrows that leave a decision.

```mermaid
flowchart TB
    accTitle: How a pull request gets merged
    accDescr: The checks a pull request passes before it can be merged, and what happens when one fails.

    open["Pull request opened"]
    ci{"CI passes?"}
    review{"Review approved?"}
    fix["Author pushes a fix"]
    merge["Squash-merged to main"]

    open --> ci
    ci -->|"yes"| review
    ci -->|"no"| fix
    fix --> ci
    review -->|"yes"| merge
    review -->|"changes requested"| fix
```

Arrows out of a decision say which answer they follow; the others need no label, because "then" is the only thing they could mean.
