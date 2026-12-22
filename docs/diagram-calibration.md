# Mermaid calibration on GitHub (temporary)

A temporary page for the architecture-diagrams pull request: it shows which Mermaid version GitHub runs and how the container recipe renders there, in light and dark mode. It is deleted before the pull request merges.

```mermaid
info
```

The `info` block above prints the Mermaid version GitHub uses.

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

The container recipe from `skills/architecture-diagrams/references/mermaid-recipes.md`, which renders 500 px wide with the Mermaid 13.0.0 CLI.
