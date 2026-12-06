"""SQLAlchemy Core schema mirroring 03-data-model.md's SQLite DDL exactly.

Core (not ORM) tables are used deliberately: repositories issue explicit,
parameterized statements, financial decimals are TEXT end-to-end, and the
schema stays a direct, auditable mirror of the spec DDL.
"""
from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData()

workspace = Table(
    "workspace",
    metadata,
    Column("id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    Column("schema_version", Integer, nullable=False),
    Column("synthetic", Integer, nullable=False, server_default="0"),
    CheckConstraint("length(name) BETWEEN 1 AND 120", name="ck_workspace_name_len"),
    CheckConstraint("synthetic IN (0,1)", name="ck_workspace_synthetic"),
)

source_file = Table(
    "source_file",
    metadata,
    Column("id", Text, primary_key=True),
    Column("workspace_id", Text, ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False),
    Column("original_name", Text, nullable=False),
    Column("media_type", Text, nullable=False),
    Column("format", Text, nullable=False),
    Column("byte_size", Integer, nullable=False),
    Column("sha256", Text, nullable=False),
    Column("archive_key", Text, nullable=False),
    Column("imported_at", Text, nullable=False),
    CheckConstraint("format IN ('csv','json','jsonl')", name="ck_source_file_format"),
    CheckConstraint("byte_size >= 0", name="ck_source_file_size"),
    UniqueConstraint("workspace_id", "sha256", "id", name="uq_source_file_hash"),
)

dataset = Table(
    "dataset",
    metadata,
    Column("id", Text, primary_key=True),
    Column("workspace_id", Text, ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False),
    Column("source_file_id", Text, ForeignKey("source_file.id", ondelete="RESTRICT"), nullable=False),
    Column("name", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("row_count", Integer, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("parser_version", Text, nullable=False),
    Column("import_options_json", Text, nullable=False),
    CheckConstraint("status IN ('ready','partial','invalid')", name="ck_dataset_status"),
    CheckConstraint("row_count >= 0", name="ck_dataset_row_count"),
    UniqueConstraint("workspace_id", "id", name="uq_dataset_workspace"),
)

dataset_field = Table(
    "dataset_field",
    metadata,
    Column("id", Text, primary_key=True),
    Column("dataset_id", Text, ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("source_name", Text, nullable=False),
    Column("display_name", Text, nullable=False),
    Column("semantic_type", Text, nullable=False),
    Column("unit_code", Text),
    Column("currency_code", Text),
    Column("scale_power10", Integer, nullable=False, server_default="0"),
    Column("required", Integer, nullable=False, server_default="0"),
    Column("nullable", Integer, nullable=False, server_default="1"),
    Column("date_format", Text),
    Column("normalization_version", Text, nullable=False),
    CheckConstraint(
        "semantic_type IN ('text','integer','decimal','date','datetime','boolean',"
        "'currency_amount','percentage','quantity')",
        name="ck_dataset_field_semantic_type",
    ),
    CheckConstraint("currency_code IS NULL OR length(currency_code) = 3", name="ck_dataset_field_currency_len"),
    UniqueConstraint("dataset_id", "ordinal", name="uq_dataset_field_ordinal"),
    UniqueConstraint("dataset_id", "source_name", name="uq_dataset_field_source_name"),
)

dataset_record = Table(
    "dataset_record",
    metadata,
    Column("id", Text, primary_key=True),
    Column("dataset_id", Text, ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False),
    Column("source_file_id", Text, ForeignKey("source_file.id", ondelete="RESTRICT"), nullable=False),
    Column("source_record_locator", Text, nullable=False),
    Column("source_record_number", Integer, nullable=False),
    Column("raw_record_json", Text, nullable=False),
    Column("accepted", Integer, nullable=False),
    CheckConstraint("source_record_number > 0", name="ck_dataset_record_number"),
    CheckConstraint("accepted IN (0,1)", name="ck_dataset_record_accepted"),
    UniqueConstraint("dataset_id", "source_record_number", name="uq_dataset_record_number"),
)

raw_value = Table(
    "raw_value",
    metadata,
    Column("id", Text, primary_key=True),
    Column("record_id", Text, ForeignKey("dataset_record.id", ondelete="CASCADE"), nullable=False),
    Column("field_id", Text, ForeignKey("dataset_field.id", ondelete="CASCADE"), nullable=False),
    Column("value_kind", Text, nullable=False),
    Column("raw_text", Text),
    Column("raw_json", Text),
    CheckConstraint(
        "value_kind IN ('null','string','number','boolean','object','array')", name="ck_raw_value_kind"
    ),
    UniqueConstraint("record_id", "field_id", name="uq_raw_value_record_field"),
)

normalized_value = Table(
    "normalized_value",
    metadata,
    Column("id", Text, primary_key=True),
    Column("record_id", Text, ForeignKey("dataset_record.id", ondelete="CASCADE"), nullable=False),
    Column("field_id", Text, ForeignKey("dataset_field.id", ondelete="CASCADE"), nullable=False),
    Column("value_kind", Text, nullable=False),
    Column("value_text", Text),
    Column("unit_code", Text),
    Column("currency_code", Text),
    Column("scale_power10", Integer, nullable=False, server_default="0"),
    Column("normalization_version", Text, nullable=False),
    Column("status", Text, nullable=False),
    CheckConstraint(
        "value_kind IN ('null','text','integer','decimal','date','datetime','boolean')",
        name="ck_normalized_value_kind",
    ),
    CheckConstraint("status IN ('valid','missing','invalid')", name="ck_normalized_value_status"),
    UniqueConstraint("record_id", "field_id", name="uq_normalized_value_record_field"),
)

validation_issue = Table(
    "validation_issue",
    metadata,
    Column("id", Text, primary_key=True),
    Column("dataset_id", Text, ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False),
    Column("record_id", Text, ForeignKey("dataset_record.id", ondelete="CASCADE")),
    Column("field_id", Text, ForeignKey("dataset_field.id", ondelete="CASCADE")),
    Column("code", Text, nullable=False),
    Column("severity", Text, nullable=False),
    Column("message", Text, nullable=False),
    Column("details_json", Text, nullable=False, server_default="{}"),
    CheckConstraint("severity IN ('error','warning','info')", name="ck_validation_issue_severity"),
)

metric_definition = Table(
    "metric_definition",
    metadata,
    Column("id", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("name", Text, nullable=False),
    Column("formula", Text, nullable=False),
    Column("input_types_json", Text, nullable=False),
    Column("output_type", Text, nullable=False),
    Column("deterministic", Integer, nullable=False),
    CheckConstraint("deterministic = 1", name="ck_metric_definition_deterministic"),
)

analysis_run = Table(
    "analysis_run",
    metadata,
    Column("id", Text, primary_key=True),
    Column("workspace_id", Text, ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False),
    Column("metric_id", Text, nullable=False),
    Column("metric_version", Integer, nullable=False),
    Column("parameters_json", Text, nullable=False),
    Column("scope_json", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("started_at", Text, nullable=False),
    Column("completed_at", Text, nullable=False),
    Column("engine_version", Text, nullable=False),
    CheckConstraint("status IN ('complete','failed')", name="ck_analysis_run_status"),
)

derived_value = Table(
    "derived_value",
    metadata,
    Column("id", Text, primary_key=True),
    Column("analysis_run_id", Text, ForeignKey("analysis_run.id", ondelete="CASCADE"), nullable=False),
    Column("field_id", Text, ForeignKey("dataset_field.id", ondelete="SET NULL")),
    Column("ordinal", Integer, nullable=False),
    Column("dimension_key_json", Text, nullable=False),
    Column("value_text", Text),
    Column("value_kind", Text, nullable=False),
    Column("unit_code", Text),
    Column("currency_code", Text),
    Column("scale_power10", Integer, nullable=False, server_default="0"),
    UniqueConstraint("analysis_run_id", "ordinal", name="uq_derived_value_ordinal"),
)

lineage_edge = Table(
    "lineage_edge",
    metadata,
    Column("derived_value_id", Text, ForeignKey("derived_value.id", ondelete="CASCADE"), primary_key=True),
    Column("record_id", Text, ForeignKey("dataset_record.id", ondelete="CASCADE"), primary_key=True),
    Column("field_id", Text, ForeignKey("dataset_field.id", ondelete="SET NULL"), primary_key=True),
    Column("role", Text, nullable=False, server_default="input"),
)

ai_conversation = Table(
    "ai_conversation",
    metadata,
    Column("id", Text, primary_key=True),
    Column("workspace_id", Text, ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False),
    Column("title", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    Column("save_enabled", Integer, nullable=False),
    CheckConstraint("save_enabled IN (0,1)", name="ck_ai_conversation_save_enabled"),
)

ai_message = Table(
    "ai_message",
    metadata,
    Column("id", Text, primary_key=True),
    Column("conversation_id", Text, ForeignKey("ai_conversation.id", ondelete="CASCADE"), nullable=False),
    Column("role", Text, nullable=False),
    Column("content", Text, nullable=False),
    Column("provider_id", Text),
    Column("model_id", Text),
    Column("created_at", Text, nullable=False),
    Column("context_hash", Text),
    Column("consent_id", Text),
    Column("status", Text, nullable=False),
    CheckConstraint("role IN ('user','assistant')", name="ck_ai_message_role"),
)

ai_citation = Table(
    "ai_citation",
    metadata,
    Column("id", Text, primary_key=True),
    Column("message_id", Text, ForeignKey("ai_message.id", ondelete="CASCADE"), nullable=False),
    Column("dataset_id", Text, ForeignKey("dataset.id", ondelete="CASCADE")),
    Column("record_id", Text, ForeignKey("dataset_record.id", ondelete="CASCADE")),
    Column("derived_value_id", Text, ForeignKey("derived_value.id", ondelete="CASCADE")),
    Column("field_id", Text, ForeignKey("dataset_field.id", ondelete="SET NULL")),
    Column("locator_json", Text, nullable=False),
    Column("excerpt", Text),
)

ai_consent = Table(
    "ai_consent",
    metadata,
    Column("id", Text, primary_key=True),
    Column("workspace_id", Text, ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False),
    Column("provider_id", Text, nullable=False),
    Column("context_hash", Text, nullable=False),
    Column("scope_json", Text, nullable=False),
    Column("consented_at", Text, nullable=False),
    Column("revoked_at", Text),
)

portfolio = Table(
    "portfolio",
    metadata,
    Column("id", Text, primary_key=True),
    Column("workspace_id", Text, ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False),
    Column("name", Text, nullable=False),
    Column("base_currency", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    Column("archived_at", Text),
    CheckConstraint("length(base_currency) = 3", name="ck_portfolio_base_currency"),
)

portfolio_instrument = Table(
    "portfolio_instrument",
    metadata,
    Column("id", Text, primary_key=True),
    Column("workspace_id", Text, ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False),
    Column("display_name", Text, nullable=False),
    Column("symbol", Text, nullable=False),
    Column("exchange", Text),
    Column("asset_type", Text, nullable=False),
    Column("quote_currency", Text, nullable=False),
    Column("identifier_namespace", Text),
    Column("identifier_value", Text),
    Column("created_at", Text, nullable=False),
    CheckConstraint("length(quote_currency) = 3", name="ck_instrument_quote_currency"),
    UniqueConstraint(
        "workspace_id", "identifier_namespace", "identifier_value", name="uq_instrument_identifier"
    ),
)

portfolio_transaction = Table(
    "portfolio_transaction",
    metadata,
    Column("id", Text, primary_key=True),
    Column("portfolio_id", Text, ForeignKey("portfolio.id", ondelete="CASCADE"), nullable=False),
    Column("instrument_id", Text, ForeignKey("portfolio_instrument.id", ondelete="RESTRICT")),
    Column("source_file_id", Text, ForeignKey("source_file.id", ondelete="RESTRICT")),
    Column("source_record_id", Text, ForeignKey("dataset_record.id", ondelete="SET NULL")),
    Column("transaction_type", Text, nullable=False),
    Column("occurred_at", Text, nullable=False),
    Column("quantity", Text),
    Column("unit_price", Text),
    Column("cash_amount", Text),
    Column("fee_amount", Text, nullable=False, server_default="0"),
    Column("currency_code", Text, nullable=False),
    Column("external_reference", Text),
    Column("notes", Text),
    Column("created_at", Text, nullable=False),
    CheckConstraint(
        "transaction_type IN ('buy','sell','deposit','withdrawal','dividend','fee')",
        name="ck_portfolio_transaction_type",
    ),
    CheckConstraint("length(currency_code) = 3", name="ck_portfolio_transaction_currency"),
)

portfolio_price_observation = Table(
    "portfolio_price_observation",
    metadata,
    Column("id", Text, primary_key=True),
    Column("instrument_id", Text, ForeignKey("portfolio_instrument.id", ondelete="CASCADE"), nullable=False),
    Column("source_file_id", Text, ForeignKey("source_file.id", ondelete="RESTRICT")),
    Column("source_record_id", Text, ForeignKey("dataset_record.id", ondelete="SET NULL")),
    Column("observed_at", Text, nullable=False),
    Column("price", Text, nullable=False),
    Column("currency_code", Text, nullable=False),
    Column("price_type", Text, nullable=False, server_default="close"),
    Column("created_at", Text, nullable=False),
    CheckConstraint("length(currency_code) = 3", name="ck_price_obs_currency"),
    CheckConstraint("price_type IN ('close','manual','other')", name="ck_price_obs_type"),
)

portfolio_valuation_run = Table(
    "portfolio_valuation_run",
    metadata,
    Column("id", Text, primary_key=True),
    Column("portfolio_id", Text, ForeignKey("portfolio.id", ondelete="CASCADE"), nullable=False),
    Column("as_of", Text, nullable=False),
    Column("base_currency", Text, nullable=False),
    Column("fx_policy", Text, nullable=False, server_default="same_currency_only"),
    Column("calculation_version", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    CheckConstraint("length(base_currency) = 3", name="ck_valuation_run_currency"),
    CheckConstraint("fx_policy = 'same_currency_only'", name="ck_valuation_run_fx_policy"),
    CheckConstraint("status IN ('complete','partial')", name="ck_valuation_run_status"),
)

portfolio_valuation_item = Table(
    "portfolio_valuation_item",
    metadata,
    Column("id", Text, primary_key=True),
    Column(
        "valuation_run_id", Text, ForeignKey("portfolio_valuation_run.id", ondelete="CASCADE"), nullable=False
    ),
    Column(
        "instrument_id", Text, ForeignKey("portfolio_instrument.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("quantity", Text, nullable=False),
    Column("cost_basis", Text),
    Column("market_price", Text),
    Column("market_value", Text),
    Column("unrealized_pnl", Text),
    Column("currency_code", Text, nullable=False),
    Column(
        "price_observation_id", Text, ForeignKey("portfolio_price_observation.id", ondelete="SET NULL")
    ),
    Column("status", Text, nullable=False),
    CheckConstraint("length(currency_code) = 3", name="ck_valuation_item_currency"),
    CheckConstraint("status IN ('valued','missing_price','currency_mismatch')", name="ck_valuation_item_status"),
)

Index("ix_record_dataset_source_row", dataset_record.c.dataset_id, dataset_record.c.source_record_number)
Index("ix_raw_record_field", raw_value.c.record_id, raw_value.c.field_id)
Index("ix_normalized_field_status", normalized_value.c.field_id, normalized_value.c.status)
Index("ix_issue_dataset_code", validation_issue.c.dataset_id, validation_issue.c.code)
Index("ix_run_workspace_created", analysis_run.c.workspace_id, analysis_run.c.completed_at)
Index("ix_lineage_record", lineage_edge.c.record_id, lineage_edge.c.field_id)
Index("ix_ai_message_conversation", ai_message.c.conversation_id, ai_message.c.created_at)
Index(
    "ix_portfolio_txn_order",
    portfolio_transaction.c.portfolio_id,
    portfolio_transaction.c.occurred_at,
    portfolio_transaction.c.id,
)
Index(
    "ix_portfolio_price_asof",
    portfolio_price_observation.c.instrument_id,
    portfolio_price_observation.c.observed_at,
)
Index(
    "ix_portfolio_valuation_asof", portfolio_valuation_run.c.portfolio_id, portfolio_valuation_run.c.as_of
)
