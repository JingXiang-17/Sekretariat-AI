"""Audit + Minit route integration tests (mocked LLM, real DB)."""
import io
import json
from unittest.mock import patch

import pytest
from docx import Document
from httpx import ASGITransport, AsyncClient

from app.main import app

WS = "44444444-4444-4444-4444-444444444444"


def _async_stub(value):
    async def stub(*args, **kwargs):
        return value
    return stub


def _kk_docx_bytes(sections=("Tujuan", "Objektif", "Anggaran Belanjawan",
                             "Tentatif", "AJK Pelaksana", "Penutup",
                             "Tarikh/Masa/Tempat")):
    doc = Document()
    for s in sections:
        doc.add_heading(s, level=1)
        doc.add_paragraph(f"Kandungan {s} untuk ujian pematuhan sekretariat ini")
    doc.add_paragraph("Jumlah dituntut: RM 1,000.00 keseluruhan program")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _fake_extract_result():
    """Rich kertas_kerja extraction matching the docx above."""
    from app.extractor import ExtractionResult, VerifiedField
    r = ExtractionResult(doc_type="kertas_kerja")
    r.fields = [
        VerifiedField("event_name", "Program Ujian", None, "c1", "Section: Tujuan",
                      "Kandungan Tujuan untuk ujian"),
        VerifiedField("event_dates", "15 Disember 2026", "2026-12-15", "c1",
                      "Section: Tarikh/Masa/Tempat", "15 Disember 2026"),
        VerifiedField("venue", "Dewan Kuliah A", None, "c1", "Section: Tujuan",
                      "Kandungan Tujuan untuk ujian"),
        VerifiedField("budget_items", json.dumps({
            "item": "Makanan", "proposed_rm": {"raw": "RM 400.00", "normalised": None},
            "approved_rm": None, "actual_rm": None}), None, "c1",
                      "Table 1, Row 1", "Makanan | RM 400.00"),
        VerifiedField("budget_items", json.dumps({
            "item": "Cenderahati", "proposed_rm": {"raw": "RM 350.00", "normalised": None},
            "approved_rm": None, "actual_rm": None}), None, "c1",
                      "Table 1, Row 2", "Cenderahati | RM 350.00"),
        VerifiedField("budget_total_proposed", "RM 1,000.00", "1000.00", "c1",
                      "Body", "Jumlah dituntut: RM 1,000.00"),
        VerifiedField("ajk_list", json.dumps({"name": "Ali", "role": "Pengerusi"}),
                      None, "c1", "Section: AJK Pelaksana", "Ali Pengerusi"),
    ]
    return r


