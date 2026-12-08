"""FOS-031: context preview builds a minimized, citation-backed context and
a hash that changes whenever question/scope/provider/context changes."""
import pytest

from financeos.domain.ai_context import ContextBuilder
from financeos.errors import NotFoundError
from financeos.ids import new_id, utc_now_iso
from financeos.persistence.db import create_db_engine, init_schema
from financeos.persistence.schema import dataset, dataset_field, dataset_record, normalized_value, source_file, workspace


@pytest.fixture()
def engine():
    eng = create_db_engine("sqlite:///:memory:")
    init_schema(eng)
    return eng


@pytest.fixture()
def seeded(engine):
    now = utc_now_iso()
    wid = new_id()
    sfid = new_id()
    dsid = new_id()
    fid = new_id()
    rid = new_id()
    with engine.begin() as conn:
        conn.execute(
            workspace.insert().values(
                id=wid, name="W", created_at=now, updated_at=now, schema_version=1, synthetic=1
            )
        )
        conn.execute(
            source_file.insert().values(
                id=sfid, workspace_id=wid, original_name="r.csv", media_type="text/csv", format="csv",
                byte_size=10, sha256="a" * 64, archive_key="a" * 64, imported_at=now,
            )
        )
        conn.execute(
            dataset.insert().values(
                id=dsid, workspace_id=wid, source_file_id=sfid, name="Revenue", status="ready", row_count=1,
                created_at=now, parser_version="1", import_options_json="{}",
            )
        )
        conn.execute(
            dataset_field.insert().values(
                id=fid, dataset_id=dsid, ordinal=0, source_name="revenue", display_name="Revenue",
                semantic_type="currency_amount", unit_code=None, currency_code="USD", scale_power10=0,
                required=0, nullable=1, date_format=None, normalization_version="1",
            )
        )
        conn.execute(
            dataset_record.insert().values(
                id=rid, dataset_id=dsid, source_file_id=sfid, source_record_locator="csv:row:1",
                source_record_number=1, raw_record_json="{}", accepted=1,
            )
        )
        conn.execute(
            normalized_value.insert().values(
                id=new_id(), record_id=rid, field_id=fid, value_kind="decimal", value_text="1200000",
                unit_code=None, currency_code="USD", scale_power10=0, normalization_version="1", status="valid",
            )
        )
    return {"workspace_id": wid, "dataset_id": dsid}


def test_build_produces_citation_and_context_text(engine, seeded):
    builder = ContextBuilder(engine)
    ctx = builder.build(
        seeded["workspace_id"], "What was the revenue?", [seeded["dataset_id"]], "fake-deterministic", "fake-v1"
    )
    assert len(ctx["citations"]) == 1
    assert ctx["citations"][0].excerpt == "Revenue=1200000 USD"
    assert "[c1]" in ctx["context_text"]
    assert ctx["estimated_tokens"] >= 1
    assert ctx["data_scope"] == {"dataset_ids": [seeded["dataset_id"]]}


def test_hash_is_deterministic_for_identical_inputs(engine, seeded):
    builder = ContextBuilder(engine)
    ctx1 = builder.build(
        seeded["workspace_id"], "What was the revenue?", [seeded["dataset_id"]], "fake-deterministic", "fake-v1"
    )
    ctx2 = builder.build(
        seeded["workspace_id"], "What was the revenue?", [seeded["dataset_id"]], "fake-deterministic", "fake-v1"
    )
    assert ctx1["context_hash"] == ctx2["context_hash"]


def test_hash_changes_when_question_changes(engine, seeded):
    builder = ContextBuilder(engine)
    ctx1 = builder.build(
        seeded["workspace_id"], "What was the revenue?", [seeded["dataset_id"]], "fake-deterministic", "fake-v1"
    )
    ctx2 = builder.build(
        seeded["workspace_id"], "What was the margin?", [seeded["dataset_id"]], "fake-deterministic", "fake-v1"
    )
    assert ctx1["context_hash"] != ctx2["context_hash"]


def test_hash_changes_when_provider_changes(engine, seeded):
    builder = ContextBuilder(engine)
    ctx1 = builder.build(
        seeded["workspace_id"], "What was the revenue?", [seeded["dataset_id"]], "fake-deterministic", "fake-v1"
    )
    ctx2 = builder.build(
        seeded["workspace_id"], "What was the revenue?", [seeded["dataset_id"]], "other-provider", "fake-v1"
    )
    assert ctx1["context_hash"] != ctx2["context_hash"]


def test_unknown_dataset_raises_not_found(engine, seeded):
    builder = ContextBuilder(engine)
    with pytest.raises(NotFoundError):
        builder.build(seeded["workspace_id"], "q", ["missing-dataset"], "fake-deterministic", "fake-v1")
