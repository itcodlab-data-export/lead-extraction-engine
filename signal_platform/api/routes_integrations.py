"""Integration status: which live credentials are configured (names only, never values). Setup itself is HITL."""
import os
from fastapi import APIRouter, Depends
from signal_platform.api import deps

router = APIRouter(prefix="/v1/integrations")
NEEDS = {
    "google_sheets": ("GOOGLE_SA_JSON", "SIGNAL_SHEET_ID"),
    "meta_capi": ("META_PIXEL_ID", "META_CAPI_TOKEN"),
    "meta_lead_ads": ("META_APP_SECRET", "META_VERIFY_TOKEN", "META_PAGE_TOKEN"),
    "whatsapp_cloud": ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID"),
    "mail_vault": ("SIGNAL_VAULT_KEY",),
}

@router.get("")
def status(p=Depends(deps.ANY_ROLE)):
    out = {}
    for name, keys in NEEDS.items():
        missing = [k for k in keys if not os.environ.get(k)]
        out[name] = {"configured": not missing, "missing": missing}
    return out
