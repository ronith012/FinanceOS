"""Import preview -> validate -> commit pipeline (FOS-013..019, 04-api-contracts.md #4).

Staged imports live in process memory until committed: no normalized data
exists until an explicit commit, and nothing here mutates the database
before that point (02-architecture.md #4 step 2-4).
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..config import Settings
from ..domain.csv_parser import DEFAULT_PREVIEW_ROWS, ParsedRecord, parse_csv
from ..domain.json_parser import parse_json, parse_jsonl
from ..domain.schema import FieldMapping
from ..domain.validator import ValidationReport, validate_records
from ..errors import ConflictError, NotFoundError, ValidationErrorApp
from ..ids import new_id, utc_now_iso
from ..persistence.archive import SourceArchive
from ..persistence.schema import (
    dataset,
    dataset_field,
    dataset_record,
    normalized_value,
    raw_value,
    source_file,
    validation_issue,
    workspace,
)

NORMALIZATION_VERSION = "norm-v1"
PARSER_VERSION = "parser-v1"


@dataclass
class StagedImport:
    import_id: str
    workspace_id: str
    file_format: str
    raw_bytes: bytes
    original_name: str
    headers: list[str]
    records: list[ParsedRecord]
    total_record_count: int
    options: dict = field(default_factory=dict)
    dataset_name: str | None = None
    mappings: list[FieldMapping] | None = None
    report: ValidationReport | None = None


class ImportService:
    def __init__(self, engine: Engine, archive: SourceArchive, settings: Settings):
        self.engine = engine
        self.archive = archive
        self.settings = settings
        self._staged: dict[str, StagedImport] = {}
        # Guards the whole commit() critical section below -- two concurrent
        # commit calls on the same import_id must not both see it as "still
        # staged" and both create a dataset from the same staged bytes.
        self._commit_lock = threading.Lock()

    def _require_workspace(self, workspace_id: str) -> None:
        with self.engine.connect() as conn:
            exists = conn.execute(select(workspace.c.id).where(workspace.c.id == workspace_id)).first()
        if exists is None:
            raise NotFoundError(f"workspace '{workspace_id}' not found")

    def preview(
        self,
        workspace_id: str,
        raw_bytes: bytes,
        original_name: str,
        file_format: str,
        options: dict,
    ) -> dict:
        self._require_workspace(workspace_id)
        if len(raw_bytes) > self.settings.max_file_bytes:
            from ..errors import FileTooLargeError

            raise FileTooLargeError(
                "file exceeds size limit", {"bytes": len(raw_bytes), "limit": self.settings.max_file_bytes}
            )

        if file_format == "csv":
            result = parse_csv(
                raw_bytes,
                delimiter=options.get("delimiter", ","),
                encoding=options.get("encoding", "utf-8-sig"),
                header_row=options.get("header_row", 1),
                max_rows=self.settings.max_import_rows,
                max_columns=self.settings.max_import_columns,
            )
            headers = result.display_headers
            records = result.records
            total = result.total_record_count
        elif file_format == "json":
            headers, records, total = parse_json(raw_bytes, record_path=options.get("json_record_path"))
        elif file_format == "jsonl":
            headers, records, total = parse_jsonl(raw_bytes)
        else:
            from ..errors import UnsupportedFormatError

            raise UnsupportedFormatError(f"unsupported format '{file_format}'")

        import_id = new_id()
        staged = StagedImport(
            import_id=import_id,
            workspace_id=workspace_id,
            file_format=file_format,
            raw_bytes=raw_bytes,
            original_name=original_name,
            headers=headers,
            records=records,
            total_record_count=total,
            options=options,
        )
        self._staged[import_id] = staged

        sample = records[: self.settings.preview_sample_rows]
        return {
            "import_id": import_id,
            "source_file": {
                "original_name": original_name,
                "byte_size": len(raw_bytes),
                "sha256": SourceArchive.sha256_of(raw_bytes),
            },
            "columns": headers,
            "sample_rows": [r.raw_values for r in sample],
            "estimated_record_count": total,
            "limits": {
                "max_file_bytes": self.settings.max_file_bytes,
                "max_import_rows": self.settings.max_import_rows,
                "preview_sample_rows": self.settings.preview_sample_rows,
            },
        }

    def _get_staged(self, import_id: str) -> StagedImport:
        staged = self._staged.get(import_id)
        if staged is None:
            raise NotFoundError(f"import '{import_id}' not found or already committed/discarded")
        return staged

    def validate(
        self, import_id: str, dataset_name: str, field_mappings: list[dict], date_policy: dict | None = None
    ) -> dict:
        staged = self._get_staged(import_id)
        mappings = [
            FieldMapping(
                source_name=m["source_name"],
                display_name=m.get("display_name", m["source_name"]),
                semantic_type=m["semantic_type"],
                unit_code=m.get("unit_code"),
                currency_code=m.get("currency_code"),
                scale_power10=m.get("scale_power10", 0),
                nullable=m.get("nullable", True),
                required=m.get("required", False),
                date_format=m.get("date_format"),
            )
            for m in field_mappings
        ]
        report = validate_records(staged.records, mappings)
        staged.dataset_name = dataset_name
        staged.mappings = mappings
        staged.report = report

        return {
            "import_id": import_id,
            "total": report.total,
            "valid": report.valid_count,
            "invalid": report.invalid_count,
            "warnings": report.warning_count,
            "issues": [
                {
                    "code": issue.code,
                    "severity": issue.severity,
                    "message": issue.message,
                    "source_record_number": issue.record_number,
                    "field_name": issue.field_name,
                    "raw_value": issue.raw_value,
                }
                for issue in report.issues
            ],
        }

    def commit(self, import_id: str, accept_mode: str, acknowledged_warning_codes: list[str] | None = None) -> dict:
        staged = self._get_staged(import_id)
        if staged.report is None or staged.mappings is None:
            raise ValidationErrorApp("import must be validated before commit")
        if accept_mode not in ("all_or_nothing", "all_valid"):
            raise ValidationErrorApp("accept_mode must be 'all_or_nothing' or 'all_valid'")
        if accept_mode == "all_or_nothing" and staged.report.invalid_count > 0:
            raise ConflictError(
                "import has invalid rows; choose accept_mode='all_valid' or fix mappings",
                {"invalid": staged.report.invalid_count},
            )
        # Serializes the whole commit (archive write + DB transaction) so two
        # concurrent attempts on the same import_id can't both pass the
        # "still staged" check and both create a dataset. staged.import_id is
        # only removed from self._staged once the write below has actually
        # succeeded, so a commit that crashes mid-transaction (e.g. a dropped
        # connection) leaves the staged import exactly as it was -- a retry
        # is still possible, rather than the import being wedged in a
        # "permanently committed, nothing persisted" state.
        with self._commit_lock:
            if import_id not in self._staged:
                raise ConflictError("import has already been committed", {"import_id": import_id})

            now = utc_now_iso()
            sha256, archive_key = self.archive.write(staged.raw_bytes)

            with self.engine.begin() as conn:
                source_file_id = new_id()
                conn.execute(
                    source_file.insert().values(
                        id=source_file_id,
                        workspace_id=staged.workspace_id,
                        original_name=staged.original_name,
                        media_type=f"text/{staged.file_format}",
                        format=staged.file_format,
                        byte_size=len(staged.raw_bytes),
                        sha256=sha256,
                        archive_key=archive_key,
                        imported_at=now,
                    )
                )

                accepted_total = sum(1 for v in staged.report.record_valid.values() if v)
                status = "ready" if staged.report.invalid_count == 0 else "partial"
                dataset_id = new_id()
                conn.execute(
                    dataset.insert().values(
                        id=dataset_id,
                        workspace_id=staged.workspace_id,
                        source_file_id=source_file_id,
                        name=staged.dataset_name,
                        status=status,
                        row_count=accepted_total,
                        created_at=now,
                        parser_version=PARSER_VERSION,
                        import_options_json=json.dumps(staged.options),
                    )
                )

                field_id_by_display: dict[str, str] = {}
                for ordinal, mapping in enumerate(staged.mappings, start=1):
                    field_id = new_id()
                    field_id_by_display[mapping.display_name] = field_id
                    conn.execute(
                        dataset_field.insert().values(
                            id=field_id,
                            dataset_id=dataset_id,
                            ordinal=ordinal,
                            source_name=mapping.source_name,
                            display_name=mapping.display_name,
                            semantic_type=mapping.semantic_type,
                            unit_code=mapping.unit_code,
                            currency_code=mapping.currency_code,
                            scale_power10=mapping.scale_power10,
                            required=1 if mapping.required else 0,
                            nullable=1 if mapping.nullable else 0,
                            date_format=mapping.date_format,
                            normalization_version=NORMALIZATION_VERSION,
                        )
                    )

                for record in staged.records:
                    is_valid = staged.report.record_valid.get(record.source_record_number, False)
                    if accept_mode == "all_valid" and not is_valid:
                        continue
                    record_id = new_id()
                    conn.execute(
                        dataset_record.insert().values(
                            id=record_id,
                            dataset_id=dataset_id,
                            source_file_id=source_file_id,
                            source_record_locator=record.source_record_locator,
                            source_record_number=record.source_record_number,
                            raw_record_json=json.dumps(record.raw_values),
                            accepted=1 if is_valid else 0,
                        )
                    )
                    normalized_fields = staged.report.normalized_by_record.get(record.source_record_number, {})
                    for mapping in staged.mappings:
                        field_id = field_id_by_display[mapping.display_name]
                        raw_text = record.raw_values.get(mapping.source_name, "")
                        conn.execute(
                            raw_value.insert().values(
                                id=new_id(),
                                record_id=record_id,
                                field_id=field_id,
                                value_kind="string",
                                raw_text=raw_text,
                            )
                        )
                        nf = normalized_fields.get(mapping.display_name)
                        if nf is not None:
                            conn.execute(
                                normalized_value.insert().values(
                                    id=new_id(),
                                    record_id=record_id,
                                    field_id=field_id,
                                    value_kind=nf.value_kind,
                                    value_text=nf.value_text,
                                    unit_code=nf.unit_code,
                                    currency_code=nf.currency_code,
                                    scale_power10=nf.scale_power10,
                                    normalization_version=NORMALIZATION_VERSION,
                                    status=nf.status,
                                )
                            )

                for issue in staged.report.issues:
                    conn.execute(
                        validation_issue.insert().values(
                            id=new_id(),
                            dataset_id=dataset_id,
                            record_id=None,
                            field_id=None,
                            code=issue.code,
                            severity=issue.severity,
                            message=issue.message,
                            details_json=json.dumps(
                                {
                                    "source_record_number": issue.record_number,
                                    "field_name": issue.field_name,
                                    "raw_value": issue.raw_value,
                                }
                            ),
                        )
                    )

            del self._staged[import_id]
            return {
                "dataset_id": dataset_id,
                "name": staged.dataset_name,
                "status": status,
                "row_count": accepted_total,
                "source_file_id": source_file_id,
            }

    def discard(self, import_id: str) -> None:
        self._staged.pop(import_id, None)
