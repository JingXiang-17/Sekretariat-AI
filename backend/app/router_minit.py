"""Formal BM Minit Mesyuarat endpoint (F4/F9, workflow doc stage 4A).

POST /api/events/{event_id}/generate-minit — drafts raw notes (mixed BM /
English / Manglish) into structured formal Malaysian administrative BM via
the ILMU model, then renders the .docx through minit_export.render_minit_docx.
Zero-Fabrication Rule: the prompt forbids guessing; code-side every missing
slot becomes [TIDAK DINYATAKAN] regardless of what the model returns.
"""
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_session
from .errors import AppError, ExtractionError, NotFoundError
from .llm import acquire_llm_slot, get_ilmu_client, release_llm_slot
from .minit_export import BLANK, render_minit_docx
from .models import Event
from .router_ingest import get_workspace_id, _get_event

logger = logging.getLogger(__name__)
router = APIRouter()


class MinitRequest(BaseModel):
    raw_notes: str = Field(min_length=20, max_length=20000)
    meeting_title: str | None = None
    meeting_date: str | None = None
    meeting_time: str | None = None
    meeting_venue: str | None = None
    chairperson: str | None = None

    model_config = ConfigDict(extra="ignore")


SYSTEM_MINIT = """Anda pen setiausaha pentadbiran Malaysia. Tukarkan nota mesyuarat tidak
formal (Bahasa Melayu, Inggeris, atau Manglish bercampur) kepada Minit Mesyuarat
rasmi dalam Bahasa Melayu pentadbiran Malaysia.

PERATURAN KETAT (ZERO-FABRICATION):
- Gunakan HANYA maklumat dalam nota yang diberikan. JANGAN mereka-reka, JANGAN
  meneka, JANGAN lengkapkan apa-apa yang tiada.
- Sebarang maklumat yang tidak ada dalam nota mesti dikeluarkan sebagai null.
- Jangan kira jumlah wang atau tarikh yang tidak dinyatakan.
- Balas dengan JSON sahaja mengikut skema ini:
{"meeting_title": string|null,
 "meeting_date": string|null,
 "meeting_time": string|null,
 "meeting_venue": string|null,
 "chairperson": string|null,
 "attendance": [{"name": string|null, "role": string|null}],
 "agenda_items": [{"title": string|null, "discussion": string|null, "decision": string|null}],
 "action_items": [{"task": string|null, "pic": string|null, "deadline": string|null}]}"""


async def draft_minit_llm(notes: str, metadata: dict) -> dict:
    """One ILMU call: raw notes + optional metadata -> structured Minit JSON.
    Values the model omits stay absent; the renderer inserts [TIDAK DINYATAKAN]."""
    import json
    from .config import get_settings

    supplied = {k: v for k, v in metadata.items() if v}
    user_prompt = notes
    if supplied:
        user_prompt = (
            "Maklumat diberikan oleh pengguna (jika bercanggah dengan nota, "
            "utamakan maklumat pengguna):\n"
            + json.dumps(supplied, ensure_ascii=False)
            + "\n\nNota mesyuarat:\n" + notes
        )

    client = get_ilmu_client()
    kwargs = dict(
        model=get_settings().ilmu_model,
        temperature=0,
        max_tokens=2000,
        messages=[
            {"role": "system", "content": SYSTEM_MINIT},
            {"role": "user", "content": user_prompt},
        ],
    )
    await acquire_llm_slot()
    try:
        try:
            resp = await client.chat.completions.create(
                response_format={"type": "json_object"}, **kwargs
            )
        except Exception as exc:
            if type(exc).__name__ in ("APIConnectionError", "AuthenticationError"):
                raise ExtractionError(
                    "The ILMU API could not be reached. Check connectivity and "
                    "ILMU_API_KEY, then try again."
                ) from exc
            logger.info("json_object rejected, retrying without it: %s", type(exc).__name__)
            resp = await client.chat.completions.create(**kwargs)
        content = resp.choices[0].message.content or "{}"
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise ExtractionError("Minit drafting returned invalid JSON.") from exc
    finally:
        release_llm_slot()


@router.post("/events/{event_id}/generate-minit")
async def generate_minit(
    event_id: str,
    body: MinitRequest,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)

    metadata = {
        "meeting_title": body.meeting_title,
        "meeting_date": body.meeting_date,
        "meeting_time": body.meeting_time,
        "meeting_venue": body.meeting_venue,
        "chairperson": body.chairperson,
    }
    drafted = await draft_minit_llm(body.raw_notes, metadata)

    minit = {
        **drafted,
        **{k: v for k, v in metadata.items() if v},
    }
    content = render_minit_docx(minit)
    if not content:
        raise AppError("Minit rendering produced an empty document.", "internal_error")

    safe_title = "".join(c for c in (event.title or "event") if c.isalnum() or c in " -_")[:60].strip()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="minit_mesyuarat_{safe_title or "event"}.docx"'},
    )


def _blank_marker() -> str:
    return BLANK  # exported for tests asserting the zero-fabrication marker
