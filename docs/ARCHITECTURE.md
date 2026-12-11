# Architecture

Gusteau uses the same backend design as [folio_ai](https://github.com/Tobywooo/folio_ai): Azure Functions, Azure Storage,
Azure AI Search and an OpenAI-compatible model API. The front end is a React site on a home Unraid server, reached through
Cloudflare.

## The whole project

![How cooking requests, updates and recipe imports flow through Gusteau](project-flow.svg)

Speech goes to Qwen3-ASR when `ASR_MODEL` is set. If it isn't, or the model stops answering, the browser's own speech service is used.

## System

```mermaid
flowchart TB
    user(["Tablet, phone or laptop<br/>speech in and out runs in the browser"])
    cf["Cloudflare<br/>Access login + Tunnel"]

    subgraph unraid["Unraid server"]
        web["gusteau-web container (Caddy)<br/>React site + /api proxy"]
    end

    subgraph fa["Azure Function App (Python 3.13)"]
        api["function_app.py<br/>HTTP routes, streamed chat"]
        agent["agent.py + tools.py<br/>assistant"]
        rec["recipes.py + units.py<br/>search, scaling, conversion"]
    end

    subgraph az["Azure data services"]
        srch[("AI Search<br/>index gusteau-recipes")]
        blob[("Blob Storage<br/>recipe JSON")]
        tbl[("Table Storage<br/>recipes, sessions, messages")]
    end

    llm["Model API<br/>qwen3.8-27b, qwen3-embedding"]

    user -- HTTPS --> cf --> web
    web -- "/api + function key" --> api
    api --> agent --> rec
    api --> rec
    agent --> llm
    rec --> srch & blob & llm
    api --> tbl
```

**The function key never reaches the browser.** The browser only calls its own address. Caddy adds the key and forwards the
request to Azure, so there is no cross-origin setup either.

## One spoken question

```mermaid
sequenceDiagram
    participant C as Cook
    participant B as Browser
    participant W as Caddy
    participant F as Function App
    participant M as Model API

    C->>B: "Next"
    B-->>C: Shows and reads the next step (no server call)
    C->>B: "Chef, double it, and is this hot enough?"
    B->>W: POST /api/sessions/{id}/chat (question, recipe, step, scale, timers)
    W->>F: adds x-functions-key
    F->>M: prompt + recipe + tools
    M-->>F: tool call scale_recipe(2)
    F-->>B: action: set_scale 2
    F->>M: tool result
    M-->>F: reply, word by word
    F-->>B: text events
    B-->>C: Speaks each sentence as soon as it is complete
```

## Design decisions

| Decision | Why |
|---|---|
| The browser owns the current step, timers and scale | "Next" is instant, and cooking continues if Azure or the model is down. Progress is saved to the server so it can be resumed. |
| Touch, voice and the assistant all change the screen through one function | The three can't disagree. The assistant can do what the buttons do and nothing more. |
| Server-sent events, not WebSockets | Replies only stream one way, and Azure Functions supports this directly. |
| Amounts are calculated in code, not by the model | Scaling and unit conversion must be exact. |
| Simple commands skip the second model call | A timer or a page turn already has a known result, so it responds in about half the time. |
| Earlier tool calls are replayed to the model | Without them the model began claiming "Done, it's doubled" without doing it. |
| One search document per recipe, not chunks | Recipes are short and the screen needs the whole recipe. |
| The site records short clips and sends them to Qwen3-ASR through the backend | Voice works in any modern browser, recordings only go to our own servers, and the model's key stays hidden. |
| The browser's speech service is the fallback | Voice keeps working if the speech model is down or its graphics card is being replaced. |
| Speech is detected by loudness compared with the background | It adapts to a fan or hob and needs no extra download. A sudden noise can still produce a clip, which is ignored unless it sounds like a request. |

## The assistant

`agent.py` builds the prompt from the persona, kitchen fundamentals (including USDA temperatures and high-risk topics), a
French or English cuisine pack when relevant, and the open recipe with the cook's current step. The model then answers or
calls a tool, for at most three rounds.

| Tools that look things up | Tools that change the screen |
|---|---|
| `search_recipes`, `lookup_technique`, `convert_units`, `find_substitute` | `open_recipe`, `goto_step`, `next_step`, `prev_step`, `start_timer`, `cancel_timer`, `scale_recipe` |

## Data

| Data | Where | Key |
|---|---|---|
| Full recipe | Blob `recipes/<id>.json` | MD5 of the source URL, so importing twice updates |
| Original source record | Blob `recipes-raw/<id>.json` | Same |
| Recipe list entry | Table `gusteaurecipes` | Same |
| Search document with one vector | AI Search `gusteau-recipes` | Same |
| Session: recipe, step, scale, timers | Table `gusteausessions` | Partition = hashed sign-in email |
| Conversation | Table `gusteaumessages` | Partition = session |
| Techniques, substitutions, densities | JSON in `backend/gusteau/data/` | Versioned in git |

For development, `AZURE_STORAGE_CONNECTION_STRING=local` swaps Azure Storage for files in `.localdata/`.

## CI/CD

```mermaid
flowchart LR
    pr["Pull request"] --> ci["ci.yml<br/>lint, tests, build, image test"]
    main["Push to main"] --> be["deploy-backend.yml<br/>test, package, sync settings,<br/>deploy, health check"]
    main --> img["build-web.yml<br/>test, build and test image"]
    be -- "OpenID Connect" --> az["Azure Function App"]
    img --> ghcr["GitHub container registry"]
    unraid["Unraid: update.sh<br/>every 5 minutes"] -- pulls --> ghcr
    unraid --> web["gusteau-web<br/>goes back if unhealthy"]
```

Unraid pulls updates instead of running a GitHub runner, because this repository is public and a stranger's pull request
could otherwise run code on the home network.

## Security

- The site sits behind a Cloudflare Access login. The container's port is also reachable on the home network without one.
- Secrets live in GitHub secrets, the Function App's settings and Unraid's `.env`. None are in the code or the image.
- Sessions are separated by a hash of the Cloudflare sign-in email.
- Recipe IDs are validated before they're used in a path, search filters are escaped, and request bodies are limited.
- A content security policy only allows the site's own scripts and Wikimedia photos.

## Limits

- **Without the speech model, Chrome and Edge send microphone audio to Google or Microsoft** to recognise it, and Firefox is
  typing only.
- With the speech model, a spoken "next" has to be transcribed first, so it isn't instant like the button.
- Gusteau doesn't listen while he's speaking, so stopping him mid-sentence takes a tap.
- Amounts written inside a step ("add 2 cups of wine") aren't scaled, only the ingredient list is. The screen says so.
- Only about a third of recipes list servings or a time. The rest can be scaled by ×½ and ×2, and say "Time not listed".
- Allergens and safety notes are found by key words and can miss things.
- Photos load from Wikimedia, so they need an internet connection.
