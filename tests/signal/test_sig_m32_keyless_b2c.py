"""M32 gate: b2c_public_intent is keyless by design (Serper optional, public-feed fallback), so a worker without
SERPER_API_KEY (GitHub bulk shard) still runs it instead of failing the campaign in seconds with providers {}."""
import pathlib
from signal_platform.security import source_registry as reg

def test_b2c_runs_without_serper_key(monkeypatch):
    for k in ("SERPER_API_KEY", "SERPER_API_KEYS"): monkeypatch.delenv(k, raising=False)
    assert reg.missing_credentials("b2c_public_intent") == []
    assert reg.missing_credentials("b2b_business_discovery") == []

def test_keyed_connectors_still_need_their_key(monkeypatch):
    for k in ("YOUTUBE_API_KEY", "YOUTUBE_API_KEYS"): monkeypatch.delenv(k, raising=False)
    assert reg.missing_credentials("youtube") == ["YOUTUBE_API_KEY"]

def test_bulk_worker_maps_secrets_by_name_only():
    wf = (pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/signal_bulk_worker.yml").read_text()
    for name in ("DATABASE_URL", "REDIS_URL", "TAVILY_API_KEY", "YOUTUBE_API_KEY", "SERPER_API_KEY"):
        assert "${{ secrets." + name + " }}" in wf
