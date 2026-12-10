# Gusteau build plan

> **What was built.** The deadline was 10:00 pm on 2026-12-10, so the phases below were cut to one evening's work. The plan is
> kept as a record. [ARCHITECTURE.md](ARCHITECTURE.md) describes the real system.
>
> | Planned | Built instead |
> |---|---|
> | Whisper and Kokoro containers on Unraid | The browser's own speech recognition and voice. The server's graphics card is about to change, and this can't break when it does. |
> | Wait for the model tests before designing voice | Measured first: with "thinking" off, replies start in about 1 second instead of folio_ai's 3 to 31 |
> | Copies of images in Blob Storage | Links to Wikimedia, with credit |
> | Docker Compose on Unraid | One container and one script, which also handles updates and going back |
> | Reworked techniques list with sources | The spreadsheet as supplied |
> | Sessions, URL import, favourites, technique images (Phase 4) | Sessions only |
> | One full recipe cooked with the app | Not done yet |
>
> Answers to the open questions: Gusteau shares folio_ai's Search service and model endpoint, the address is
> `gusteau.tobywong.ai`, and the server has an RTX 5090 that may be replaced by two Radeon AI Pro R9700 cards.

Revised 2026-12-10. This replaces the architecture, data storage, voice transport, deployment, repository layout and
roadmap sections of `Gusteau_Project_Plan.docx`. The vision, cooking screen, assistant behaviour, food-safety rules and
context packs in that document still apply.

**The change:** Gusteau uses the same backend system as [folio_ai](https://github.com/Tobywooo/folio_ai) (Azure
Functions, Azure Storage, Azure AI Search and an OpenAI-compatible model API). The front end is our own site, hosted on
the Unraid server and reached through Cloudflare, instead of a Gradio app on Hugging Face.

## What changed

| Area | Word document | Now |
|---|---|---|
| Backend | FastAPI container on Unraid | Azure Function App, Python 3.13, Flex Consumption |
| Database | PostgreSQL + pgvector | Table Storage for records, Blob Storage for full recipes, AI Search for finding them |
| Images | MinIO | Blob Storage |
| Live connection | WebSockets | Ordinary HTTPS requests, with chat replies streamed as server-sent events (SSE) |
| Session and timers | Held by the server | Run in the browser, saved to Table Storage so a session can be resumed |
| Voice containers | Called by the backend | Still on Unraid, but called by the site directly |
| Deploy: backend | Self-hosted GitHub runner | GitHub Actions to Azure with OpenID Connect, as in folio_ai |
| Deploy: front end | Self-hosted GitHub runner | GitHub builds an image; Unraid pulls it on a schedule |

Two benefits: there are no database migrations, and no self-hosted runner. A runner would have been unsafe here because
this repository is public, and a stranger's pull request could have run code on the home server.

## Architecture

```mermaid
flowchart TB
    user(["Kitchen tablet or laptop"])
    cf["Cloudflare<br/>Tunnel + Access login"]

    subgraph unraid["Unraid server (Docker Compose)"]
        cfd["cloudflared"]
        web["web: Caddy<br/>React site + proxy"]
        stt["stt: faster-whisper<br/>(Phase 3)"]
        tts["tts: Kokoro<br/>(Phase 3)"]
    end

    subgraph fa["Azure Function App (Python)"]
        api["function_app.py<br/>HTTP routes"]
        agent["agent.py + tools.py"]
        rec["recipes.py · sessions.py"]
        mdl["model_api.py"]
    end

    subgraph az["Azure data services"]
        tbl[("Table Storage<br/>recipes · sessions · messages")]
        blob[("Blob Storage<br/>recipe JSON · images")]
        srch[("AI Search<br/>index gusteau-recipes")]
    end

    llm["Model API<br/>qwen3.8-27b · qwen3-embedding"]
    imp["Import script<br/>(run from the laptop)"]

    user -- HTTPS --> cf --> cfd --> web
    web -- "/speech" --> stt & tts
    web -- "/api + function key" --> api
    api --> agent & rec
    agent --> rec & mdl
    rec --> tbl & blob & srch
    mdl --> llm
    imp --> tbl & blob & srch & llm
```

