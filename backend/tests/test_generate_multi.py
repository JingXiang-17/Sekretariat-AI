"""generate-multi: many-to-many Jana Dokumen flow (templates + data docs
classified + code-ordered, optional notes -> Minit section)."""
import io
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from docx import Document as DocxReader
from httpx import ASGITransport, AsyncClient

from app.main import app

WS = "aaaa6600-0000-0000-0000-000000000001"


@pytest.mark.asyncio
async def test_generate_multi_orders_docs_by_type():
    """Docs classified borang_2/borang_8 render in code-defined order
    (borang_8 first) regardless of upload order."""
    from app.router_generate_multi import _ordered_docs

    def fake_doc(doc_id, doc_type, uploaded):
        return SimpleNamespace(id=doc_id, file_name=f"{doc_id}.docx",
                               doc_type=doc_type, uploaded_at=uploaded)

    t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
    by_doc = {
        "b2": {"doc": fake_doc("b2", "borang_2", t0), "fields": {}},
        "b8": {"doc": fake_doc("b8", "borang_8", t0.replace(hour=5)), "fields": {}},
    }
    ordered = [e["doc"].id for e in _ordered_docs(by_doc)]
    assert ordered == ["b8", "b2"], "borang_8 must render before borang_2"


@pytest.mark.asyncio
async def test_generate_multi_route_renders_combined_docx():
    from app.database import init_db, SessionLocal
    from app.models import Document, Event, ExtractedField

    await init_db()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        async with SessionLocal() as s:
            ev = Event(workspace_id=WS, title="Jana Multi Test", status="VERIFIED")
            s.add(ev)
            await s.flush()
            for doc_type, name in (("borang_8", "borang8_loan.docx"),
                                   ("borang_2", "borang2_approval.docx")):
                d = Document(event_id=ev.id, workspace_id=WS, file_name=name,
                             file_hash=f"gm-{doc_type}", doc_type=doc_type)
                s.add(d)
                await s.flush()
                s.add(ExtractedField(
                    document_id=d.id, field_name="event_name",
                    field_value=json.dumps({"raw": "Program Jana", "normalised": None}),
                    source_quote="Program Jana", location="Body", is_verified=True))
            await s.commit()
            eid = ev.id

        r = await c.post(f"/api/events/{eid}/generate-multi",
                         headers={"X-Workspace-ID": WS}, json={})
        assert r.status_code == 200, r.text
        doc = DocxReader(io.BytesIO(r.content))
        text = "\n".join(p.text for p in doc.paragraphs)
        # both groups present, ordered borang_8 first
        assert "Borang 8" in text
        assert "Borang 2" in text
        assert text.index("Borang 8") < text.index("Borang 2")
        # unwrapped field value, no wrapper leakage
        assert "Program Jana" in text
        assert "{'raw'" not in text


@pytest.mark.asyncio
async def test_generate_multi_empty_rejected():
    from app.database import init_db, SessionLocal
    from app.models import Event

    await init_db()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        async with SessionLocal() as s:
            ev = Event(workspace_id=WS, title="Empty", status="VERIFIED")
            s.add(ev)
            await s.commit()
            eid = ev.id
        r = await c.post(f"/api/events/{eid}/generate-multi",
                         headers={"X-Workspace-ID": WS}, json={})
        assert r.status_code == 404
