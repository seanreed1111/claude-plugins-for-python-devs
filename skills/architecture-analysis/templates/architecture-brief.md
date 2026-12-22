# Architecture brief: SYSTEM NAME

<!-- Working material from python-dev-toolkit:architecture-analysis. One section per step of the skill.
     Every row carries evidence: a path::line for code, a link for an outside source, or "not confirmed".
     Keep it in a scratch file; commit it only when the user asks. A filled example is at the end. -->

**Analyzed:** YYYY-MM-DD at commit `SHORT_SHA` (or: from sources, for an investigation)

## 1. Reader and questions

**Reader:** WHO READS THIS (new contributor, reviewer, hiring manager, on-call engineer, an agent about to change the code)

| # | Question the reader brings |
|---|---|
| Q1 | QUESTION IN THE READER'S WORDS |
| Q2 | QUESTION |
| Q3 | QUESTION |

## 2. Purpose and scope

**What it is for:** ONE PLAIN SENTENCE.

**Inside:** THE PARTS YOU OWN AND WILL DESCRIBE.

### People and external systems

| Name | Kind (person or external system) | What it does with the system | Protocol | Evidence |
|---|---|---|---|---|
| NAME | person | ROLE | HTTPS | path::line |

## 3. Facts

### Run-time units

| Name | Type (process, job, database, cache, queue) | Technology and version | Responsibility | Evidence |
|---|---|---|---|---|
| NAME | process | TECHNOLOGY | ONE LINE | path::line |

### Code structure and allowed dependencies

| Package or layer | Responsibility | May import | Must not import | Evidence |
|---|---|---|---|---|
| PACKAGE | ONE LINE | PACKAGES | PACKAGES | path::line, or the search that shows the absence |

**Composition root:** path::line

### Data and owners

| Store | What it holds | Written by | Read by | Evidence |
|---|---|---|---|---|
| STORE | DATA | PART | PARTS | path::line |

### External calls and async hops

| From | To | Protocol | Sync or async | Evidence |
|---|---|---|---|---|
| PART | PART OR SYSTEM | REST, SQL, AMQP | sync | path::line |

### Hotspots

| File | Commits touching it | Why a reader needs it |
|---|---|---|
| path | N | ONE LINE |

## 4. Boundaries

| Name | Kind (code, run time, deployment, trust) | Inside | What crosses it | Evidence |
|---|---|---|---|---|
| NAME | run time | PARTS | CALLS OR DATA | path::line |

## 5. What shapes the design

### Quality scenarios, ranked

| Rank | Source | Stimulus | Environment | Artifact | Response | Response measure | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | WHO | WHAT HAPPENS | WHEN | WHICH PART | WHAT IT DOES | HOW IT IS CHECKED | path::line |

### Constraints

| Constraint | Where it comes from | What it explains |
|---|---|---|
| CONSTRAINT | SOURCE | CHOICE IT EXPLAINS |

### Decisions and what was given up

| Decision | Why | Given up | Evidence |
|---|---|---|---|
| DECISION | REASON | TRADE-OFF | ADR link or path::line |

### Key flows

| Flow | Steps, in order | Question or scenario it answers | Evidence |
|---|---|---|---|
| FLOW NAME | A, then B, then C | Q1 | path::line |

## 6. Invariants

| Rule that must hold | How it is enforced, or the search that checks it | Evidence |
|---|---|---|
| RULE | TEST, LINT RULE OR SEARCH | path::line |

## 7. Left out on purpose

| Left out | Why |
|---|---|
| PART OR DETAIL | NOT NEEDED FOR ANY QUESTION; MERGED INTO "BLACK BOX NAME" |

## 8. Diagram plan

| Question | View (context, container, component, dynamic, deployment) | Elements (at most 15) | Boundaries shown | Flows |
|---|---|---|---|---|
| Q1 | context | ELEMENTS | System: NAME | FLOW |

<details>
<summary>Filled example: a tiny FastAPI and PostgreSQL service (paths are illustrative)</summary>

**Analyzed:** 2026-12-22 at commit `abc1234`

### 1. Reader and questions

**Reader:** a new contributor who will add an endpoint.

| # | Question the reader brings |
|---|---|
| Q1 | What does the service talk to, and over what? |
| Q2 | What happens when someone saves a link? |
| Q3 | Where does a new endpoint go, and what may it import? |

### 2. Purpose and scope

**What it is for:** saves web links for a user and fills in each page's title in the background.

**Inside:** the Links API process, its background title fetcher and the PostgreSQL database.

