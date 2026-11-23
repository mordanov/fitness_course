"""Sanitise HTML from the API and rewrite image/link URLs at render time."""

import re
from typing import Callable
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from config import SITE_URL
from fitstars.models import url_of

_TWIG = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)
_DROP = ("script", "style", "form", "noscript", "button", "input", "svg", "link", "meta")


def _youtube_link(src: str) -> str:
    m = re.search(r"(?:embed/|v=|youtu\.be/)([\w-]{6,})", src)
    return f"https://www.youtube.com/watch?v={m.group(1)}" if m else src


def clean_html(html: str | None) -> tuple[str, list[str]]:
    """Strip Twig placeholders and unsafe/interactive tags. Returns (html, image urls)."""
    if not html:
        return "", []
    soup = BeautifulSoup(_TWIG.sub("", html), "html.parser")
    for tag in soup.find_all(_DROP):
        tag.decompose()
    for frame in soup.find_all("iframe"):
        src = url_of(frame.get("src") or "")
        if "youtube" in src or "youtu.be" in src:
            a = soup.new_tag("a", href=_youtube_link(src))
            a.string = "Видео на YouTube"
            p = soup.new_tag("p")
            p.append(a)
            frame.replace_with(p)
        else:
            frame.decompose()
    images = []
    for img in soup.find_all("img"):
        for attr in ("srcset", "sizes", "loading", "data-src", "data-srcset"):
            img.attrs.pop(attr, None)
        src = url_of(urljoin(SITE_URL + "/", img.get("src") or ""))
        if not src:
            img.decompose()
            continue
        img["src"] = src
        images.append(src)
    for p in soup.find_all("p"):
        if not p.get_text(strip=True) and not p.find(["img", "a", "br"]):
            p.decompose()
    return str(soup).strip(), list(dict.fromkeys(images))


def rewrite_html(html: str, image_url: Callable[[str], str],
                 link_url: Callable[[str], str | None]) -> str:
    """Point images at S3 and fitstars.ru links at local pages; open other links in a new tab."""
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for img in soup.find_all("img"):
        img["src"] = image_url(img.get("src", ""))
        img["loading"] = "lazy"
    for a in soup.find_all("a", href=True):
        href = urljoin(SITE_URL + "/", a["href"])
        host = urlparse(href).hostname or ""
        local = link_url(href) if host.endswith("fitstars.ru") else None
        if local:
            a["href"] = local
            a.attrs.pop("target", None)
        else:
            a["href"] = href
            a["target"] = "_blank"
            a["rel"] = "noopener"
    return str(soup)
