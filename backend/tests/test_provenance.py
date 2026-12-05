"""Provenance verification tests (mock the LLM — no real calls)."""
import pytest

from app.extractor import (
    Chunk,
    ExtractionOutput,
    ExtractionResult,
    VerifiedField,
    _value_in_chunk,
    build_extraction_result,
)


def test_value_in_chunk():
    assert _value_in_chunk("RM 500.00", "Hadiah Johan | RM 500.00", is_amount=True)
    assert _value_in_chunk("RM 1,250.00", "Jumlah: RM 1250.00", is_amount=True)
    assert _value_in_chunk("Dewan Kuliah A", "Tempat: Dewan Kuliah A, FSKTM", is_amount=False)
    assert not _value_in_chunk("Dewan Kuliah B", "Tempat: Dewan Kuliah A", is_amount=False)


def _chunks():
    return [
        Chunk("c1", "Section: Maklumat Program", "paragraph",
              "Nama Program: Kejohanan Catur Terbuka UM 2026"),
        Chunk("c2", "Section: Maklumat Program", "paragraph", "Tarikh: 5 Disember 2026"),
        Chunk("c3", "Section: Maklumat Program", "paragraph",
              "Tempat: Dewan Kuliah A, Fakulti Sains Komputer"),
        Chunk("c9", "Table 1, Row 2", "table_row", "Hadiah Johan | RM 500.00 | |"),
        Chunk("c10", "Table 1, Row 3", "table_row", "Sewaan Dewan | RM 300.00 | |"),
        Chunk("c11", "Table 1, Row 4", "table_row", "Jumlah | RM 800.00 | |"),
    ]


def _llm_output(event_name_chunk="c1"):
    return {
        "doc_type": "kertas_kerja",
        "fields": {
            "event_name": {"value": "Kejohanan Catur Terbuka UM 2026", "chunk_id": event_name_chunk},
            "event_dates": [{"value": "5 Disember 2026", "chunk_id": "c2"}],
            "venue": {"value": "Dewan Kuliah A, Fakulti Sains Komputer", "chunk_id": "c3"},
            "approval_status": None,
            "budget_items": [
                {"item": "Hadiah Johan", "proposed_rm": "RM 500.00", "approved_rm": None,
                 "actual_rm": None, "chunk_id": "c9"},
                {"item": "Sewaan Dewan", "proposed_rm": "RM 300.00", "approved_rm": None,
                 "actual_rm": None, "chunk_id": "c10"},
            ],
            "budget_total_proposed": {"value": "RM 800.00", "chunk_id": "c11"},
            "budget_total_approved": None,
            "budget_total_actual": None,
            "ajk_list": [],
            "pics": [],
            "decisions": [],
            "action_items": [],
        },
    }


def test_hallucinated_value_rejected_with_warning():
    data = _llm_output()
    data["fields"]["event_name"] = {"value": "Turnamen Catur Kebangsaan", "chunk_id": "c1"}
    result = build_extraction_result(data, _chunks())
    event_name = next(f for f in result.fields if f.field_name == "event_name")
    assert event_name.raw_value is None
    assert any("rejected" in w for w in result.warnings)


def test_unknown_chunk_id_rejected():
    data = _llm_output(event_name_chunk="c99")
    result = build_extraction_result(data, _chunks())
    event_name = next(f for f in result.fields if f.field_name == "event_name")
    assert event_name.raw_value is None
    assert any("unknown chunk id" in w for w in result.warnings)


def test_valid_output_passes_with_snippet_from_chunk():
    result = build_extraction_result(_llm_output(), _chunks())
    venue = next(f for f in result.fields if f.field_name == "venue")
    assert venue.raw_value == "Dewan Kuliah A, Fakulti Sains Komputer"
    assert venue.location == "Section: Maklumat Program"
    assert venue.quoted_snippet.startswith("Tempat: Dewan Kuliah A")
    total = next(f for f in result.fields if f.field_name == "budget_total_proposed")
    from decimal import Decimal
    assert total.normalised == Decimal("800.00")


def test_pydantic_validation():
    out = ExtractionOutput.model_validate(_llm_output())
    assert out.doc_type == "kertas_kerja"
    assert "budget_items" in out.fields


def test_absent_fields_null():
    result = build_extraction_result(_llm_output(), _chunks())
    names = [f.field_name for f in result.fields]
    assert "approval_status" not in names  # null input -> no fabricated row
