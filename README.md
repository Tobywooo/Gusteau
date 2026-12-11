# Gusteau

A hands-free cooking assistant. Gusteau walks you through real recipes one step at a time, reads each step aloud, runs your
timers, and answers questions while your hands are busy.

- **3,756 recipes** from the Wikibooks Cookbook, searchable by dish, ingredient, cuisine, course and time
- **Cook mode** with one large step per screen, the ingredients that step needs, and one-tap timers
- **Voice:** say "next", "go back" or "repeat that", or ask "Chef, how do I know when it's done?"
- **An assistant that acts:** it finds recipes, changes steps, sets timers, scales amounts and suggests swaps
- **Food safety built in:** USDA temperatures, warnings on risky recipes, and firm answers on topics like home canning
- Picks up where you left off, even after closing the tab

## How it works

```
Browser ──▶ Cloudflare (login) ──▶ Unraid: React site + proxy ──▶ Azure Function App (Python)
                                                                    ├─ Azure AI Search   finds recipes
                                                                    ├─ Blob + Table      stores recipes and sessions
                                                                    └─ Model API         answers and calls tools
```

![How cooking requests, updates and recipe imports flow through Gusteau](docs/project-flow.svg)

Speech goes to Qwen3-ASR when `ASR_MODEL` is set. If it isn't, or the model stops answering, the browser's own speech service is used.

The backend follows the same design as [folio_ai](https://github.com/Tobywooo/folio_ai). See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for diagrams, design decisions and limits.

## Project structure

```
backend/                 Azure Function App
  function_app.py        HTTP routes
  gusteau/               assistant, tools, recipe search, scaling, storage
    prompts/             persona, kitchen fundamentals, French and English packs
    data/                techniques, substitutions, ingredient densities
  tests/
frontend/                React + TypeScript site, with its Dockerfile and Caddyfile
scripts/                 recipe importer, technique converter, local start script
eval/                    49 questions run against the real model, and the latest results
deploy/                  Unraid install and update script, image test
docs/                    architecture, setup, data sources, original plan
.github/workflows/       CI and deployment
```

## Run it locally

Needs Python 3.13, Node 24 and
[Azure Functions Core Tools v4](https://learn.microsoft.com/azure/azure-functions/functions-run-local).

1. Copy `.env.example` to `.env` and fill in the Search, LLM and embedding settings. Set
   `AZURE_STORAGE_CONNECTION_STRING=local` to keep data in a local folder instead of Azure Storage.
2. Install the backend and import recipes (`--limit 100` is enough to try it):

   ```powershell
   py -3.13 -m venv backend\.venv
   backend\.venv\Scripts\pip install -r backend\requirements.txt -r backend\requirements-dev.txt
   copy backend\local.settings.example.json backend\local.settings.json
   backend\.venv\Scripts\python scripts\import_wikibooks.py --limit 100
   ```

3. Start the backend, then the site in a second terminal:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\dev-backend.ps1
   ```

   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```

4. Open http://127.0.0.1:5173 in Chrome or Edge. If you call the backend directly, use `127.0.0.1`, because `localhost` can
   add a long delay on Windows.

## Test it

| What | Command |
|---|---|
| Backend tests | `cd backend` then `.venv\Scripts\python -m pytest` |
| Site tests | `cd frontend` then `npm test` |
| Every route against a running backend | `backend\.venv\Scripts\python backend\tests\smoke_local.py` |
| Assistant quality against the real model | `backend\.venv\Scripts\python eval\run_eval.py` |

The latest evaluation passed 49 of 49 questions, with a first response after 1.0 second (median). See
[eval/results.md](eval/results.md).

## Deploy it

Follow [docs/SETUP.md](docs/SETUP.md) once. After that:

| Workflow | Runs on | Does |
|---|---|---|
| `ci.yml` | Pull requests | Lint, tests, builds and a test of the site image. Needs no secrets. |
| `deploy-backend.yml` | Push to `main` that changes `backend/` | Tests, deploys to Azure and checks the app is healthy |
| `build-web.yml` | Push to `main` that changes `frontend/` | Tests and publishes the site image, which Unraid pulls within minutes |
| `import-recipes.yml` | By hand | Loads the recipes into Azure |

## Recipes and licences

Recipes come from the [Wikibooks Cookbook](https://en.wikibooks.org/wiki/Cookbook:Table_of_Contents) under CC BY-SA 4.0, with
credit on every recipe page. Details are in [docs/data-sources.md](docs/data-sources.md).

Recipes are community-written and untested, and allergen and safety notes are detected automatically. Check your labels and
use a thermometer.
