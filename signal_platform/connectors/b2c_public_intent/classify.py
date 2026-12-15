"""Judge ONE public post: keep only a real, fresh, in-geo BUYER question. judge(prof, post, now) -> (reason, lead) where reason is 'ok' (lead = full
outreach payload) or the rejection code: portal | video | uploader | stale | offgeo | seller | generic | no_intent | low_score. Seller / broker / portal
posts are hard-rejected. A YouTube video page is the uploader's content and is never a lead ("video"); only a buyer's own comment on it can be.
Comments (kind == "comment") are judged on the comment text, with the parent post's title used only for place and asset context."""
import datetime as dt, re
from urllib.parse import urlsplit
from signal_platform.adapters import b2b_geo as geo, lead_quality as lq
from signal_platform.connectors.b2c_buyer import hindi, intent, payload
from signal_platform.connectors.b2c_public_intent import dates, lexicon as lx, outreach as ou, platforms, score as sc

def _other_city(prof, t):
    pat = dict(geo.HINTS).get(prof["country"])
    return bool(pat) and any(m not in prof["cities"] for m in re.findall(pat, t))

QUOTE = 300

def _contact(raw):
    """The buyer's own phone / email, ONLY when the same comment asks to be contacted ("call me", "whatsapp me", "my number"). Never logged."""
    if not lx.CONTACT_ASK.search(raw or ""): return None
    m = ou._PHONE.search(raw) or ou._MAIL.search(raw)
    return m.group(0).strip() if m else None

def _comment(prof, post, now, url):
    raw = ou.clean(post.get("snippet"))
    body, parent = ou.redact(raw), ou.redact(ou.clean(post.get("parent_context") or post.get("title")))
    if post.get("uploader") or post.get("pinned"): return "uploader", None
    t, pt = hindi.gloss(body).lower(), hindi.gloss(parent).lower()              # Devanagari Hindi -> the Hinglish words below
    if not t or lx.GENERIC_COMMENT.search(t): return "generic", None
    veto = intent.veto(raw, host=platforms.host(url), prof=prof)                 # spam / broker / portal (b2c_buyer.signals)
    if veto: return veto, None
    date = post.get("date")
    age = dates.age_days(date, now) if date else 400.0
    if age > lx.MAX_AGE_DAYS: return "stale", None
    buyer = lx.BUYER_COMMENT.search(t)
    if lx.BROKER_COMMENT.search(t) or (not buyer and any(p.search(t) for p in lx.SELLER)): return "seller", None
    if _other_city(prof, t): return "offgeo", None
    places = sc.words(t, prof["corridors"]) + sc.words(t, prof["cities"]) or sc.words(pt, prof["corridors"]) + sc.words(pt, prof["cities"])
    if not places: return "offgeo", None
    ask = buyer or lx.BUYER_ASK.search(t) or lx.ACTIVE.search(t) or (lx.SEEKING.search(t) and lx.FIRST_PERSON.search(t)) or lx.short_ask(t)
    if not ask: return "no_intent", None
    if not (sc.words(t, prof["core"]) or sc.words(pt, prof["core"])): return "no_intent", None
    both = f"{pt}. {t}"
    fit, budget, asset = sc.fit(prof, both, places)
    fresh = sc.freshness(age)
    stg = min(25, sc.stage(t) + (14 if lx.BUYER_COMMENT.search(t) else 0))
    total = fresh + fit + stg
    tier = sc.tier(total)
    if not tier: return "low_score", None
    why = ou.reason(prof, t, budget)
    quote = body[:QUOTE].rsplit(" ", 1)[0] if len(body) > QUOTE else body
    lead = {"score": total, "tier": tier, "platform": platforms.name(url), "public_handle": post.get("handle") or platforms.ANON,
            "post_date": date.date().isoformat() if date else None, "freshness_badge": sc.badge(age), "date_confidence": "post" if date else "tier",
            "source_url": url, "signal_reason_type": why, "matched_terms": ou.terms(prof, both, places, budget, asset), "evidence_snippet": quote[:240],
            "buyer_quote": quote, "parent_context": parent[:140], "post_kind": "comment", "public_contact_in_post": _contact(raw),
            **ou.build(prof, t, why, budget, places, asset), "occurred_at": date or now - dt.timedelta(days=age),
            "canon": platforms.canon(url), "title": (parent or body)[:140], "quality": lq.b2c(fit, fresh, stg)}
    lead.update(payload.fields(post, lead, intent.qualify(raw, post.get("parent_context") or post.get("title") or "", prof=prof)))
    return "ok", lead

