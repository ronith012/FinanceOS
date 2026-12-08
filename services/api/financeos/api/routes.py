"""API routes (04-api-contracts.md #3). Loopback-only; every route except
/health requires the bearer session token."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, UploadFile
from pydantic import BaseModel

from .. import __version__
from ..config import Settings
from .deps import get_settings, verify_token

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok", "api_version": "v1"}


@router.get("/api/v1/capabilities")
def capabilities(request: Request, settings: Settings = Depends(get_settings), _: None = Depends(verify_token)):
    return {
        "app_version": __version__,
        "formats": ["csv", "json", "jsonl"],
        "limits": {
            "max_file_bytes": settings.max_file_bytes,
            "max_import_rows": settings.max_import_rows,
            "max_import_columns": settings.max_import_columns,
            "preview_sample_rows": settings.preview_sample_rows,
            "record_page_max": settings.record_page_max,
        },
        "metrics": [m["metric_id"] for m in request.app.state.analysis_service.list_metrics()],
    }


class CreateWorkspaceBody(BaseModel):
    name: str
    synthetic: bool = False


@router.post("/api/v1/workspaces", status_code=201)
def create_workspace(body: CreateWorkspaceBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.workspace_service.create(body.name, body.synthetic)


@router.get("/api/v1/workspaces")
def list_workspaces(request: Request, _: None = Depends(verify_token)):
    items = request.app.state.workspace_service.list()
    return {"items": items, "next_cursor": None}


@router.get("/api/v1/workspaces/{wid}")
def get_workspace(wid: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.workspace_service.get(wid)


class PreviewOptions(BaseModel):
    delimiter: str = ","
    encoding: str = "utf-8-sig"
    header_row: int = 1
    json_record_path: str | None = None


@router.post("/api/v1/workspaces/{wid}/imports/preview")
async def preview_import(
    wid: str,
    request: Request,
    file: UploadFile,
    file_format: str = "csv",
    delimiter: str = ",",
    encoding: str = "utf-8-sig",
    header_row: int = 1,
    json_record_path: str | None = None,
    _: None = Depends(verify_token),
):
    raw_bytes = await file.read()
    options = {"delimiter": delimiter, "encoding": encoding, "header_row": header_row, "json_record_path": json_record_path}
    return request.app.state.import_service.preview(wid, raw_bytes, file.filename or "upload", file_format, options)


class FieldMappingBody(BaseModel):
    source_name: str
    display_name: str | None = None
    semantic_type: str
    unit_code: str | None = None
    currency_code: str | None = None
    scale_power10: int = 0
    nullable: bool = True
    required: bool = False
    date_format: str | None = None


class ValidateImportBody(BaseModel):
    dataset_name: str
    fields: list[FieldMappingBody]


@router.post("/api/v1/workspaces/{wid}/imports/{iid}/validate")
def validate_import(wid: str, iid: str, body: ValidateImportBody, request: Request, _: None = Depends(verify_token)):
    mappings = [m.model_dump() for m in body.fields]
    for m in mappings:
        if not m.get("display_name"):
            m["display_name"] = m["source_name"]
    return request.app.state.import_service.validate(iid, body.dataset_name, mappings)


class CommitImportBody(BaseModel):
    accept_mode: str = "all_valid"
    acknowledged_warning_codes: list[str] = []


@router.post("/api/v1/workspaces/{wid}/imports/{iid}/commit", status_code=201)
def commit_import(wid: str, iid: str, body: CommitImportBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.import_service.commit(iid, body.accept_mode, body.acknowledged_warning_codes)


@router.delete("/api/v1/workspaces/{wid}/imports/{iid}", status_code=204)
def discard_import(wid: str, iid: str, request: Request, _: None = Depends(verify_token)):
    request.app.state.import_service.discard(iid)
    return None


@router.get("/api/v1/workspaces/{wid}/datasets")
def list_datasets(wid: str, request: Request, _: None = Depends(verify_token)):
    items = request.app.state.dataset_service.list_for_workspace(wid)
    return {"items": items, "next_cursor": None}


@router.get("/api/v1/datasets/{did}")
def get_dataset(did: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.dataset_service.get(did)


@router.get("/api/v1/datasets/{did}/records")
def get_records(did: str, request: Request, limit: int = 100, offset: int = 0, accepted_only: bool = True, _: None = Depends(verify_token)):
    return request.app.state.dataset_service.records(did, limit=limit, offset=offset, accepted_only=accepted_only)


@router.get("/api/v1/records/{rid}/provenance")
def get_provenance(rid: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.dataset_service.record_provenance(rid)


@router.get("/api/v1/metrics")
def list_metrics(request: Request, _: None = Depends(verify_token)):
    return {"items": request.app.state.analysis_service.list_metrics()}


class AnalysisRunBody(BaseModel):
    metric_id: str
    metric_version: int = 1
    value_field_id: str | None = None
    group_by_field_ids: list[str] = []
    period_field_id: str | None = None
    numerator_field_id: str | None = None
    denominator_field_id: str | None = None


@router.post("/api/v1/workspaces/{wid}/analysis-runs", status_code=201)
def create_analysis_run(wid: str, body: AnalysisRunBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.analysis_service.run(
        wid,
        body.metric_id,
        body.value_field_id,
        body.group_by_field_ids,
        body.metric_version,
        period_field_id=body.period_field_id,
        numerator_field_id=body.numerator_field_id,
        denominator_field_id=body.denominator_field_id,
    )


@router.get("/api/v1/analysis-runs/{rid}")
def get_analysis_run(rid: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.analysis_service.get(rid)


class CreatePortfolioBody(BaseModel):
    name: str
    base_currency: str


@router.post("/api/v1/workspaces/{wid}/portfolios", status_code=201)
def create_portfolio(wid: str, body: CreatePortfolioBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.create_portfolio(wid, body.name, body.base_currency)


@router.get("/api/v1/workspaces/{wid}/portfolios")
def list_portfolios(wid: str, request: Request, _: None = Depends(verify_token)):
    items = request.app.state.portfolio_service.list_portfolios(wid)
    return {"items": items, "next_cursor": None}


@router.get("/api/v1/portfolios/{pid}")
def get_portfolio(pid: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.get_portfolio(pid)


class InstrumentBody(BaseModel):
    display_name: str
    symbol: str
    exchange: str | None = None
    asset_type: str
    quote_currency: str
    identifier_namespace: str | None = None
    identifier_value: str | None = None


class TransactionBody(BaseModel):
    transaction_type: str
    occurred_at: str
    currency_code: str
    instrument: InstrumentBody | None = None
    quantity: str | None = None
    unit_price: str | None = None
    cash_amount: str | None = None
    fee_amount: str = "0"
    external_reference: str | None = None
    notes: str | None = None
    source_record_id: str | None = None


@router.post("/api/v1/portfolios/{pid}/transactions", status_code=201)
def add_transaction(pid: str, body: TransactionBody, request: Request, _: None = Depends(verify_token)):
    payload = body.model_dump()
    if payload.get("instrument"):
        payload["instrument"] = body.instrument.model_dump()
    return request.app.state.portfolio_service.add_transaction(pid, payload)


@router.get("/api/v1/portfolios/{pid}/transactions")
def list_transactions(pid: str, request: Request, _: None = Depends(verify_token)):
    items = request.app.state.portfolio_service.list_transactions(pid)
    return {"items": items, "next_cursor": None}


class TransactionsImportBody(BaseModel):
    dataset_id: str
    field_mapping: dict[str, str | None]
    accept_mode: str = "all_valid"


@router.post("/api/v1/portfolios/{pid}/transactions/import", status_code=201)
def import_transactions(pid: str, body: TransactionsImportBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.import_transactions(
        pid, body.dataset_id, body.field_mapping, body.accept_mode
    )


@router.get("/api/v1/portfolios/{pid}/positions")
def get_positions(pid: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.positions(pid)


class PriceObservationBody(BaseModel):
    observed_at: str
    price: str
    currency_code: str
    price_type: str = "manual"
    source_record_id: str | None = None


@router.post("/api/v1/portfolio-instruments/{instrument_id}/prices", status_code=201)
def add_price(instrument_id: str, body: PriceObservationBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.add_price(instrument_id, body.model_dump())


class PricesImportBody(BaseModel):
    dataset_id: str
    field_mapping: dict[str, str | None]
    accept_mode: str = "all_valid"


@router.post("/api/v1/portfolios/{pid}/prices/import", status_code=201)
def import_prices(pid: str, body: PricesImportBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.import_prices(
        pid, body.dataset_id, body.field_mapping, body.accept_mode
    )


class ValuationBody(BaseModel):
    as_of: str


@router.post("/api/v1/portfolios/{pid}/valuations", status_code=201)
def create_valuation(pid: str, body: ValuationBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.create_valuation(pid, body.as_of)


@router.get("/api/v1/portfolio-valuations/{vid}")
def get_valuation(vid: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.get_valuation(vid)


@router.get("/api/v1/portfolios/{pid}/valuations")
def list_valuations(pid: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.portfolio_service.list_valuations(pid)


@router.get("/api/v1/ai/providers")
def list_ai_providers(request: Request, _: None = Depends(verify_token)):
    return {"items": request.app.state.ai_service.list_providers()}


class ContextPreviewBody(BaseModel):
    workspace_id: str
    question: str
    dataset_ids: list[str]
    provider_id: str
    model_id: str | None = None


@router.post("/api/v1/ai/context-preview")
def ai_context_preview(body: ContextPreviewBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.ai_service.build_context_preview(
        body.workspace_id, body.question, body.dataset_ids, body.provider_id, body.model_id
    )


class AIConsentBody(BaseModel):
    workspace_id: str
    provider_id: str
    context_hash: str
    data_scope: dict


@router.post("/api/v1/ai/consents", status_code=201)
def create_ai_consent(body: AIConsentBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.ai_service.record_consent(
        body.workspace_id, body.provider_id, body.context_hash, body.data_scope
    )


class AIAnswerBody(BaseModel):
    consent_id: str
    question: str
    dataset_ids: list[str]
    provider_id: str
    model_id: str | None = None
    save_enabled: bool = False
    conversation_id: str | None = None


@router.post("/api/v1/workspaces/{wid}/ai/answers")
def ai_ask(wid: str, body: AIAnswerBody, request: Request, _: None = Depends(verify_token)):
    return request.app.state.ai_service.ask(
        wid,
        body.consent_id,
        body.question,
        body.dataset_ids,
        body.provider_id,
        body.model_id,
        body.save_enabled,
        body.conversation_id,
    )


@router.get("/api/v1/workspaces/{wid}/ai/conversations")
def list_ai_conversations(wid: str, request: Request, _: None = Depends(verify_token)):
    items = request.app.state.ai_service.list_conversations(wid)
    return {"items": items, "next_cursor": None}


@router.get("/api/v1/ai/conversations/{cid}")
def get_ai_conversation(cid: str, request: Request, _: None = Depends(verify_token)):
    return request.app.state.ai_service.get_conversation(cid)


@router.delete("/api/v1/ai/conversations/{cid}", status_code=204)
def delete_ai_conversation(cid: str, request: Request, _: None = Depends(verify_token)):
    request.app.state.ai_service.clear_conversation(cid)
    return None
