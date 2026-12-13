"""Source Permission Registry (SIG-17). A connector runs only if it is (1) registered and globally enabled,
(2) its required credentials exist, and (3) enabled for the tenant in source_permissions (default: off)."""
import os

REGISTRY = {  # name -> (pool, required env vars, signal category)
    "hiring": ("FAST", (), "Hiring"),
    "funding": ("FAST", ("SEC_CONTACT",), "Funding"),
    "shopify": ("FAST", (), "D2C_Shopify"),
    "ats": ("FAST", (), "Hiring"),
    "shopify_reviews": ("FAST", (), "Broken_Tracking_Review"),
    "producthunt": ("FAST", ("PRODUCTHUNT_TOKEN",), "Launch"),
    "youtube": ("FAST", ("YOUTUBE_API_KEY",), "Help_Request"),
    "social_dorks": ("FAST", (), "Help_Request"),
    "launches": ("FAST", (), "Launch"),
    "marketplaces": ("FAST", (), "Store_Listing"),
    "competitor_reviews": ("FAST", (), "Competitor_Complaint"),
    "b2b_business_discovery": ("FAST", (), "B2B_Discovery"),   # ₹0, no key: OpenStreetMap + public web + first-party contact pages
    "b2c_public_intent": ("FAST", (), "B2C_Public_Intent"),   # public buyer-intent posts; keyless by design (Serper optional, M15 public-feed fallback)
}
DEFAULT_ON = frozenset({"b2b_business_discovery", "b2c_public_intent"})  # enabled for a tenant until it explicitly turns it off
DISABLED = set(filter(None, os.environ.get("SIGNAL_DISABLED_CONNECTORS", "").split(",")))

class SourceNotAllowed(PermissionError):
    """Connector not registered, disabled, missing credentials, or not enabled for this tenant."""

def missing_credentials(name):
    return [k for k in REGISTRY[name][1] if not (os.environ.get(k) or os.environ.get(k + "S"))]   # FOO_API_KEYS (key pool) counts too

def check(c, tenant_id, name):
    """Inside a tenant transaction. Returns the pool name or raises SourceNotAllowed."""
    if name not in REGISTRY or name in DISABLED: raise SourceNotAllowed("connector not available")
    if missing_credentials(name): raise SourceNotAllowed("connector credentials missing")
    row = c.execute("SELECT enabled FROM source_permissions WHERE tenant_id = %s AND connector_name = %s", (tenant_id, name)).fetchone()
    if (row["enabled"] if row else name in DEFAULT_ON) is not True: raise SourceNotAllowed("connector not enabled for tenant")
    return REGISTRY[name][0]

def set_permission(c, tenant_id, name, enabled):
    if name not in REGISTRY: raise SourceNotAllowed("connector not available")
    c.execute("""INSERT INTO source_permissions (tenant_id, connector_name, enabled) VALUES (%s, %s, %s)
                 ON CONFLICT (tenant_id, connector_name) DO UPDATE SET enabled = EXCLUDED.enabled, updated_at = now()""",
              (tenant_id, name, enabled))