def judge(prof, post, now=None):
    now = now or dt.datetime.now(dates.UTC)
    url, host = post["url"], platforms.host(post["url"])
    if any(host == d or host.endswith("." + d) for d in lx.PORTALS + tuple(prof.get("portals") or ())): return "portal", None
    if platforms.video_page(url): return "video", None
    if post.get("kind") == "comment": return _comment(prof, post, now, url)
    title, snip = ou.redact(ou.clean(post.get("title"))), ou.redact(ou.clean(post.get("snippet")))
    t = hindi.gloss(f"{title}. {snip}").lower()
    if intent.veto(f"{title}. {snip}", host=host, prof=prof, comment=False): return "seller", None
    date, cap = post.get("date"), post.get("cap_days")
    age = dates.age_days(date, now) if date else (cap * 0.6 if cap else 400.0)
    if age > lx.MAX_AGE_DAYS: return "stale", None
    places = sc.words(t, prof["corridors"]) + sc.words(t, prof["cities"])
    if not places:                                              # e.g. "/r/<city>/" thread whose text never repeats the city, unless it names another city
        places = [c for c in prof["cities"] if c in urlsplit(url).path.lower()] if not _other_city(prof, t) else []
    if not places: return "offgeo", None
    seller = sum(1 for p in lx.SELLER if p.search(t))
    ask = lx.ACTIVE.search(t) or lx.SEEKING.search(t)
    strong = lx.FIRST_PERSON.search(t) or lx.SEEKING.search(t)
    if seller >= 2 or (seller == 1 and not (ask and strong)): return "seller", None
    if any(host == d or host.endswith("." + d) for d in lx.PUBLISHERS) and not lx.BUYER_ASK.search(t): return "seller", None   # promo video / page post
    if platforms.name(url) == "Forum" and (lx.ARTICLE.search(f"{post.get('title') or ''} {post.get('snippet') or ''}") or not lx.BUYER_ASK.search(t)):
        return "seller", None                                   # unknown site (not a discussion platform): only a first-person buyer question counts
    if not ask or not sc.words(t, prof["core"]): return "no_intent", None
    fit, budget, asset = sc.fit(prof, t, places)
    fresh, stg = sc.freshness(age), sc.stage(t)
    total = fresh + fit + stg
    tier = sc.tier(total)
    if not tier: return "low_score", None
    why = ou.reason(prof, t, budget)
    text = (snip or title)
    cut = text[:240].rsplit(" ", 1)[0] if len(text) > 240 else text
    lead = {"score": total, "tier": tier, "platform": platforms.name(url), "public_handle": post.get("handle") or platforms.handle(url) or platforms.ANON,
            "post_date": date.date().isoformat() if date else None, "freshness_badge": sc.badge(age), "date_confidence": "post" if date else "tier",
            "source_url": url, "signal_reason_type": why, "matched_terms": ou.terms(prof, t, places, budget, asset), "evidence_snippet": cut,
            **ou.build(prof, t, why, budget, places, asset), "occurred_at": date or now - dt.timedelta(days=age),
            "canon": platforms.canon(url), "title": title[:140], "quality": lq.b2c(fit, fresh, stg),
            "buyer_quote": (snip or title)[:QUOTE], "parent_context": "", "post_kind": "post", "public_contact_in_post": None}
    lead.update(payload.fields(post, lead, intent.qualify(f"{title}. {snip}", prof=prof)))
    return "ok", lead
