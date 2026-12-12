"""Public Telegram channel / group PREVIEW pages (`https://t.me/s/<name>`), the page Telegram itself shows to anyone without an account. Only used
for a container URL the campaign owner gave; never a login, never a private group, never the Telegram API. Each message keeps its own permalink
(t.me/<name>/<id>), its text, its date and the public display name shown on the page. Messages posted as the channel itself are flagged
`uploader` (the channel owner, usually a seller), so only members' own buyer questions can become leads."""
import re
from bs4 import BeautifulSoup
from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_public_intent import dates, guard, outreach as ou

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
POST_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]{3,31})/(\d{1,9})$")

def channel(url):
    """'https://t.me/s/plots_ngp' or 'https://t.me/plots_ngp' -> 'plots_ngp'; None for anything else (invite links, bots, joinchat)."""
    m = re.match(r"^https://(?:www\.)?t\.me/(?:s/)?([^/?#]+)/?(?:\?.*)?$", (url or "").strip())
    name = m.group(1) if m else ""
    return name if NAME_RE.match(name) and name.lower() not in ("joinchat", "addstickers", "share", "proxy", "iv") else None

def parse(page, name):
    soup, out = BeautifulSoup(page or "", "html.parser"), []
    title_el = soup.select_one(".tgme_channel_info_header_title")
    chan_title = title_el.get_text(" ", strip=True) if title_el else name
    for m in soup.select(".tgme_widget_message[data-post]"):
        pm = POST_RE.match(m.get("data-post") or "")
        if not pm or pm.group(1).lower() != name.lower(): continue
        url = f"https://t.me/{pm.group(1)}/{pm.group(2)}"
        if not guard.listing_url(url): continue
        txt = m.select_one(".tgme_widget_message_text")
        who = m.select_one(".tgme_widget_message_from_author") or m.select_one(".tgme_widget_message_owner_name")
        author = who.get_text(" ", strip=True) if who else ""
        when = m.select_one("time[datetime]")
        out.append({"url": url, "kind": "comment", "parent_context": ou.clean(chan_title)[:140], "title": ou.clean(chan_title)[:140],
                    "snippet": ou.clean(txt.get_text(" ", strip=True) if txt else "")[:600], "date": dates.parse(when.get("datetime")) if when else None,
                    "cap_days": None, "handle": ou.clean(author)[:80] or None, "uploader": not author or author == chan_title, "pinned": False})
    return out

def collect(s, url, ok):
    """(status, posts) for one public preview page; (None, []) when the URL is not a public channel / group link."""
    name = channel(url)
    if not name or not ok(): return None, []
    code, txt = http.request_status(s, "GET", f"https://t.me/s/{name}", timeout=6)
    return code, parse(txt, name) if code == 200 else []
