"""Route tests with mocked extraction (no real LLM calls).

TODO(Person 1): add cache tests (same bytes twice -> zero LLM calls; user edits
not copied; other workspaces don't share) once models.py is settled.
"""
import json
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.extractor import ExtractionResult, VerifiedField
from app.main import app

WS = "11111111-1111-1111-1111-111111111111"


def _fake_result():
    r = ExtractionResult(doc_type="kertas_kerja")
    r.fields.append(VerifiedField(
        "event_name", "Kejohanan Catur Terbuka UM 2026", None, "c1",
        "Section: Maklumat Program", "Nama Program: Kejohanan Catur Terbuka UM 2026",
    ))
    return r


@pytest.mark.asyncio
async def test_upload_patch_verify(tmp_path):
    from docx import Document
    import io

    doc = Document()
    doc.add_heading("Maklumat Program", level=1)
    doc.add_paragraph("Nama Program: Kejohanan Catur Terbuka UM 2026 tarikh ujian")
    doc.add_paragraph("Tempat: Dewan Kuliah A Fakulti Sains Komputer kertas ujian")
    doc.add_paragraph("Bajet: Jumlah RM 800.00 untuk kejohanan tahunan ini")
    buf = io.BytesIO()
    doc.save(buf)
    data = buf.getvalue()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # create event
        r = await client.post("/api/events", headers={"X-Workspace-ID": WS}, json={"title": "Test Event"})
        event_id = r.json()["id"]

        with patch("app.router_ingest.classify", new_callable=lambda: _async_stub("kertas_kerja")), \
             patch("app.router_ingest.extract", new_callable=lambda: _async_stub(_fake_result())):
            r = await client.post(
                f"/api/events/{event_id}/documents",
                headers={"X-Workspace-ID": WS},
                files={"files": ("kertas_kerja.docx", data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "INGESTED"
        doc_id = body["documents"][0]["document_id"]

        # fields default is_verified=False
        r = await client.get(f"/api/events/{event_id}/fields", headers={"X-Workspace-ID": WS})
        fields = r.json()["fields"]
        assert fields and all(f["is_verified"] is False for f in fields)

        # PATCH sets is_verified=True
        r = await client.patch(
            f"/api/fields/{fields[0]['id']}",
            headers={"X-Workspace-ID": WS},
            json={"field_value": "Edited Name"},
        )
        assert r.json()["is_verified"] is True

        # verify -> VERIFIED
        r = await client.post(f"/api/events/{event_id}/verify", headers={"X-Workspace-ID": WS})
        assert r.json()["status"] == "VERIFIED"

    return doc_id


def _async_stub(value):
    async def stub(*args, **kwargs):
        return value
    return stub


@pytest.mark.asyncio
async def test_other_workspace_gets_404():
    from docx import Document
    import io

    doc = Document()
    doc.add_paragraph("Sample text for workspace isolation test one two three")
    doc.add_paragraph("Another paragraph to satisfy the minimum text threshold ok")
    buf = io.BytesIO()
    doc.save(buf)

    ws_a = "22222222-2222-2222-2222-222222222222"
    ws_b = "33333333-3333-3333-3333-333333333333"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/events", headers={"X-Workspace-ID": ws_a}, json={"title": "A"})
        event_id = r.json()["id"]

        with patch("app.router_ingest.classify", new_callable=lambda: _async_stub("other")), \
             patch("app.router_ingest.extract", new_callable=lambda: _async_stub(_fake_result())):
            r = await client.post(
                f"/api/events/{event_id}/documents",
                headers={"X-Workspace-ID": ws_a},
                files={"files": ("a.docx", buf.getvalue(), "application/octet-stream")},
            )
        assert r.status_code == 200

        # Other workspace cannot see or verify it
        r = await client.post(f"/api/events/{event_id}/verify", headers={"X-Workspace-ID": ws_b})
        assert r.status_code == 404
        r = await client.get(f"/api/events/{event_id}/fields", headers={"X-Workspace-ID": ws_b})
        assert r.status_code == 404