async def _make_verified_event(client) -> str:
    r = await client.post("/api/events", headers={"X-Workspace-ID": WS},
                          json={"title": "Audit Test Event"})
    event_id = r.json()["id"]
    data = _kk_docx_bytes()
    with patch("app.router_ingest.classify", new_callable=lambda: _async_stub("kertas_kerja")), \
         patch("app.router_ingest.extract", new_callable=lambda: _async_stub(_fake_extract_result())):
        r = await client.post(
            f"/api/events/{event_id}/documents", headers={"X-Workspace-ID": WS},
            files={"files": ("kk.docx", data,
                             "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
    assert r.status_code == 200, r.text
    r = await client.post(f"/api/events/{event_id}/verify", headers={"X-Workspace-ID": WS})
    assert r.status_code == 200
    return event_id


@pytest.mark.asyncio
async def test_audit_gate_rejects_unverified():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/events", headers={"X-Workspace-ID": WS}, json={"title": "X"})
        event_id = r.json()["id"]
        r = await client.post(f"/api/events/{event_id}/audit", headers={"X-Workspace-ID": WS})
        assert r.status_code == 400
        assert r.json()["error"]["code"] == "event_not_verified"


@pytest.mark.asyncio
async def test_audit_full_flow():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        event_id = await _make_verified_event(client)

        # run audit
        r = await client.post(f"/api/events/{event_id}/audit", headers={"X-Workspace-ID": WS})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "AUDITED"
        codes = [f["rule_code"] for f in body["findings"]]
        assert "BUDGET_SUM_MISMATCH" in codes  # 400+350 != 1000

        # stored findings retrievable via GET
        r = await client.get(f"/api/events/{event_id}/audit", headers={"X-Workspace-ID": WS})
        assert r.status_code == 200
        assert r.json()["summary"]["verdict"] == "FAIL"

        # re-run replaces (no duplicates)
        r = await client.post(f"/api/events/{event_id}/audit", headers={"X-Workspace-ID": WS})
        assert r.status_code == 200
        r = await client.get(f"/api/events/{event_id}/audit", headers={"X-Workspace-ID": WS})
        stored = r.json()["findings"]
        assert len(stored) == len(body["findings"])

        # other workspace: 404
        r = await client.post(f"/api/events/{event_id}/audit",
                              headers={"X-Workspace-ID": "55555555-5555-5555-5555-555555555555"})
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_audit_export_docx_and_pdf():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        event_id = await _make_verified_event(client)
        await client.post(f"/api/events/{event_id}/audit", headers={"X-Workspace-ID": WS})

        r = await client.get(f"/api/events/{event_id}/audit/export?format=docx",
                             headers={"X-Workspace-ID": WS})
        assert r.status_code == 200, r.text
        assert r.content[:2] == b"PK"
        assert "wordprocessingml" in r.headers["content-type"]

        # re-audit to reset status from EXPORTED, then export pdf
        await client.post(f"/api/events/{event_id}/audit", headers={"X-Workspace-ID": WS})
        r = await client.get(f"/api/events/{event_id}/audit/export?format=pdf",
                             headers={"X-Workspace-ID": WS})
        assert r.status_code == 200, r.text
        assert r.content[:5] == b"%PDF-"


@pytest.mark.asyncio
async def test_audit_export_gate():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/events", headers={"X-Workspace-ID": WS}, json={"title": "Y"})
        event_id = r.json()["id"]
        r = await client.get(f"/api/events/{event_id}/audit/export?format=docx",
                             headers={"X-Workspace-ID": WS})
        assert r.status_code == 400
        assert r.json()["error"]["code"] == "event_not_verified"


# ---------- Minit generation (F4) ----------

MINIT_DRAFT = {
    "meeting_title": "Mesyuarat Jawatankuasa Kelab Catur UM",
    "meeting_date": "1 Disember 2026",
    "meeting_time": "8:00 malam",
    "meeting_venue": "Dewan Kuliah A",
    "chairperson": None,
    "attendance": [{"name": "Ali", "role": "Pengerusi"}],
    "agenda_items": [{"title": "Bajet", "discussion": "Bajet dibincang",
                      "decision": "Bajet diluluskan"}],
    "action_items": [{"task": "Tempah dewan", "pic": "Abu", "deadline": None}],
}


@pytest.mark.asyncio
async def test_generate_minit_zero_fabrication():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/events", headers={"X-Workspace-ID": WS},
                              json={"title": "Minit Event"})
        event_id = r.json()["id"]
        with patch("app.router_minit.draft_minit_llm",
                   new_callable=lambda: _async_stub(MINIT_DRAFT)):
            r = await client.post(
                f"/api/events/{event_id}/generate-minit",
                headers={"X-Workspace-ID": WS},
                json={"raw_notes": "mesyuarat kelab catur malam tadi, Ali bagi cadangan, "
                                   "kita approve bajet dan Abu kena tempah dewan"},
            )
        assert r.status_code == 200, r.text
        assert r.content[:2] == b"PK"
        doc = Document(io.BytesIO(r.content))
        text = "\n".join(p.text for p in doc.paragraphs)
        # present values appear
        assert "Mesyuarat Jawatankuasa Kelab Catur UM" in text
        # missing values (chairperson, deadline) become the blank marker
        assert "[TIDAK DINYATAKAN]" in text
        # tables: attendance and action items
        assert any("Ali" in c.text for t in doc.tables for row in t.rows for c in row.cells)


@pytest.mark.asyncio
async def test_generate_minit_requires_notes():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/events", headers={"X-Workspace-ID": WS},
                              json={"title": "M2"})
        event_id = r.json()["id"]
        r = await client.post(f"/api/events/{event_id}/generate-minit",
                              headers={"X-Workspace-ID": WS},
                              json={"raw_notes": "short"})
        assert r.status_code == 422  # min_length=20