### How the site reaches the backend

The Function App key must never reach the browser. On folio_ai the Gradio server held it; here Caddy does. The browser
only calls its own address (`/api/...`), and Caddy adds the key and forwards the request to Azure. This also avoids
cross-origin (CORS) setup. Sketch:

```caddyfile
:80 {
    handle /api/* {
        reverse_proxy https://{$AZURE_FUNCTIONAPP_HOST} {
            header_up Host {upstream_hostport}
            header_up x-functions-key {$BACKEND_FUNCTION_KEY}
            flush_interval -1                # pass streamed replies through immediately
        }
    }
    handle_path /speech/stt/* { reverse_proxy stt:8000 }
    handle_path /speech/tts/* { reverse_proxy tts:8880 }
    handle {
        root * /srv
        try_files {path} /index.html
        file_server
    }
}
```

- The key lives in Unraid's `.env`, not in the image or the JavaScript bundle.
- No container publishes a port on the home network, so every visitor goes through the Cloudflare Access login.
- Cloudflare drops a request that gets no response within 125 seconds, so long jobs never run through the site.

## What carries over from folio_ai

| folio_ai file | Plan for Gusteau |
|---|---|
| `errors.py`, `context.py`, `config.py` | Copy. Rename, and replace the notebook and chunking settings. |
| `model_api.py` | Copy, then add tool calling and streaming. It currently returns whole text replies only. |
| `storage.py` | Keep the helpers (blob access, ID checks, messages). Replace notebooks and sources with recipes and sessions. |
| `search_index.py` | Keep the four retrieval modes. New fields, plus filters for cuisine, course, time and ingredients. |
| `function_app.py` | Keep the route and error-handling pattern. The request and response types change (see below). |
| `rag.py` | Reference for `agent.py`, which becomes a tool-calling loop. |
| `ingest.py` | Reference for the importer: record status, process, mark failures with a reason. |
| `extract.py` | Reuse `fetch_url` and its private-address guard for URL import in Phase 4. |
| `deploy-backend.yml` | Copy. Change the app settings list and the expected function count. |
| `eval/run_eval.py` | Adapt for recipe search, tool choice and safety checks. |
| `chunking.py`, `artifacts.py`, `ui/`, `deploy_space.py`, `deploy-ui.yml` | Not needed. |

folio_ai has no automated tests and no checks on pull requests. Gusteau adds both from the start.

**Streaming affects every route.** Azure's Python streaming support uses the `azurefunctions-extensions-http-fastapi`
package, and turning it on switches the whole app to FastAPI request and response types. The old types stop working, so
`function_app.py` should be written this way from the first commit rather than converted later.

## Data

| Data | Where | Key |
|---|---|---|
| Recipe record (title, cuisine, course, yield, time, source URL, author, licence, status) | Table `gusteaurecipes` | partition `recipes`, row = recipe ID |
| Full recipe (ingredients, steps, timers, techniques, equipment, allergens) | Blob `recipes/<recipe_id>.json` | one file per recipe |
| Original source text, so parsing can be rerun | Blob `recipes-raw/<recipe_id>.json` | |
| Images, with their own licence details | Blob `recipe-images/<image_id>` | |
| Search document (title, summary, ingredients, filters, one vector per recipe) | AI Search index `gusteau-recipes` | recipe ID |
| Cooking session (recipe, step, servings, timers, dietary notes) | Table `gusteausessions` | partition = user, row = session ID |
| Conversation | Table `gusteaumessages` | partition = session ID, row = timestamp |
| Techniques, substitutions, ingredient densities | JSON files in `backend/gusteau/data/` | small, hand-checked, versioned in git |

- **Recipe IDs are a hash of the source URL**, so importing twice updates a recipe instead of duplicating it. An MD5 hex
  string also passes folio_ai's existing ID check.
- **Recipes are indexed whole, not in chunks.** A recipe is short, and the screen always needs all of it.
- **Search mode:** `hybrid_semantic` for recipe search, since it won folio_ai's evaluation. The free semantic plan covers
  1,000 queries a month across the Search service, so fall back to `hybrid` when it runs out.
