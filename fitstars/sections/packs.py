"""Courses and programs ("packs") and their trainings.

List: POST /courses/filtered → courses[] | POST /programs/filter → packs[].
Detail: GET /<section>/<slug> → course|pack; POST /<section>/<slug>/trainings → trainings[];
GET /<section>/<slug>/trainings/<id> → training.
"""

from config import LIMIT_ITEMS, SITE_URL
from fitstars.html import clean_html
from fitstars.models import Normalised, image_specs, url_of, video_spec

LISTS = {"courses": ("/courses/filtered", "courses"), "programs": ("/programs/filter", "packs")}


def _name(v) -> str:
    return (v or {}).get("name", "") if isinstance(v, dict) else str(v or "")


def _duration(t: dict) -> str:
    s = t.get("duration_string") or ""
    if not s and t.get("duration"):
        s = f"{int(t['duration']) // 60} мин"
    return s


def _people(trainers) -> list[dict]:
    return [{"name": " ".join(x for x in (p.get("name"), p.get("surname")) if x),
             "avatar": url_of(p.get("avatar"))} for p in trainers or []]


def _inventory(inv) -> list[dict]:
    return [{"name": i.get("name", ""), "image": url_of(i.get("image"))} for i in inv or []]


def training_card(t: dict) -> dict:
    return {
        "id": str(t.get("training_id")),
        "title": (t.get("title") or "").strip(),
        "image": url_of(t.get("image")) or url_of(t.get("preview")),
        "meta": " · ".join(x for x in (_duration(t), _name(t.get("level")), _name(t.get("type"))) if x),
    }


def normalise_pack(raw: dict) -> Normalised:
    p, trainings = raw["pack"], raw.get("trainings") or []
    description, desc_images = clean_html(p.get("description"))
    card = url_of(p.get("avatar")) or url_of(p.get("image"))
    banner = url_of(p.get("banner_pic")) or url_of(p.get("image")) or card
    level = _name(p.get("level"))
    count = p.get("trainings_count") or len(trainings)
    cards = [training_card(t) for t in trainings]
    data = {
        "title": (p.get("title") or p.get("name") or "").strip(),
        "subtitle": " · ".join(x for x in (level, f"{count} тренировок" if count else "") if x),
        "card_image": card,
        "banner": banner,
        "banner_color": p.get("banner_color") or "",
        "level": level,
        "description": description,
        "categories": [c.get("title") or c.get("name", "") for c in p.get("categories") or []],
        "trainers": _people(p.get("trainers")),
        "inventory": _inventory(p.get("inventory")),
        "blocks": [{"title": b.get("title", ""), "points": [x.get("name", "") for x in b.get("list") or []]}
                   for b in p.get("pack_blocks") or []],
        "trainings_count": count,
        "trainings": cards,
    }
    video = video_spec((p.get("kinescope") or {}).get("hls_url"), p.get("video"))
    data["video"] = video["id"] if video else ""
    assets = image_specs([card, banner] + desc_images + [x["avatar"] for x in data["trainers"]]
                         + [x["image"] for x in data["inventory"]] + [c["image"] for c in cards])
    if video:
        assets.append(video)
    return data, assets


def _steps(steps) -> list[str]:
    out = []
    for s in steps or []:
        if isinstance(s, dict):
            s = s.get("description") or s.get("text") or s.get("name") or s.get("title") or ""
        if str(s).strip():
            out.append(str(s).strip())
    return out


def normalise_training(raw: dict) -> Normalised:
    t = raw.get("training", raw)
    attention, img1 = clean_html(t.get("attention"))
    description, img2 = clean_html(t.get("description"))
    steps_html, img3 = clean_html(t.get("steps_description"))
    card = training_card(t)
    v = t.get("video") or {}
    video = video_spec(v.get("hls_url"), v.get("video")) if isinstance(v, dict) else None
    data = {
        "title": card["title"],
        "subtitle": card["meta"],
        "card_image": card["image"],
        "kcal": t.get("ccal") or "",
        "attention": attention,
        "description": description,
        "steps": _steps(t.get("steps")),
        "steps_html": steps_html,
        "inventory": _inventory(t.get("inventory")),
        "video": video["id"] if video else "",
    }
    assets = image_specs([card["image"]] + img1 + img2 + img3 + [x["image"] for x in data["inventory"]])
    if video:
        assets.append(video)
    return data, assets


async def fetch_pack(api, section: str, slug: str) -> dict:
    detail = await api.get(f"/{section}/{slug}")
    pack = detail.get("pack") or detail.get("course") or detail
    trainings = (await api.post(f"/{section}/{slug}/trainings", {"page": 1})).get("trainings") or []
    return {"pack": pack, "trainings": trainings}


async def sync(run, section: str) -> None:
    path, list_key = LISTS[section]
    entries = await run.list_entries(section, path, list_key)
    keys = []
    for e in entries:
        slug = e["slug"]
        key = f"{section}/{slug}"
        keys.append(key)
        url = f"{SITE_URL}/{section}/{slug}"
        title = e.get("title") or e.get("name", "")
        if e.get("is_enabled_for_user") is False:
            run.locked(section, key, slug, url, title)
            continue
        old = run.manifest.items.get(key) or {}
        force = (old.get("data") or {}).get("trainings_count") not in (None, e.get("trainings_count"))
        item = await run.upsert(section, key, slug, url,
                                fetch=lambda slug=slug: fetch_pack(run.api, section, slug),
                                normalise=normalise_pack, title=title, force=force)
        if item.get("status") != "ok":
            continue
        cards = item["data"]["trainings"]
        if LIMIT_ITEMS:
            cards = cards[:LIMIT_ITEMS]
        for c in cards:
            tid = c["id"]
            await run.upsert(section, f"{key}/{tid}", tid, f"{url}/training/{tid}",
                             fetch=lambda slug=slug, tid=tid: run.api.get(f"/{section}/{slug}/trainings/{tid}"),
                             normalise=normalise_training, title=c["title"])
    run.set_order(section, keys)
