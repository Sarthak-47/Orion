"""Opening websites and searches in your browser (Tier 1, needs the internet switch).

- Only http(s) web addresses are opened: never files, scripts or other app links.
- Searches open the results page (YouTube, Google, Wikipedia) or Spotify's search; ORION doesn't
  read the pages itself yet (that's web search, later).
- The address is a "sensitive" argument: if it came from a file or the screen instead of from you,
  the gatekeeper asks for your confirmation first.
"""

from __future__ import annotations

import os
import re
import sys
import webbrowser
from urllib.parse import quote_plus, urlparse

# Well-known sites by name, so "open youtube" works without an address.
SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "wikipedia": "https://en.wikipedia.org",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.in",
    "linkedin": "https://www.linkedin.com",
    "whatsapp": "https://web.whatsapp.com",
    "instagram": "https://www.instagram.com",
    "x": "https://x.com",
    "twitter": "https://x.com",
    "reddit": "https://www.reddit.com",
    "stack overflow": "https://stackoverflow.com",
    "maps": "https://www.google.com/maps",
    "google maps": "https://www.google.com/maps",
}

SEARCH = {
    "youtube": "https://www.youtube.com/results?search_query={}",
    "google": "https://www.google.com/search?q={}",
    "web": "https://www.google.com/search?q={}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
    "maps": "https://www.google.com/maps/search/{}",
    "amazon": "https://www.amazon.in/s?k={}",
}

_DOMAIN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$", re.I)
# Real web endings, so a file name like "notes.txt" or "report.pdf" is never taken for a website.
TLDS = {
    "com", "in", "org", "net", "io", "dev", "ai", "co", "edu", "gov", "app", "me", "tv", "uk", "us",
    "info", "xyz", "gg", "so", "ly", "to", "fm", "news", "tech", "site", "online", "store", "blog", "page",
}  # fmt: skip


def looks_like_site(text: str) -> bool:
    host = text.strip().lower().split("/")[0]
    return bool(_DOMAIN.match(host)) and host.rsplit(".", 1)[-1] in TLDS


def to_url(site: str) -> str | None:
    """A safe https/http URL for a site name or address, or None if it isn't a plain web address."""
    site = site.strip().strip("\"'")
    known = SITES.get(site.lower().removesuffix(".com").strip())
    if known:
        return known
    if "://" not in site:
        if not looks_like_site(site):
            return None
        site = "https://" + site
    parsed = urlparse(site)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or not _DOMAIN.match(parsed.hostname):
        return None  # no file:, javascript:, data:, ms-settings: or other links
    if parsed.username or parsed.password:
        return None  # "https://user:pass@..." is a classic trick address
    return site


def _open(url: str) -> None:
    if sys.platform == "win32" and url.startswith("spotify:"):
        os.startfile(url)  # noqa: S606 (only the fixed spotify:search: form reaches here)
        return
    webbrowser.open(url, new=2)


class Web:
    def __init__(self, opener=_open) -> None:
        self._open = opener

    def open_website(self, url: str) -> str:
        """Open a website in the browser, by name ('YouTube', 'Gmail') or address ('example.com')."""
        target = to_url(url)
        if target is None:
            return f"{url!r} isn't a plain web address, so ORION won't open it."
        self._open(target)
        return f"Opened {urlparse(target).hostname} in the browser."

    def search(self, query: str, where: str = "google") -> str:
        """Search YouTube, Google, Wikipedia, Maps, Amazon or Spotify and open the results."""
        query = query.strip()
        where = (where or "google").strip().lower()
        if not query:
            return "What should I search for? Ask the user."
        if where == "spotify":
            self._open("spotify:search:" + quote_plus(query).replace("+", "%20"))
            return f"Opened Spotify's search for {query!r}. Press play on the song you want."
        pattern = SEARCH.get(where)
        if pattern is None:
            return f"I can search {', '.join(sorted(SEARCH))} or spotify, not {where!r}."
        self._open(pattern.format(quote_plus(query)))
        return f"Opened {where.title()} results for {query!r} in the browser."
