"""Gusteau HTTP API (Azure Functions, Python v2 programming model, with HTTP streaming).

All routes are under /api and require a function key (header `x-functions-key`) when deployed. The site's web server adds
the key, so browsers never see it.

GET    /health                           configuration and connectivity check
GET    /recipes?q=&cuisine=&course=&max_minutes=&skip=    search, or browse when q is empty
GET    /recipes/{id}?servings= | ?scale=  full recipe with scaled amounts
GET    /facets                           cuisines and courses with counts
GET    /techniques/{name}                technique reference card
POST   /transcribe        WAV audio in the body       speech to text, up to 30 seconds
POST   /sessions          {recipe_id?, step?, scale?, timers?}    start a session
GET    /sessions/{id}                    resume a session
PATCH  /sessions/{id}     {recipe_id?, step?, scale?, timers?}    save progress
GET    /sessions/{id}/messages           transcript
POST   /sessions/{id}/chat  {question, recipe_id?, step?, scale?, timers?}    reply as server-sent events
"""

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable, Iterator
from typing import Any

import azure.functions as func
from azurefunctions.extensions.http.fastapi import JSONResponse, Request, Response, StreamingResponse

from gusteau import agent, model_api, recipes
from gusteau.context import get_context
from gusteau.errors import GusteauError, NotFoundError, ValidationError
from gusteau.storage import check_id

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)
log = logging.getLogger("gusteau")
MAX_AUDIO_BYTES = 1_000_000  # about 30 seconds of 16 kHz mono
logging.getLogger("azure").setLevel(logging.WARNING)


def api(handler: Callable[[Request, dict[str, Any]], Any]):
    """Run a blocking handler off the event loop; turn results into JSON and exceptions into JSON errors."""

    async def wrapper(req: Request) -> Response:
        try:
            body: dict[str, Any] = {}
            if (req.headers.get("content-type") or "").startswith("audio/"):
                body = {"audio": await req.body()}
            elif req.method in ("POST", "PATCH"):
                try:
                    body = json.loads(await req.body() or b"{}")
                except ValueError as exc:
                    raise ValidationError("Request body must be JSON.") from exc
                if not isinstance(body, dict):
                    raise ValidationError("Request body must be a JSON object.")
            result = await asyncio.to_thread(handler, req, body)
            return result if isinstance(result, Response) else JSONResponse(result)
        except GusteauError as exc:
            if exc.status_code >= 500:
                log.error("%s: %s", type(exc).__name__, exc)
            return JSONResponse({"error": str(exc)}, status_code=exc.status_code)
        except Exception:
            log.exception("Unhandled error in %s", handler.__name__)
            return JSONResponse({"error": "Internal server error."}, status_code=500)

    # Not functools.wraps: the Functions host reads the signature and must see the single `req` argument.
    wrapper.__name__ = handler.__name__
    wrapper.__doc__ = handler.__doc__
    return wrapper


def _user(req: Request) -> str:
    """A stable partition key for the person signed in through Cloudflare Access."""
    email = (req.headers.get("cf-access-authenticated-user-email") or "local").strip().lower()
    return hashlib.sha256(email.encode()).hexdigest()[:32]


def _int(req: Request, name: str) -> int | None:
    raw = (req.query_params.get(name) or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"{name} must be a whole number.") from exc


def _progress(body: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        if "recipe_id" in body:
            out["recipe_id"] = check_id(body["recipe_id"], "recipe id") if body["recipe_id"] else ""
        if "step" in body:
            out["step"] = max(0, min(int(body["step"]), 100))
        if "scale" in body:
            out["scale"] = min(max(float(body["scale"]), 0.1), 20.0)
        if "timers" in body:
            out["timers"] = [{"id": str(t["id"])[:40], "label": str(t["label"])[:40], "ends_at": float(t["ends_at"])}
                             for t in list(body["timers"])[:20]]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError("Invalid session fields.") from exc
    return out


@app.route(route="health", methods=["GET"])
@api
def health(req, body):
    settings = get_context().settings
    return {"status": "ok", "index": settings.search_index_name, "llm_model": settings.llm_model,
            "embedding_model": settings.embedding_model, "retrieval_mode": settings.retrieval_mode, "speech": bool(settings.asr_model)}


@app.route(route="recipes", methods=["GET"])
@api
def search_recipes(req, body):
    query = req.query_params
    return recipes.search(get_context(), query.get("q") or "", query.get("cuisine") or "", query.get("course") or "",
                          _int(req, "max_minutes"), _int(req, "top") or 24, _int(req, "skip") or 0)


@app.route(route="recipes/{recipe_id}", methods=["GET"])
@api
def get_recipe(req, body):
    recipe = get_context().store.get_recipe(req.path_params["recipe_id"])
    try:
        factor = float(req.query_params["scale"]) if req.query_params.get("scale") else None
    except ValueError as exc:
        raise ValidationError("scale must be a number.") from exc
    return recipes.scale(recipe, _int(req, "servings"), factor)


@app.route(route="facets", methods=["GET"])
@api
def facets(req, body):
    return get_context().index.facets()


@app.route(route="techniques/{name}", methods=["GET"])
@api
def get_technique(req, body):
    found = recipes.find_technique(req.path_params["name"])
    if not found:
        raise NotFoundError("No entry for that technique.")
    return found


@app.route(route="transcribe", methods=["POST"])
@api
def transcribe(req, body):
    settings = get_context().settings
    audio = body.get("audio", b"")
    if not settings.asr_model:
        raise NotFoundError("Speech recognition isn't set up on the server.")
    if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise ValidationError("Send the recording as WAV audio.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise ValidationError("That recording is too long.")
    return {"text": model_api.transcribe(settings, audio)}


@app.route(route="sessions", methods=["POST"])
@api
def create_session(req, body):
    fields = {"recipe_id": "", "step": 0, "scale": 1.0, "timers": [], **_progress(body)}
    return JSONResponse(get_context().store.create_session(_user(req), fields), status_code=201)


@app.route(route="sessions/{session_id}", methods=["GET"])
@api
def get_session(req, body):
    return get_context().store.get_session(_user(req), req.path_params["session_id"])


@app.route(route="sessions/{session_id}", methods=["PATCH"])
@api
def update_session(req, body):
    return get_context().store.update_session(_user(req), req.path_params["session_id"], _progress(body))


@app.route(route="sessions/{session_id}/messages", methods=["GET"])
@api
def list_messages(req, body):
    ctx = get_context()
    ctx.store.get_session(_user(req), req.path_params["session_id"])
    return ctx.store.list_messages(req.path_params["session_id"])


@app.route(route="sessions/{session_id}/chat", methods=["POST"])
@api
def chat(req, body):
    events = agent.chat(get_context(), _user(req), req.path_params["session_id"], body)

    def stream() -> Iterator[str]:
        for event in events:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
