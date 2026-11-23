"""Blog: POST /blog/posts (list) → GET /blog/posts/<category>/<slug> → post."""

from config import SITE_URL
from fitstars.html import clean_html
from fitstars.models import Normalised, image_specs, url_of

SECTION = "blog"


def category_slug(entry: dict) -> str:
    main = entry.get("main_category") or {}
    if main.get("slug"):
        return main["slug"]
    cats = entry.get("categories") or []
    return cats[0].get("slug", "") if cats else ""


def normalise(raw: dict) -> Normalised:
    p = raw.get("post", raw)
    html, body_images = clean_html(p.get("content"))
    card = url_of(p.get("featured_image")) or url_of(p.get("page_image"))
    image = url_of(p.get("page_image")) or card
    category = (p.get("main_category") or {}).get("name", "")
    minutes = str(p.get("time_to_read") or "").strip()
    user = p.get("user") or {}
    data = {
        "title": (p.get("title") or "").strip(),
        "subtitle": " · ".join(x for x in (category, f"{minutes} мин чтения" if minutes else "") if x),
        "card_image": card,
        "image": image,
        "category": category,
        "date": (p.get("date") or "")[:10],
        "author": " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x),
        "toc": [{"id": t.get("id", ""), "name": t.get("name", "")}
                for t in p.get("table_of_contents") or [] if t.get("id")],
        "html": html,
    }
    return data, image_specs([card, image] + body_images)


async def sync(run) -> None:
    entries = await run.list_entries(SECTION, "/blog/posts", "posts")
    keys = []
    for e in entries:
        slug, cat = e["slug"], category_slug(e)
        key = f"{SECTION}/{slug}"
        keys.append(key)
        await run.upsert(SECTION, key, slug, f"{SITE_URL}/blog/{cat}/{slug}",
                         fetch=lambda slug=slug, cat=cat: run.api.get(f"/blog/posts/{cat}/{slug}"),
                         normalise=normalise, title=e.get("title", ""))
    run.set_order(SECTION, keys)
