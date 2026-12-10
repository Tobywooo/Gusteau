"""Import the Wikibooks Cookbook into Blob Storage, Table Storage and Azure AI Search.

Recipes:   https://huggingface.co/datasets/gossminn/wikibooks-cookbook   (CC BY-SA 4.0)
Cuisines, photos and photo licences: the Wikibooks and Wikimedia Commons APIs.

Downloads are cached in import-cache/, and recipe IDs are a hash of the source URL, so it is safe to run again.

Usage (from the repo root, with backend dependencies installed and .env filled in):
    python scripts/import_wikibooks.py --dry-run         parse only, print a quality report
    python scripts/import_wikibooks.py                   import everything
    python scripts/import_wikibooks.py --limit 50        import a small sample
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import requests

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from gusteau import parsing  # noqa: E402

CACHE = REPO / "import-cache"
ROWS = "https://datasets-server.huggingface.co/rows"
WIKI = "https://en.wikibooks.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
SESSION = requests.Session()
SESSION.headers["User-Agent"] = "gusteau-recipe-importer/1.0 (student project; https://github.com/Tobywooo/Gusteau)"

# Most specific first: a recipe gets the first label that matches.
CUISINES = ["French", "English", "British", "Scottish", "Irish", "Italian", "Spanish", "Greek", "German", "Polish", "Russian",
            "Hungarian", "Portuguese", "Swedish", "Indian", "Pakistani", "Bangladeshi", "Chinese", "Japanese", "Korean", "Thai",
            "Vietnamese", "Indonesian", "Filipino", "Malaysian", "Mexican", "Brazilian", "Peruvian", "Caribbean", "Jamaican",
            "Cajun", "Nigerian", "Ghanaian", "Ethiopian", "Moroccan", "Egyptian", "South African", "Kenyan", "Cameroonian",
            "Turkish", "Lebanese", "Iranian", "Israeli", "Jewish", "Australian", "Canadian", "American"]
ALLOWED_LICENCES = re.compile(r"^(cc[ -]?by|cc0|public domain|pd|gfdl|fal|attribution)", re.I)


def get_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    for attempt in range(6):
        resp = SESSION.get(url, params=params, timeout=60)
        if resp.status_code in (429, 500, 502, 503, 504):
            time.sleep(min(60, int(resp.headers.get("Retry-After") or 0) or 3 * 2**attempt))
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"{url} kept failing")


def cached(name: str, build):
    path = CACHE / name
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    data = build()
    CACHE.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"  saved {name}")
    return data


def fetch_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    while True:
        data = get_json(ROWS, {"dataset": "gossminn/wikibooks-cookbook", "config": "default", "split": "main",
                               "offset": len(rows), "length": 100})
        rows += [row["row"]["recipe_data"] for row in data["rows"]]
        if not data["rows"] or len(rows) >= data["num_rows_total"]:
            return rows


def wiki_query(url: str, params: dict[str, Any]):
    """Yield each page of a MediaWiki query, following continuation."""
    params = {"action": "query", "format": "json", "formatversion": 2, "maxlag": 5, **params}
    extra: dict[str, Any] = {}
    while True:
        data = get_json(url, {**params, **extra})
        yield data.get("query", {})
        if "continue" not in data:
            return
        extra = data["continue"]


def fetch_cuisines() -> dict[str, str]:
    labels: dict[str, str] = {}
    for cuisine in CUISINES:
        for page in wiki_query(WIKI, {"list": "categorymembers", "cmtitle": f"Category:{cuisine} recipes", "cmlimit": 500,
                                      "cmtype": "page"}):
            for member in page.get("categorymembers", []):
                labels.setdefault(member["title"], cuisine)
    return labels


def fetch_images() -> dict[str, dict[str, str]]:
    """Page title -> photo, only where Commons states an open licence."""
    files: dict[str, str] = {}
    for page in wiki_query(WIKI, {"generator": "categorymembers", "gcmtitle": "Category:Recipes with images", "gcmlimit": 50,
                                  "prop": "pageimages", "piprop": "name", "pilimit": 50}):
        for item in page.get("pages", []):
            if item.get("pageimage"):
                files[item["title"]] = item["pageimage"].replace("_", " ")
    info: dict[str, dict[str, str]] = {}
    names = sorted(set(files.values()))
    for start in range(0, len(names), 50):
        for page in wiki_query(COMMONS, {"titles": "|".join(f"File:{n}" for n in names[start : start + 50]), "prop": "imageinfo",
                                         "iiprop": "url|extmetadata", "iiurlwidth": 1280,
                                         "iiextmetadatafilter": "LicenseShortName|Artist"}):
            for item in page.get("pages", []):
                if not item.get("imageinfo"):
                    continue
                image = item["imageinfo"][0]
                meta = image.get("extmetadata", {})
                licence = meta.get("LicenseShortName", {}).get("value", "")
                if not ALLOWED_LICENCES.match(licence):
                    continue
                artist = html.unescape(re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")))
                info[item["title"].removeprefix("File:")] = {
                    "url": (image.get("thumburl") or image["url"]).split("?")[0], "source_url": image["descriptionurl"],
                    "licence": licence, "author": " ".join(artist.split())[:120] or "Unknown author",
                }
    return {title: info[name] for title, name in files.items() if name in info}


def page_title(url: str) -> str:
    return unquote(url.split("/wiki/", 1)[-1]).replace("_", " ")


def course_of(category: str | None) -> str:
    match = re.search(r"Category:(.+?)_recipes", category or "")
    name = unquote(match.group(1)).replace("_", " ") if match else ""
    return "" if name in CUISINES or name.endswith(("African", "European", "Asian")) else name


def summarise(title: str, cuisine: str, course: str, intro: str, ingredients: list[dict[str, Any]]) -> str:
    if intro:
        short = re.match(r"(.{40,260}?[.!?])(?:\s|$)", intro)
        if short or len(intro) <= 240:
            return short.group(1) if short else intro
        return intro[:240].rsplit(" ", 1)[0] + "…"
    names = [i["item"].lower() for i in ingredients if len(i["item"]) < 32][:4]
    return f"{' '.join(x for x in (cuisine, course.lower()) if x).capitalize() or 'Recipe'} made with {', '.join(names)}."


def transform(row: dict[str, Any], cuisines: dict[str, str], images: dict[str, dict[str, str]]) -> dict[str, Any]:
    box = row.get("infobox") or {}
    title = page_title(row["url"])
    body = parsing.build_recipe(row["text_lines"])
    cuisine, course, image = cuisines.get(title, ""), course_of(box.get("category")), images.get(title)
    minutes, servings = parsing.parse_duration(box.get("time")), parsing.parse_servings(box.get("servings"))
    difficulty = box.get("difficulty")
    return {
        "id": hashlib.md5(row["url"].encode()).hexdigest(),
        "title": row["title"], "summary": summarise(row["title"], cuisine, course, body["intro"], body["ingredients"]),
        "cuisine": cuisine, "course": course, "servings": servings, "yield_text": box.get("servings") or "",
        "total_minutes": minutes, "difficulty": difficulty if isinstance(difficulty, int) else None, "image": image,
        "source_name": "Wikibooks Cookbook", "source_url": row["url"], "author": "Wikibooks contributors",
        "licence": "CC BY-SA 4.0", **body,
    }


def search_document(recipe: dict[str, Any], vector: list[float]) -> dict[str, Any]:
    featured = (4 * bool(recipe["image"]) + 2 * bool(recipe["total_minutes"]) + bool(recipe["servings"])
                + 3 * (recipe["cuisine"] in ("French", "English", "British")))
    return {
        "id": recipe["id"], "title": recipe["title"], "summary": recipe["summary"],
        "ingredients": ", ".join(i["item"] for i in recipe["ingredients"]), "cuisine": recipe["cuisine"],
        "course": recipe["course"], "total_minutes": recipe["total_minutes"], "servings": recipe["servings"],
        "step_count": len(recipe["steps"]), "image_url": (recipe["image"] or {}).get("url", ""), "featured": featured,
        "content_vector": vector,
    }


def embed_text(recipe: dict[str, Any]) -> str:
    return (f"{recipe['title']}. {recipe['cuisine']} {recipe['course']}. {recipe['summary']} "
            f"Ingredients: {', '.join(i['item'] for i in recipe['ingredients'])}")[:1500]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    rows = cached("rows.json", fetch_rows)
    cuisines = cached("cuisines.json", fetch_cuisines)
    images = cached("images.json", fetch_images)
    print(f"{len(rows)} pages, {len(cuisines)} cuisine labels, {len(images)} openly licensed photos")

    recipes: dict[str, dict[str, Any]] = {}
    raw: dict[str, dict[str, Any]] = {}
    rejected: collections.Counter[str] = collections.Counter()
    for row in rows:
        try:
            recipe = transform(row, cuisines, images)
        except ValueError as exc:
            rejected[str(exc)] += 1
            continue
        recipes[recipe["id"]], raw[recipe["id"]] = recipe, row

    everything = list(recipes.values())
    by_cuisine = collections.Counter(r["cuisine"] for r in everything)
    print(f"{len(everything)} valid recipes; rejected: {dict(rejected)}")
    print(f"photo {sum(bool(r['image']) for r in everything)}, time {sum(bool(r['total_minutes']) for r in everything)}, "
          f"servings {sum(bool(r['servings']) for r in everything)}, "
          f"with a timer {sum(any(s['timers'] for s in r['steps']) for r in everything)}")
    print("cuisines:", by_cuisine.most_common(14))
    if args.dry_run:
        return

    from gusteau import model_api
    from gusteau.context import get_context

    ctx = get_context()
    order = sorted(everything, key=lambda r: (r["cuisine"] not in ("French", "English", "British"), not r["image"], r["title"]))
    if args.limit:
        order = order[: args.limit]
    started = time.time()
    for start in range(0, len(order), 64):
        batch = order[start : start + 64]
        vectors = model_api.embed(ctx.settings, [embed_text(r) for r in batch])
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda r: ctx.store.save_recipe(r, raw[r["id"]]), batch))
        ctx.index.upload([search_document(r, v) for r, v in zip(batch, vectors, strict=True)])
        print(f"  {start + len(batch)}/{len(order)} imported ({time.time() - started:.0f} s)", flush=True)


if __name__ == "__main__":
    main()
