"""Intent score 0-100 = freshness (0-40) + budget/asset/location match (0-35) + active buying stage (0-25). HOT >= 75, WARM 60-74, below 60 rejected.
Pure functions over the post text and the campaign profile."""
import re
from signal_platform.connectors.b2c_public_intent import lexicon as lx, profile as pf

HOT, WARM = 75, 60

def freshness(age):
    return 40 if age <= 7 else 34 if age <= 30 else 26 if age <= 90 else 16 if age <= 365 else 6

def badge(age):
    return "Last 7d" if age <= 7 else "Last 30d" if age <= 30 else "Last 90d" if age <= 90 else "< 1 yr" if age <= 365 else "< 18 mo"

def words(t, items):
    return [w for w in items if re.search(r"\b" + re.escape(w) + r"\b", t)]

def budget_hit(prof, t):
    """First amount in the post that sits inside the campaign's budget band (lakh), else None."""
    if not prof["budget"]: return None
    return next((v for v in pf.money_values(t) if prof["budget"][0] <= v <= prof["budget"][1]), None)

def fit(prof, t, places):
    b = budget_hit(prof, t)
    asset = words(t, prof["core"])
    pts = (15 if b else 0) + (8 if asset else 0) + (6 if words(t, prof["cities"]) or places else 0) + (6 if words(t, prof["corridors"]) else 0)
    return min(35, pts), b, asset

def stage(t):
    pts = (14 if lx.ACTIVE.search(t) else 0) + (6 if lx.SEEKING.search(t) else 0) + (5 if lx.DOUBT.search(t) else 0) + (3 if "?" in t else 0)
    return min(25, pts)

def tier(score):
    return "HOT" if score >= HOT else "WARM" if score >= WARM else None
