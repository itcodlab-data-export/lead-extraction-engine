"""Judge ONE public post: keep only a real, fresh, in-geo BUYER question. judge(prof, post, now) -> (reason, lead) where reason is 'ok' (lead = full
outreach payload) or the rejection code: portal | stale | offgeo | seller | no_intent | low_score. Seller / broker / portal posts are hard-rejected."""
import datetime as dt, re
from urllib.parse import urlsplit
from signal_platform.adapters import b2b_geo as geo, lead_quality as lq
from signal_platform.connectors.b2c_public_intent import dates, lexicon as lx, outreach as ou, platforms, score as sc

def _other_city(prof, t):
    pat = dict(geo.HINTS).get(prof["country"])
    return bool(pat) and any(m not in prof["cities"] for m in re.findall(pat, t))

def judge(prof, post, now=None):
    now = now or dt.datetime.now(dates.UTC)
    url, host = post["url"], platforms.host(post["url"])
    if any(host == d or host.endswith("." + d) for d in lx.PORTALS): return "portal", None
    title, snip = ou.redact(ou.clean(post.get("title"))), ou.redact(ou.clean(post.get("snippet")))
    t = f"{title}. {snip}".lower()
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
            "canon": platforms.canon(url), "title": title[:140], "quality": lq.b2c(fit, fresh, stg)}
    return "ok", lead