- **The Search service can be shared with folio_ai.** Semantic ranking needs the Basic tier or higher, which allows at
  least 5 indexes (15 on newer services). Everything else gets its own resources.

### Recipe sources

| Source | Decision |
|---|---|
| Wikibooks Cookbook (Hugging Face dump, CC BY-SA 4.0) | Core source. 3,895 recipes; 3,862 have both bulleted lists and numbered steps. |
| Wikibooks live categories | Adds cuisine labels, which the dump almost entirely lacks. Lists 68 French, 45 English and 7 British recipes. |
| TheMealDB | Not used. 69 of its 88 French and British recipes cite BBC sites as their source. |
| Private URL import | Phase 4, visible only to the person who imported it. |

Only about a third of the dump lists servings or total time, and about 840 wiki recipes have images. So scaling falls
back to ×½ and ×2, unknown times are shown as unknown, and slides must look finished without a photo.

## The assistant

1. The browser sends the question plus its current state: recipe, step, servings and running timers.
2. The backend builds the prompt from the persona, the fundamentals pack, the matching cuisine pack, the open recipe and
   recent messages. Questions about the open recipe need no search, which keeps replies fast.
3. The model answers or calls tools, for at most three rounds. Malformed calls are retried once.
4. The reply streams back as `text`, `action`, `done` and `error` events.

| Runs in the backend | Sent to the browser as an action |
|---|---|
| `search_recipes`, `get_recipe`, `lookup_technique`, `scale_recipe`, `convert_units`, `find_substitute` | `open_recipe`, `goto_step`, `next_step`, `prev_step`, `start_timer`, `cancel_timer` |

The browser has one function that applies actions. Touch buttons, voice keywords and the assistant all go through it, so
"next" works instantly even when Azure or the model is slow.

Prompts and packs move from the repository root to `backend/gusteau/prompts/`, because only `backend/` is deployed.

## Voice

Azure Functions isn't a good fit for a live audio socket, and the plan doesn't need one:

1. The browser records speech and sends the clip to Whisper on Unraid.
2. Simple commands ("next", "repeat that") are matched in the browser and applied immediately.
3. Anything else goes to `/api/sessions/{id}/chat`, which streams text back.
4. Each finished sentence goes to Kokoro on Unraid and plays while the rest arrives.

**The 1.5-second target is at risk.** In folio_ai's evaluation the same model took 3.1 to 31.7 seconds per reply (median
6.3), and even its shortest answers, about 140 characters, took over 3 seconds. Those replies weren't streamed, so the
wait for the first sentence will be shorter, but it has to be measured before Phase 3 is designed in detail. Options if
it's too slow: shorter prompts, turning off any model "thinking" mode, a spoken "let me check", or a faster model.

Azure can also be slow on the first request after sitting idle. The site calls `/api/health` when it opens to wake the
backend. An always-ready instance is the paid fix if that isn't enough.

## API

```
GET    /health                          configuration check
GET    /recipes?q=&cuisine=&max_time=   search and filter
GET    /recipes/{id}?servings=          full recipe, scaled in code
GET    /images/{id}                     recipe or technique image
GET    /techniques/{name}               technique card
POST   /sessions                        start cooking {recipe_id, servings}
GET    /sessions/{id}                   resume
PATCH  /sessions/{id}                   save step, timers, servings
GET    /sessions/{id}/messages          transcript
POST   /sessions/{id}/chat              streamed reply
POST   /imports                         add a recipe by URL (Phase 4)
```

## Repository layout

```
backend/                    Azure Function App (deployed on its own)
  function_app.py           routes
  gusteau/                  config, context, errors, model_api, storage, search_index,
                            recipes, sessions, agent, tools, units
    prompts/                system prompt, fundamentals pack, cuisine packs
    data/                   techniques.json, substitutions.json, densities.json
  tests/
frontend/                   React + TypeScript + Vite
  src/  tests/
  Dockerfile  Caddyfile
scripts/                    import_wikibooks.py, build_techniques.py
deploy/                     docker-compose.yml, update.sh, .env.example   (Unraid)
eval/                       questions and runner
docs/                       PLAN.md, ARCHITECTURE.md, data-sources.md
.github/workflows/          ci.yml, deploy-backend.yml, build-web.yml
```

