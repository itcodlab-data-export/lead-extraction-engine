"""Transparent 3-part lead score shared by every connector (M18). total = ICP fit (0-40) + intent freshness (0-30, B2C 0-65)
+ contactability (0-30, B2C public thread 0). HOT >= 75, WARM 60-74, below 60 is never saved. Pure functions: no I/O.
email_verification_status says how the lead can be reached: mx_verified (mailbox syntax + MX record + same-domain + not role/disposable,
already enforced by b2b_mail / b2b_filter before a lead reaches here), phone_only, public_thread (B2C post URL + public handle only)."""

HOT, WARM = 75, 60

def tier(total):
    return "HOT" if total >= HOT else "WARM" if total >= WARM else None

def _pack(status, fit, fresh, contact):
    total = fit + fresh + contact
    t = tier(total)
    return {"email_verification_status": status, "icp_fit_score": fit, "intent_freshness_score": fresh, "contactability_score": contact,
            "lead_score": total, "lead_tier": t} if t else None

def b2b(seg_pts, tr_pts, email, phone, website):
    """seg_pts 0-30 (segment fit) and tr_pts 0-30 (buying trigger) come from b2b_intent.judge; returns None below 60."""
    fit = min(40, round((seg_pts or 0) * 4 / 3))
    fresh = max(0, min(30, tr_pts or 0))
    contact = (15 if email else 0) + (10 if phone else 0) + (5 if website else 0)
    return _pack("mx_verified" if email else "phone_only", fit, fresh, contact)

def b2c(fit, fresh, stage):
    """fit 0-35, fresh 0-40, stage 0-25 from b2c score.py; the total equals the B2C intent score already shown on the lead."""
    return _pack("public_thread", fit, fresh + stage, 0)
