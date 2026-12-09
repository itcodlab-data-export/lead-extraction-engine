"""M3: API endpoints added for the UI (insights, integrations) - tenant-scoped, names only, never secret values."""
import os

def test_insights_shape_and_k_anonymity_note(world):
    r = world["client"].get("/v1/insights", headers=world["A_member"]).json()
    assert len(r["series"]) == 30 and {"day", "accepted", "rejected"} <= set(r["series"][0])
    assert r["benchmarks"] == [] and "5 workspaces" in r["benchmark_note"]

def test_integrations_report_missing_names_never_values(world, monkeypatch):
    monkeypatch.setenv("META_PIXEL_ID", "pixel-test-value-123")
    r = world["client"].get("/v1/integrations", headers=world["A_member"]).json()
    assert r["meta_capi"]["missing"] == ["META_CAPI_TOKEN"] and "pixel-test-value-123" not in str(r)
    assert world["client"].get("/v1/integrations").status_code == 401
    assert os.environ.get("META_CAPI_TOKEN") is None
