"""LLM extraction via the ILMU API (extraction skill §3–4).

Classify with the fast model on the first chunks; extract with the main model
at temperature=0. The model returns chunk_ids; code verifies provenance and
fills location / quoted_snippet from the real chunk. Unknown id or a value not
present in its chunk -> value becomes null with a warning. Never fabricated.
"""
import asyncio
import json
import logging
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, ValidationError

from .config import get_settings
from .errors import ExtractionError
from .llm import acquire_llm_slot, get_ilmu_client, release_llm_slot
from .normalize import normalize_amount, normalize_date
from .parsers import Chunk

logger = logging.getLogger(__name__)


# ---------- wire schema ----------

class ScalarField(BaseModel):
    value: str | None = None
    chunk_id: str | None = None


class BudgetItem(BaseModel):
    item: str | None = None
    proposed_rm: str | None = None
    approved_rm: str | None = None
    actual_rm: str | None = None
    chunk_id: str | None = None


class BudgetSectionItem(BaseModel):
    description: str | None = None
    # final resolved amount only (see prompt rules) — plain text like "RM160"
    line_total: str | None = None
    chunk_id: str | None = None


class BudgetSection(BaseModel):
    section_name: str | None = None
    items: list[BudgetSectionItem] = []
    declared_total: str | None = None   # e.g. "Jumlah : RM 500.00"
    chunk_id: str | None = None         # chunk holding the section heading/total


class AjkMember(BaseModel):
    name: str | None = None
    matric_no: str | None = None
    role: str | None = None
    chunk_id: str | None = None


class ActionItem(BaseModel):
    task: str | None = None
    pic: str | None = None
    deadline: str | None = None
    chunk_id: str | None = None


class ListItem(BaseModel):
    value: str | None = None
    chunk_id: str | None = None


class ExtractionOutput(BaseModel):
    doc_type: str = "other"
    fields: dict = {}
    section_headings: list[ScalarField] = []


# ---------- provenance helpers ----------

def _normalize_for_match(text: str) -> str:
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    return text.strip()


def _value_in_chunk(value: str, chunk_text: str, is_amount: bool) -> bool:
    hay = _normalize_for_match(chunk_text)
    needle = _normalize_for_match(value)
    if is_amount:
        # ignore thousands separators when matching amounts
        hay_nosep = hay.replace(",", "")
        needle_nosep = needle.replace(",", "")
        return needle_nosep in hay_nosep
    return needle in hay


@dataclass
class VerifiedField:
    field_name: str
    raw_value: str | None            # as written in the document
    normalised: object | None        # Decimal / ISO date / dict / list
    chunk_id: str | None
    location: str | None
    quoted_snippet: str | None
    warning: str | None = None


@dataclass
class ExtractionResult:
    doc_type: str
    fields: list[VerifiedField] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    section_headings: list[str] = field(default_factory=list)


# ---------- prompts ----------

def _chunks_prompt(chunks: list[Chunk], max_chars: int) -> str:
    lines = []
    budget = max_chars
    for c in chunks:
        line = f"[{c.id}] {c.location}: {c.text}"
        if len(line) > budget:
            break
        budget -= len(line)
        lines.append(line)
    return "\n".join(lines)