| Workflow | Runs on | Does |
|---|---|---|
| `ci.yml` | Pull requests | Ruff and pytest; ESLint, type check, Vitest and build. Uses a fake model, so it needs no secrets. |
| `deploy-backend.yml` | Push to `main` touching `backend/` | Build, log in to Azure, sync settings, deploy, check `/api/health` |
| `build-web.yml` | Push to `main` touching `frontend/` | Build the site image and push it to GitHub's container registry |

On Unraid, a script scheduled every few minutes pulls the newest image, restarts `web`, checks that the page loads, and
goes back to the previous image if it doesn't.

## Build order

Time estimates are rough and assume part-time work.

### Phase 0: Foundations (1 to 2 weeks)

1. Backend skeleton from folio_ai's modules, with `/health` and one test streaming route.
2. React site with a placeholder page, and `ci.yml`.
3. **Model test:** about 20 tool-calling prompts against the real endpoint. Record correct tool choice, valid arguments,
   time to first word, and whether streaming works.
4. Azure resources: Function App, storage account, deploy identity for this repository. Then `deploy-backend.yml`.
5. Unraid: `web` and `cloudflared`, the Access login, and the update script.

**Gate:** a merge to `main` updates both Azure and the site with no manual steps, and a test reply streams word by word
through Cloudflare, Caddy and Azure.

### Phase 1: Recipe data (2 to 3 weeks)

1. Recipe format, storage and search index.
2. Wikibooks importer with ingredient parsing, step splitting, timer detection and technique matching.
3. `Cooking techniques.xlsx` converted to `techniques.json`, with sources, doneness cues and common mistakes added. Check
   the safety-related rows first: sous vide, curing, canning and ceviche.
4. Search and browse pages.

**Gate:** at least 1,000 valid recipes, each with source and licence; about 100 French or English; 30 checked by hand.

### Phase 2: Cooking MVP (3 to 4 weeks)

1. Recipe overview, prep slide, step slides and timers, all working without the assistant.
2. Scaling and unit conversion in code.
3. Chat with tools, the system prompt, and the fundamentals, French and English packs.
4. Evaluation set of about 50 questions per cuisine, run on demand.

**Gate:** one full recipe cooked using the app.

### Phase 3: Voice (2 to 3 weeks)

1. `stt` and `tts` containers, push-to-talk and instant keywords.
2. Spoken replies, sentence by sentence.
3. Hands-free listening and interruption, tested with recorded kitchen noise.

**Gate:** one recipe cooked hands-free, with the first spoken word inside the target set by the Phase 0 measurements.

### Phase 4: Polish (as time allows)

Private URL import, technique images, more cuisine packs, favourites and shopping lists, monitoring, wake word.

If time runs short, cut Phase 4 first, then hands-free mode. Phase 2 plus push-to-talk is a complete project.

## Trade-offs to accept

- **Cooking now depends on the internet and Azure.** The open recipe, steps and timers keep working in the browser if the
  connection drops; chat and search don't.
- **Azure costs money.** AI Search is the main fixed cost, which is why sharing folio_ai's service is recommended.
- **Table Storage can't search or join.** All finding goes through AI Search, and each recipe is read as one file.

## Open questions

| Question | Affects | Assumed until answered |
|---|---|---|
| Can Gusteau share folio_ai's AI Search service? | Cost, Phase 0 setup | Yes |
| Will it use the same model endpoint as folio_ai, and does that support tool calls? | Assistant design | Yes, confirmed by the Phase 0 test |
| Does the Unraid server have an NVIDIA GPU? | Whisper model size | No, use a small English model |
| Which domain or subdomain? | Cloudflare setup | Needed before the Phase 0 gate |
| Just you, or other people too? | Separate sessions and private recipes | Just you |
| Is there a course deadline? | What gets cut | None |