| Name | Kind (person or external system) | What it does with the system | Protocol | Evidence |
|---|---|---|---|---|
| Reader | person | Saves and lists links in the browser | HTTPS, JSON | `src/links/web/routes.py::14` |
| Any web page | external system | Serves the HTML the title comes from | HTTPS | `src/links/adapters/page_client.py::22` |

### 3. Facts

| Name | Type (process, job, database, cache, queue) | Technology and version | Responsibility | Evidence |
|---|---|---|---|---|
| Links API | process | Python 3.13, FastAPI 0.168, uvicorn | Serves `/links` and schedules title fetches | `src/links/app.py::31` |
| Title fetcher | in-process background task | FastAPI `BackgroundTasks`, httpx2 2.18.1 | Fetches a page and stores its title | `src/links/services/titles.py::9` |
| Links DB | database | PostgreSQL 17 | Links and titles | `compose.yaml::12` |

| Package or layer | Responsibility | May import | Must not import | Evidence |
|---|---|---|---|---|
| `links.domain` | `Link` model and rules | nothing in `links` | `links.web`, `links.adapters` | `rg "^from links" src/links/domain` finds nothing |
| `links.services` | Use cases | `links.domain`, Protocols | `links.web` | `src/links/services/save.py::1` |
| `links.adapters` | PostgreSQL and HTTP clients | `links.domain` | `links.web` | `src/links/adapters/repo.py::1` |
| `links.web` | FastAPI routes | `links.services` | `links.adapters` | `src/links/web/routes.py::1` |

**Composition root:** `src/links/app.py::18` (the lifespan builds the repository and the one shared `httpx2.AsyncClient`).

| Store | What it holds | Written by | Read by | Evidence |
|---|---|---|---|---|
| Links DB, table `links` | url, title, owner | Links API, title fetcher | Links API | `migrations/001_links.sql::1` |

| From | To | Protocol | Sync or async | Evidence |
|---|---|---|---|---|
| Links API | Links DB | SQL (asyncpg) | sync within a request | `src/links/adapters/repo.py::30` |
| Title fetcher | Any web page | HTTPS GET, 5 s timeout | async, after the response | `src/links/adapters/page_client.py::22` |

| File | Commits touching it | Why a reader needs it |
|---|---|---|
| `src/links/web/routes.py` | 41 | Where every endpoint lives |

### 4. Boundaries

| Name | Kind (code, run time, deployment, trust) | Inside | What crosses it | Evidence |
|---|---|---|---|---|
| Links service | run time | Links API, title fetcher, Links DB | HTTPS from the reader; HTTPS to web pages | `compose.yaml::3` |
| Domain layer | code | `links.domain` | Nothing imports outward | `rg` search above |
| Untrusted URLs | trust | The title fetcher | User-supplied URLs; private addresses are refused | `src/links/adapters/page_client.py::15` |

### 5. What shapes the design

| Rank | Source | Stimulus | Environment | Artifact | Response | Response measure | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | Reader | Saves a link to a slow page | Normal load | Links API | Responds before the title is fetched | `POST /links` returns 201 in under 100 ms in `test_save_is_fast` | `tests/test_save.py::40` |
| 2 | Attacker | Saves `http://169.254.169.254/` | Production | Title fetcher | Refuses private addresses | `test_refuses_private_addresses` | `tests/test_titles.py::12` |

| Decision | Why | Given up | Evidence |
|---|---|---|---|
| Fetch titles in `BackgroundTasks`, not a queue | One process to run | A fetch is lost if the process restarts | `docs/decisions/0002-background-tasks.md` |

| Flow | Steps, in order | Question or scenario it answers | Evidence |
|---|---|---|---|
| Save a link | route validates, service stores, response sent, fetcher stores the title | Q2, scenario 1 | `src/links/services/save.py::12` |

### 6. Invariants

| Rule that must hold | How it is enforced, or the search that checks it | Evidence |
|---|---|---|
| Routes never import adapters | `rg "links.adapters" src/links/web` finds nothing | search |

### 7. Left out on purpose

| Left out | Why |
|---|---|
| Health and metrics endpoints | No question needs them |
| Alembic migration runner | Run time detail; one line in the prose is enough |

### 8. Diagram plan

| Question | View (context, container, component, dynamic, deployment) | Elements (at most 15) | Boundaries shown | Flows |
|---|---|---|---|---|
| Q1 | context | Reader, Links service, Any web page | none (one system box) | Save a link |
| Q3 | container | Reader, Links API, Title fetcher, Links DB, Any web page | System: Links service | Save a link |
| Q2 | dynamic | Reader, Links API, Links DB, Title fetcher, Any web page | none | Save a link |

</details>