SYSTEM_EXTRACT = """You extract structured data from Malaysian club documents (Kertas Kerja, Minit Mesyuarat, Budget Tracker). Rules:
- Use ONLY the provided chunks. Return null for anything absent. Never infer or compute.
- Every non-null value MUST cite the chunk_id it came from, and its text must appear verbatim in that chunk.
- Copy text exactly as written. Never compute totals.
- Respond with JSON only, matching this schema:
{"doc_type": "kertas_kerja|minit_mesyuarat|budget_tracker|other",
 "fields": {
   "event_name": {"value": "...", "chunk_id": "cN"} | null,
   "event_dates": [{"value": "...", "chunk_id": "cN"}],
   "venue": {"value": "...", "chunk_id": "cN"} | null,
   "approval_status": {"value": "...", "chunk_id": "cN"} | null,
   "budget_items": [{"item": "...", "proposed_rm": "...", "approved_rm": null, "actual_rm": null, "chunk_id": "cN"}],
   "budget_sections": [{"section_name": "Sumber Kewangan | Anggaran Perbelanjaan | ...",
                          "items": [{"description": "...", "line_total": "RM160", "chunk_id": "cN"}],
                          "declared_total": "Jumlah : RM 500.00" | null,
                          "chunk_id": "cN"}],
   "budget_total_proposed": {"value": "...", "chunk_id": "cN"} | null,
   "budget_total_approved": {"value": "...", "chunk_id": "cN"} | null,
   "budget_total_actual": {"value": "...", "chunk_id": "cN"} | null,
   "ajk_list": [{"name": "...", "matric_no": "...", "role": "...", "chunk_id": "cN"}],
   "pics": [{"value": "...", "chunk_id": "cN"}],
   "decisions": [{"value": "...", "chunk_id": "cN"}],
   "action_items": [{"task": "...", "pic": "...", "deadline": "...", "chunk_id": "cN"}]
 },
 "section_headings": [{"value": "...", "chunk_id": "cN"}]}

BUDGET SECTIONS (Sumber Kewangan / Anggaran Perbelanjaan):
- Extract each budget section separately into budget_sections. Do NOT merge them.
- For every line item, line_total MUST be the FINAL RESOLVED AMOUNT written in the
  document, not a unit price and not a computed value:
  * "Pingat : RM 8 X 20 = RM160"        -> line_total "RM160"
  * "Sewaan Catur RM 10 x 30 set catur = RM300" -> line_total "RM300"
  * "Yuran Arbiter RM RM 40" (typo, no formula) -> line_total "RM RM 40"
- Copy the amount text exactly as written (including double "RM RM" typos or
  missing spaces like "RM160"); downstream parsing handles those.
- declared_total is the section's own total line (e.g. "Jumlah : RM 500.00"),
  or null when the section states none. NEVER calculate a total yourself.
- Do NOT decide whether items sum to the total — that check happens elsewhere."""


SYSTEM_CLASSIFY = """Classify the document type from the excerpt. Respond with JSON only:
{"doc_type": "kertas_kerja|minit_mesyuarat|budget_tracker|borang_8|borang_2|borang_lain|other"}
Borang 8 = equipment/venue loan form (Pinjaman Peralatan/tempat).
Borang 2 = program approval form (Kebeneran/Kebenaran Program).
borang_lain = any other borang/form not listed. other = anything else."""


# ---------- ILMU calls ----------

