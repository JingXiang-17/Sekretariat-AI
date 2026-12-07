"""Tests for the frontend-support endpoints: workspace recovery codes,
event CRUD, document listing/deletion, and sample-event seeding."""
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

WS = "7777f00d-4444-4444-4444-444444444444"
WS2 = "8888f00d-5555-5555-5555-555555555555"
WS3 = "9999f00d-6666-6666-6666-666666666666"


async def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_workspace_init_returns_code_and_seeds_sample():
    async with await _client() as c:
        r = await c.post("/api/workspaces/init", headers={"X-Workspace-ID": WS})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["workspace_id"] == WS
        code = body["workspace_code"]
        assert len(code.replace("-", "")) == 12

        # Sample event seeded with documents and fields
        r = await c.get("/api/events", headers={"X-Workspace-ID": WS})
        events = r.json()["events"]
        assert any(e["document_count"] == 2 for e in events), events
        assert all(e["status"] == "INGESTED" for e in events)

        # Idempotent: second init returns the same code
        r = await c.post("/api/workspaces/init", headers={"X-Workspace-ID": WS})
        assert r.json()["workspace_code"] == code


@pytest.mark.asyncio
async def test_recovery_code_resolves_workspace():
    async with await _client() as c:
        r = await c.post("/api/workspaces/init", headers={"X-Workspace-ID": WS2})
        code = r.json()["workspace_code"]

        r = await c.post("/api/workspaces/resolve", json={"code": code})
        assert r.status_code == 200
        assert r.json()["workspace_id"] == WS2

        r = await c.post("/api/workspaces/resolve", json={"code": "XXXX-XXXX-XXXX"})
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_event_crud_and_isolation():
    async with await _client() as c:
        r = await c.post("/api/events", headers={"X-Workspace-ID": WS},
                         json={"title": "Forum Kerjaya 2027",
                               "event_date": "10 Mac 2027", "venue": "Pusat Alami",
                               "description": "Talks"})
        assert r.status_code == 200, r.text
        eid = r.json()["id"]
        assert r.json()["title"] == "Forum Kerjaya 2027"

        # missing title rejected
        r = await c.post("/api/events", headers={"X-Workspace-ID": WS}, json={"title": " "})
        assert r.status_code == 422

        r = await c.patch(f"/api/events/{eid}", headers={"X-Workspace-ID": WS},
                          json={"title": "Forum Kerjaya 2027 Edisi Kedua"})
        assert r.json()["title"] == "Forum Kerjaya 2027 Edisi Kedua"

        r = await c.get(f"/api/events/{eid}", headers={"X-Workspace-ID": WS})
        assert r.status_code == 200

        # another workspace cannot see, edit, or delete it
        for method, kwargs in (("get", {}), ("patch", {"json": {"title": "Hacked"}}),
                               ("delete", {})):
            r = await getattr(c, method)(f"/api/events/{eid}",
                                         headers={"X-Workspace-ID": WS2}, **kwargs)
            assert r.status_code == 404, (method, r.text)

        r = await c.delete(f"/api/events/{eid}", headers={"X-Workspace-ID": WS})
        assert r.json()["deleted"] == eid
        r = await c.get(f"/api/events/{eid}", headers={"X-Workspace-ID": WS})
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_documents_listing_and_deletion_on_sample():
    async with await _client() as c:
        r = await c.get("/api/events", headers={"X-Workspace-ID": WS})
        event = next(e for e in r.json()["events"] if e["document_count"] == 2)
        eid = event["id"]

        r = await c.get(f"/api/events/{eid}/documents", headers={"X-Workspace-ID": WS})
        docs = r.json()["documents"]
        assert len(docs) == 2
        assert all(d["extraction_state"] == "done" for d in docs)
        assert all(d["field_count"] > 0 for d in docs)

        # delete one document; its fields must go too
        victim = docs[0]["id"]
        r = await c.delete(f"/api/events/{eid}/documents/{victim}",
                           headers={"X-Workspace-ID": WS})
        assert r.status_code == 200
        r = await c.get(f"/api/events/{eid}/fields", headers={"X-Workspace-ID": WS})
        files = {f["file_name"] for f in r.json()["fields"]}
        assert len(files) == 1
        assert victim != docs[1]["id"]

        # unknown document id 404s
        r = await c.delete(f"/api/events/{eid}/documents/00000000-0000-0000-0000-000000000000",
                           headers={"X-Workspace-ID": WS})
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_sample_event_flows_through_verify_and_audit():
    """The seeded demo must be usable end-to-end with zero LLM calls."""
    async with await _client() as c:
        await c.post("/api/workspaces/init", headers={"X-Workspace-ID": WS3})
        r = await c.get("/api/events", headers={"X-Workspace-ID": WS3})
        event = next(e for e in r.json()["events"] if e["document_count"] == 2)
        eid = event["id"]

        r = await c.post(f"/api/events/{eid}/verify", headers={"X-Workspace-ID": WS3})
        assert r.status_code == 200 and r.json()["status"] == "VERIFIED"

        r = await c.post(f"/api/events/{eid}/audit", headers={"X-Workspace-ID": WS3})
        assert r.status_code == 200, r.text
        summary = r.json()["summary"]
        # the deliberate budget mismatch (400+380 vs 750) is a critical finding
        assert summary["counts"]["CRITICAL_ERROR"] >= 1, summary

        r = await c.get(f"/api/events/{eid}/audit", headers={"X-Workspace-ID": WS3})
        assert r.status_code == 200
        assert any(f["rule_code"] == "BUDGET_SUM_MISMATCH"
                   for f in r.json()["findings"])
