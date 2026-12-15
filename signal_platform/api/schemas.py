"""Pydantic v2 request schemas (strict: unknown fields rejected)."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class TokenRequest(Strict):
    tenant_id: str = Field(min_length=36, max_length=36)
    login: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)

class CampaignCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    connectors: list[str] = Field(min_length=1, max_length=20)
    credits: int = Field(ge=1, le=100000)
    campaign_mode: Literal["B2B", "B2C", "HYBRID"] = "B2B"
    max_waves: int = Field(default=4, ge=1, le=4)
    competitors: list[str] = Field(default_factory=list, max_length=20)
    country_code: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    state_slug: str | None = Field(default=None, max_length=80)
    city_slug: str | None = Field(default=None, max_length=80)
    max_signal_age_days: int = Field(default=30, ge=1, le=365)
    exclusivity_days: int = Field(default=30, ge=30, le=365)
    allow_resignal: bool = True
    client_id: str | None = Field(default=None, min_length=36, max_length=36)
    client_name: str | None = Field(default=None, max_length=200)
    client_offering: str | None = Field(default=None, max_length=500)
    client_company_id: str | None = Field(default=None, min_length=36, max_length=36)   # 012: the company this campaign works for
    target_leads: int | None = Field(default=None, ge=10, le=1000)                     # 012: net-new verified leads goal (default 100)
    goal_loop: bool | None = None          # Slice 2: keep running wave cycles until target_leads; default on when target_leads is given
    target_buyer_segments: list[str] = Field(default_factory=list, max_length=20)
    target_keywords: list[str] = Field(default_factory=list, max_length=30)
    target_locations: list[str] = Field(default_factory=list, max_length=30)
    target_lead_count: int | None = Field(default=None, ge=1, le=100000)
    required_contact_fields: list[Literal["email", "phone", "website"]] = Field(default_factory=list, max_length=3)
    industry_pack: str | None = Field(default=None, max_length=60)
    sub_niche: str | None = Field(default=None, max_length=60)
    container_urls: list[str] = Field(default_factory=list, max_length=20)
    container_rows: list["ContainerRow"] = Field(default_factory=list, max_length=200)
    seed_sites: list["SeedSite"] = Field(default_factory=list, max_length=1500)
    worker_pool: Literal["api", "github"] = "api"     # F17: "github" = only the GitHub Actions bulk worker runs it

class SeedSite(Strict):
    """F16: one business from the static OpenStreetMap file (its own public website); read and judged like any other site."""
    url: str = Field(min_length=10, max_length=300, pattern=r"^https?://[^\s]+$")
    city: str = Field(default="", max_length=80)
    phone: str = Field(default="", max_length=30)
    category: str = Field(default="", max_length=40)

class ContainerRow(Strict):
    """One buyer comment the owner copied from a PUBLIC page: where it is (url), what it says, and optionally the public name / date / parent."""
    url: str = Field(min_length=10, max_length=500)
    text: str = Field(min_length=8, max_length=2000)
    handle: str | None = Field(default=None, max_length=80)
    date: str | None = Field(default=None, max_length=40)
    context: str | None = Field(default=None, max_length=300)

class ContainerIngest(Strict):
    urls: list[str] = Field(default_factory=list, max_length=20)
    rows: list[ContainerRow] = Field(default_factory=list, max_length=200)

class PlanRequest(Strict):
    campaign_mode: Literal["B2B", "B2C", "HYBRID"] = "B2B"
    client_offering: str | None = Field(default=None, max_length=500)
    target_buyer_segments: list[str] = Field(default_factory=list, max_length=20)
    target_keywords: list[str] = Field(default_factory=list, max_length=30)
    target_locations: list[str] = Field(default_factory=list, max_length=30)
    competitors: list[str] = Field(default_factory=list, max_length=20)
    target_lead_count: Literal[25, 50, 100, 200, 500, 1000] = 25
    max_waves: int = Field(default=4, ge=1, le=4)
    industry_pack: str | None = Field(default=None, max_length=60)
    sub_niche: str | None = Field(default=None, max_length=60)

class ClientCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    offering: str | None = Field(default=None, max_length=500)

class CompanyCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=80)
    primary_city: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)

class CompanyPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=80)
    primary_city: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)
    status: Literal["active", "archived"] | None = None

class LeadPatch(Strict):
    crm_stage: Literal["New", "Contacted", "Qualified", "Won", "Lost"] | None = None
    reaction_tag: str | None = Field(default=None, max_length=40)
    rating_stars: int | None = Field(default=None, ge=1, le=5)
    won_shield_days: int = Field(default=120, ge=90, le=180)

class BlockCreate(Strict):
    category: Literal["SELF_DOMAIN", "STAFF", "CLIENT", "COMPETITOR"]
    kind: Literal["DOMAIN", "EMAIL", "PHONE"]
    value: str = Field(min_length=3, max_length=255)

class SuppressionCreate(Strict):
    domain: str = Field(min_length=3, max_length=255)
    reason: str = Field(default="junk", min_length=1, max_length=120)

class TenantCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    industry_slug: str = Field(pattern=r"^[a-z0-9_]+$")
    admin_login: str = Field(min_length=3, max_length=200)
    admin_password: str = Field(min_length=12, max_length=200)
    credits: int = Field(default=0, ge=0, le=10_000_000)

class CreditGrant(Strict):
    amount: int = Field(ge=1, le=10_000_000)
    reason: str = Field(min_length=3, max_length=100)

class IndustrySet(Strict):
    industry_slug: str = Field(pattern=r"^[a-z0-9_]+$")

class QuotaSet(Strict):
    max_concurrent_campaigns: int | None = Field(default=None, ge=0, le=1000)
    max_browser_slots: int | None = Field(default=None, ge=0, le=100)
    daily_credit_cap: int | None = Field(default=None, ge=0, le=10_000_000)
    daily_lock_quota: int | None = Field(default=None, ge=0, le=1_000_000)
    max_won_shields_per_30d: int | None = Field(default=None, ge=0, le=10000)
    tier: Literal["FREE", "STARTER", "PRO", "ENTERPRISE"] | None = None

class ConnectorToggle(Strict):
    enabled: bool

class MetaPage(Strict):
    page_id: str = Field(pattern=r"^\d{5,30}$")

class MarkScrap(Strict):
    reason: Literal["broker", "seller_ad", "portal", "off_geo", "not_a_buyer", "duplicate", "spam", "other"] = "not_a_buyer"
    phrase: str | None = Field(default=None, min_length=4, max_length=60)

class PatternUpdate(Strict):
    status: Literal["auto_active", "disabled"]

CampaignCreate.model_rebuild()
