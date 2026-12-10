"""Client / Customer allocation + exact Lead Targeting Spec (ICP) on campaigns (migration 007). Covers: idempotent
double-apply migration, client creation + reuse, tenant isolation, ICP persistence, and /v1/leads?client= filtering."""
import psycopg


def test_migration_007_double_apply_is_idempotent(db):
    applied, skipped = __import__("signal_platform.db.migrate", fromlist=["migrate"]).apply(db.migrator_dsn)
    assert applied == [] and "007" in skipped


def test_client_create_reuse_and_tenant_isolation(db, world):
    c, hk = world["client"], world["A_admin"]
    r1 = c.post("/v1/clients", json={"name": "B2B Toys & Play-Zone Supplier", "offering": "Bulk toys, corporate gifting"},
                headers=hk)
    assert r1.status_code == 201
    cid = r1.json()["id"]
    # posting the same name again reuses the row rather than duplicating it (unique tenant+name)
    r2 = c.post("/v1/clients", json={"name": "B2B Toys & Play-Zone Supplier"}, headers=hk)
    assert r2.json()["id"] == cid
    names = {row["name"] for row in c.get("/v1/clients", headers=hk).json()}
    assert "B2B Toys & Play-Zone Supplier" in names
    # tenant B never sees tenant A's client (RLS)
    assert c.get(f"/v1/clients/{cid}", headers=world["B_admin"]).status_code == 404
    assert all(row["name"] != "B2B Toys & Play-Zone Supplier" for row in c.get("/v1/clients", headers=world["B_admin"]).json())


def test_campaign_create_with_inline_client_and_icp_persists_and_filters(db, world):
    c, hk = world["client"], world["A_admin"]
    body = {"name": "Toys Q1", "connectors": ["hiring"], "credits": 5,
            "client_name": "Toy Wholesaler Co", "client_offering": "Residential play-zone equipment",
            "target_buyer_segments": ["Real Estate Builders", "Corporate HR / Gifting", "Preschools / Daycares"],
            "target_keywords": ["play-zone", "corporate gifting"], "target_locations": ["Nagpur", "Pune"],
            "target_lead_count": 100, "required_contact_fields": ["email", "website"]}
    r = c.post("/v1/campaigns", json=body, headers=hk)
    assert r.status_code == 201
    cid = r.json()["id"]
    got = c.get(f"/v1/campaigns/{cid}", headers=hk).json()
    assert got["icp"]["target_lead_count"] == 100
    assert got["icp"]["target_buyer_segments"] == body["target_buyer_segments"]
    assert got["client_id"] is not None
    client_id = got["client_id"]
    # a second campaign naming the SAME client_name reuses the client row (no duplicate client created)
    r2 = c.post("/v1/campaigns", json={"name": "Toys Q2", "connectors": ["hiring"], "credits": 5,
                                        "client_name": "Toy Wholesaler Co"}, headers=hk)
    assert c.get(f"/v1/campaigns/{r2.json()['id']}", headers=hk).json()["client_id"] == client_id
    # /v1/campaigns?client= filters to just this client's campaigns
    filtered = c.get(f"/v1/campaigns?client={client_id}", headers=hk).json()
    assert {x["id"] for x in filtered} == {cid, r2.json()["id"]}
    # unknown client_id is rejected, not silently ignored
    bad = c.post("/v1/campaigns", json={"name": "x", "connectors": ["hiring"], "credits": 5,
                                         "client_id": "00000000-0000-0000-0000-000000000000"}, headers=hk)
    assert bad.status_code == 422


def test_leads_filtered_by_client_via_campaign_deliveries(db, world):
    tid, client_sql = world["A"], None
    with db.app() as conn, psycopg.connect(db.admin_db_dsn, autocommit=True) as admin:
        from signal_platform.db import session
        with session.tenant_tx(conn, tid, "TENANT_ADMIN") as t:
            cl = t.execute("INSERT INTO clients (tenant_id, name) VALUES (%s, 'Lead-Filter Client') RETURNING id", (tid,)).fetchone()
            client_id = cl["id"]
            ind = t.execute("SELECT primary_industry_id FROM tenants WHERE id = %s", (tid,)).fetchone()["primary_industry_id"]
            cam = t.execute("""INSERT INTO campaigns (tenant_id, name, industry_id, client_id) VALUES (%s, 'cf', %s, %s)
                               RETURNING id""", (tid, ind, client_id)).fetchone()["id"]
            co = t.execute("INSERT INTO companies (tenant_id, root_domain, name) VALUES (%s, 'toyco-filter.test', 'ToyCo') RETURNING id",
                           (tid,)).fetchone()["id"]
            ct = t.execute("""INSERT INTO contacts (tenant_id, company_id, full_name, email_norm, origin_class, industry_id)
                              VALUES (%s, %s, 'Filter Lead', 'filterlead@toyco-filter.test', 'PUBLIC_SIGNAL', %s) RETURNING id""",
                           (tid, co, ind)).fetchone()["id"]
            t.execute("""INSERT INTO campaign_deliveries (tenant_id, campaign_id, contact_id, signal_fingerprint, signal_occurred_at)
                        VALUES (%s, %s, %s, 'fp-filter-1', now())""", (tid, cam, ct))
    c, hk = world["client"], world["A_admin"]
    rows = c.get(f"/v1/leads?client={client_id}", headers=hk).json()["items"]
    assert any(row["email"] == "filterlead@toyco-filter.test" and row["client"] == "Lead-Filter Client" for row in rows)
    assert all(row.get("client") != "Lead-Filter Client" for row in c.get("/v1/leads", headers=world["B_admin"]).json()["items"])
