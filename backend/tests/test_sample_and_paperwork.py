"""Sample seeding + paperwork export tests (no LLM, real DB)."""
import pytest
from docx import Document as DocxReader
from httpx import ASGITransport, AsyncClient
from io import BytesIO
import json
import uuid

from app.main import app

WS2 = "55555555-5555-5555-5555-555555555555"


async def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _fresh_ws(client, ws: str) -> str:
    """Init a brand-new workspace (triggers sample-event seeding) and return
    the sample event id."""
    r = await client.post("/api/workspaces/init", headers={"X-Workspace-ID": ws})
    assert r.status_code == 200, r.text
    r = await client.get("/api/events", headers={"X-Workspace-ID": ws})
    assert r.status_code == 200, r.text
    return next(e for e in r.json()["events"] if e["document_count"] == 2)["id"]


@pytest.mark.asyncio
async def test_fresh_workspace_gets_rich_sample_event():
    ws = str(uuid.uuid4())  # brand-new workspace every run
    async with await _client() as client:
        event_id = await _fresh_ws(client, ws)

        # Fields exist and carry provenance; verify marks them verified
        r = await client.get(f"/api/events/{event_id}/fields", headers={"X-Workspace-ID": ws})
        assert r.status_code == 200, r.text
        fields = r.json()["fields"]
        assert len(fields) >= 10
        assert all(f["source_quote"] and f["location"] for f in fields)
        names = {f["field_name"] for f in fields}
        assert {"event_name", "event_dates", "venue", "budget_items"} <= names

        r = await client.post(f"/api/events/{event_id}/verify", headers={"X-Workspace-ID": ws})
        assert r.status_code == 200 and r.json()["status"] == "VERIFIED"

        # Audit runs deterministically with zero LLM calls
        r = await client.post(f"/api/events/{event_id}/audit", headers={"X-Workspace-ID": ws})
        assert r.status_code == 200, r.text
        findings = r.json()["findings"]
        assert len(findings) > 0
        assert all(f["rule_code"] and f["severity"] for f in findings)

        # Isolation: another workspace cannot see this event
        r = await client.get(f"/api/events/{event_id}/fields",
                             headers={"X-Workspace-ID": str(uuid.uuid4())})
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_paperwork_requires_verified_event():
    ws = str(uuid.uuid4())
    async with await _client() as client:
        r = await client.post("/api/events", headers={"X-Workspace-ID": ws},
                              json={"title": "Fresh Event"})
        event_id = r.json()["id"]
        r = await client.post(f"/api/events/{event_id}/generate-paperwork",
                              headers={"X-Workspace-ID": ws})
        assert r.status_code == 400  # EventNotVerifiedError (matches audit gate)
        assert r.json()["error"]["code"] == "event_not_verified"


@pytest.mark.asyncio
async def test_paperwork_from_sample_event_zero_fabrication():
    ws = str(uuid.uuid4())
    async with await _client() as client:
        event_id = await _fresh_ws(client, ws)

        # Seeded fields start unverified; verify marks them VERIFIED for rendering
        await client.post(f"/api/events/{event_id}/verify", headers={"X-Workspace-ID": ws})

        r = await client.post(f"/api/events/{event_id}/generate-paperwork",
                              headers={"X-Workspace-ID": ws})
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        content = r.content
        assert len(content) > 1000  # non-empty docx (zip starts with PK)

        # Parse the docx and check zero-fabrication markers
        doc = DocxReader(BytesIO(content))
        text = "\n".join(p.text for p in doc.paragraphs)
        assert "Kejohanan Catur Terbuka UM 2026" in text   # real value present
        assert "[TIDAK DINYATAKAN]" in text                # missing slot marked
        assert "Anjuran: [TIDAK DINYATAKAN]" in text       # organizer not extracted
        tables = doc.tables
        assert len(tables) >= 1  # budget table rendered from verified rows


@pytest.mark.asyncio
async def test_paperwork_other_workspace_404():
    async with await _client() as client:
        ws = str(uuid.uuid4())
        event_id = await _fresh_ws(client, ws)
        r = await client.post(f"/api/events/{event_id}/generate-paperwork",
                              headers={"X-Workspace-ID": str(uuid.uuid4())})
        assert r.status_code == 404  # not 403 (hardening §3)