async def _chat_json(system: str, user: str, model: str, max_tokens: int) -> dict:
    client = get_ilmu_client()
    kwargs = dict(
        model=model,
        temperature=0,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    await acquire_llm_slot()
    try:
        try:
            resp = await client.chat.completions.create(
                response_format={"type": "json_object"}, **kwargs
            )
        except Exception as exc:
            # JSON mode may be rejected by the API — fall back (extraction skill §3);
            # connection/auth failures are surfaced as llm_unavailable (503).
            if type(exc).__name__ in ("APIConnectionError", "AuthenticationError"):
                raise ExtractionError(
                    "The ILMU API could not be reached. Check connectivity and "
                    "ILMU_API_KEY, then try again."
                ) from exc
            logger.info("json_object rejected, retrying without it: %s", type(exc).__name__)
            resp = await client.chat.completions.create(**kwargs)
        usage = getattr(resp, "usage", None)
        if usage:
            logger.info(
                "ILMU usage: prompt=%s completion=%s",
                getattr(usage, "prompt_tokens", "?"),
                getattr(usage, "completion_tokens", "?"),
            )
        return json.loads(resp.choices[0].message.content or "{}")
    finally:
        release_llm_slot()


async def classify(chunks: list[Chunk]) -> str:
    first_text = "\n".join(c.text for c in chunks[:8])[:1500]
    data = await _chat_json(
        SYSTEM_CLASSIFY, first_text, get_settings().ilmu_model_fast, 100
    )
    doc_type = str(data.get("doc_type", "other"))
    return doc_type if doc_type in {
        "kertas_kerja", "minit_mesyuarat", "budget_tracker",
        "borang_8", "borang_2", "borang_lain", "other",
    } else "other"


# ---------- extraction + code-side provenance verification ----------

def _verify_scalar(name: str, raw: dict | None, chunks_by_id: dict[str, Chunk],
                   result: ExtractionResult, is_amount: bool,
                   window_text: dict | None = None) -> None:
    if not raw or not raw.get("value"):
        return
    value, cid = str(raw["value"]), raw.get("chunk_id")
    chunk = chunks_by_id.get(cid or "")
    if chunk is None:
        result.fields.append(VerifiedField(name, None, None, cid, None, None,
                                           f"Rejected: unknown chunk id {cid!r}"))
        result.warnings.append(f"{name}: rejected (unknown chunk id {cid!r})")
        return
    # PDF lines land in separate chunks, so a value may wrap across the line
    # break; check the cited chunk, then the window joined with its neighbours.
    ok = _value_in_chunk(value, chunk.text, is_amount) or (
        window_text is not None
        and cid in window_text
        and _value_in_chunk(value, window_text[cid], is_amount)
    )
    if not ok:
        result.fields.append(VerifiedField(name, None, None, cid, None, None,
                                           f"Rejected: value not found in {cid}"))
        result.warnings.append(f"{name}: rejected (not verbatim in {cid})")
        return
    norm = normalize_amount(value).value if is_amount else None
    result.fields.append(VerifiedField(name, value, norm, cid, chunk.location,
                                       chunk.text[:300]))


def _verify_list_item(name: str, values: dict, chunks_by_id: dict[str, Chunk],
                      result: ExtractionResult, amount_keys: tuple = (),
                      window_text: dict | None = None) -> dict | None:
    cid = values.get("chunk_id")
    chunk = chunks_by_id.get(cid or "")
    if chunk is None:
        result.warnings.append(f"{name}: item rejected (unknown chunk id {cid!r})")
        return None
    texts = [chunk.text]
    if window_text is not None and cid in window_text:
        texts.append(window_text[cid])
    item = {}
    ok = False
    for k, v in values.items():
        if k == "chunk_id" or v is None:
            continue
        v = str(v)
        is_amount = k in amount_keys
        if any(_value_in_chunk(v, text, is_amount) for text in texts):
            item[k] = {"raw": v, "normalised": (normalize_amount(v).value if is_amount else None)}
            ok = True
        else:
            item[k] = None
            result.warnings.append(f"{name}.{k}: value not verbatim in {cid}, set to null")
    if not ok:
        return None
    item["chunk_id"] = cid
    item["location"] = chunk.location
    item["quoted_snippet"] = chunk.text[:300]
    return item


def build_extraction_result(data: dict, chunks: list[Chunk]) -> ExtractionResult:
    """Validate raw LLM output with Pydantic, then verify provenance in code."""
    result = ExtractionResult(doc_type="other")
    try:
        parsed = ExtractionOutput.model_validate(data)
    except ValidationError as exc:
        raise ExtractionError(f"Extraction output failed validation: {exc}") from exc

    chunks_by_id = {c.id: c for c in chunks}
    f = parsed.fields

    # Line-wrap window: each chunk's text joined with its two neighbours, so
    # values broken across PDF lines can still match verbatim.
    window_text = {
        c.id: " ".join(x.text for x in chunks[max(0, i - 1):i + 2])
        for i, c in enumerate(chunks)
    }

    scalars = {
        "event_name": False, "venue": False, "approval_status": False,
        "budget_total_proposed": True, "budget_total_approved": True,
        "budget_total_actual": True,
    }
    for name, is_amount in scalars.items():
        raw = f.get(name)
        _verify_scalar(name, raw, chunks_by_id, result, is_amount,
                       window_text=window_text)

    for item in f.get("event_dates") or []:
        if not isinstance(item, dict) or not item.get("value"):
            continue
        got = _verify_list_item("event_dates", item, chunks_by_id, result, window_text=window_text)
        if got:
            norm = normalize_date(got["value"]["raw"]).value
            got["value"]["normalised"] = norm
            result.fields.append(VerifiedField("event_dates", got["value"]["raw"],
                                               norm, got["chunk_id"], got["location"],
                                               got["quoted_snippet"]))

    for item in f.get("budget_items") or []:
        if not isinstance(item, dict):
            continue
        got = _verify_list_item("budget_items", item, chunks_by_id, result,
                                amount_keys=("proposed_rm", "approved_rm", "actual_rm"),
                                window_text=window_text)
        if got:
            result.fields.append(VerifiedField("budget_items", json.dumps(got, default=str),
                                               got, got["chunk_id"], got["location"],
                                               got["quoted_snippet"]))

    for section in f.get("budget_sections") or []:
        if not isinstance(section, dict):
            continue
        sec_name = section.get("section_name")
        items = []
        for item in section.get("items") or []:
            if not isinstance(item, dict):
                continue
            got = _verify_list_item(
                "budget_sections", item, chunks_by_id, result,
                amount_keys=("line_total",), window_text=window_text,
            )
            if got:
                items.append({
                    "description": got.get("description"),
                    "line_total": got.get("line_total"),
                })
        declared = None
        if section.get("declared_total"):
            got_total = _verify_list_item(
                "budget_sections", {"value": section["declared_total"],
                                    "chunk_id": section.get("chunk_id")},
                chunks_by_id, result, window_text=window_text,
            )
            if got_total:
                declared = got_total.get("value", {}).get("raw")
        if items or declared:
            payload = {"section_name": sec_name, "items": items,
                       "declared_total": declared}
            # provenance chunk for the section (heading / total location)
            cid = section.get("chunk_id")
            chunk = chunks_by_id.get(cid or "")
            result.fields.append(VerifiedField(
                "budget_sections", json.dumps(payload, default=str), payload,
                cid, chunk.location if chunk else None,
                (chunk.text[:300] if chunk else (items[0].get("line_total") or {}).get("raw") if items else None),
            ))

    for list_name in ("pics", "decisions"):
        for item in f.get(list_name) or []:
            if not isinstance(item, dict) or not item.get("value"):
                continue
            got = _verify_list_item(list_name, item, chunks_by_id, result, window_text=window_text)
            if got:
                result.fields.append(VerifiedField(list_name, got["value"]["raw"],
                                                   got["value"]["raw"], got["chunk_id"],
                                                   got["location"], got["quoted_snippet"]))

    for item in f.get("ajk_list") or []:
        if not isinstance(item, dict):
            continue
        got = _verify_list_item("ajk_list", item, chunks_by_id, result, window_text=window_text)
        if got:
            result.fields.append(VerifiedField("ajk_list", json.dumps(got, default=str),
                                               got, got["chunk_id"], got["location"],
                                               got["quoted_snippet"]))

    for item in f.get("action_items") or []:
        if not isinstance(item, dict):
            continue
        got = _verify_list_item("action_items", item, chunks_by_id, result, window_text=window_text)
        if got:
            result.fields.append(VerifiedField("action_items", json.dumps(got, default=str),
                                               got, got["chunk_id"], got["location"],
                                               got["quoted_snippet"]))

    # Section headings for the checklist audit: values rejected unless they
    # appear verbatim in their cited chunk (same provenance rule as fields).
    for raw in parsed.section_headings:
        value, cid = raw.value, raw.chunk_id
        if not value:
            continue
        chunk = chunks_by_id.get(cid or "")
        if chunk is not None and _value_in_chunk(value, chunk.text, False):
            result.section_headings.append(value)

    return result


async def extract(chunks: list[Chunk]) -> ExtractionResult:
    """One extraction call per document (token-efficient skill §5)."""
    s = get_settings()
    prompt = _chunks_prompt(chunks, s.max_input_chars)
    data = await _chat_json(SYSTEM_EXTRACT, prompt, s.ilmu_model, 2000)

    if not data or "fields" not in data:
        # one retry with the validation error appended (extraction skill §3)
        data = await _chat_json(
            SYSTEM_EXTRACT,
            prompt + '\n\nYour previous reply was not valid JSON with a "fields" key. Try again.',
            s.ilmu_model, 2000,
        )
        if not data or "fields" not in data:
            raise ExtractionError("Extraction returned invalid JSON after retry.")

    result = build_extraction_result(data, chunks)
    return result
