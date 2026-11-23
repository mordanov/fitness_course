"""Recipes: POST /recipes (list) → GET /recipes/<slug> → recipe."""

from config import SITE_URL
from fitstars.models import Normalised, image_specs, url_of, video_spec

SECTION = "recipes"


def _num(v) -> str:
    if v in (None, ""):
        return ""
    f = float(v)
    return str(int(f)) if f.is_integer() else f"{f:.1f}".replace(".", ",")


def _nutrition(d: dict | None) -> dict:
    d = d or {}
    return {k: _num(d.get(src)) for k, src in
            (("kcal", "ccal"), ("protein", "protein"), ("fat", "fat"), ("carbs", "carbon"))}


def normalise(raw: dict) -> Normalised:
    r = raw.get("recipe", raw)
    image = url_of(r.get("page_image")) or url_of(r.get("image"))
    card = url_of(r.get("image")) or image
    kind = (r.get("type") or {}).get("name", "")
    cook = str(r.get("cook_time") or "").strip()
    steps = []
    for i, s in enumerate(sorted(r.get("steps") or [], key=lambda s: s.get("step_order") or 0), 1):
        steps.append({"n": i, "text": (s.get("description") or "").strip(),
                      "image": url_of(s.get("gcore_image_link")) or url_of(s.get("step_image"))})
    ingredients = [{"name": (g.get("name") or "").strip(),
                    "amount": " ".join(x for x in (str(g.get("weight") or "").strip(),
                                                   (g.get("unit") or "").strip()) if x)}
                   for g in r.get("ingredients") or []]
    video = video_spec((r.get("kinescope") or {}).get("hls_url"), r.get("video_link"))
    data = {
        "title": (r.get("name") or "").strip(),
        "subtitle": " · ".join(x for x in (kind, f"{cook} мин" if cook else "") if x),
        "card_image": card,
        "image": image,
        "type": kind,
        "cook_time": cook,
        "servings": r.get("servings_number") or "",
        "portion_weight": r.get("portion_wight") or "",
        "portion": _nutrition(r.get("portion")),
        "per100": _nutrition(r.get("100_gr")),
        "ingredients": ingredients,
        "steps": steps,
        "video": video["id"] if video else "",
    }
    assets = image_specs([card, image] + [s["image"] for s in steps])
    if video:
        assets.append(video)
    return data, assets


async def sync(run) -> None:
    entries = await run.list_entries(SECTION, "/recipes", "recipes")
    keys = []
    for e in entries:
        slug = e["slug"]
        key = f"{SECTION}/{slug}"
        keys.append(key)
        await run.upsert(SECTION, key, slug, f"{SITE_URL}/recipes/{slug}",
                         fetch=lambda slug=slug: run.api.get(f"/recipes/{slug}"),
                         normalise=normalise, title=e.get("name", ""))
    run.set_order(SECTION, keys)
