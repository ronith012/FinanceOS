"""AI adapter/consent/answer orchestration (FOS-030..034).

AI is optional and outside the local data-processing boundary only with
explicit per-request consent tied to an exact provider/scope/context hash
(06-security-testing.md). `ask()` never trusts a caller-supplied hash: it
recomputes the context from the current question/dataset scope/provider and
compares that against the stored consent, so any change invalidates consent
automatically. AI responses are never persisted as normalized/derived
financial data - only as `ai_message`/`ai_citation` history rows, and only
when the caller opts in with `save_enabled`.
"""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..domain.ai_citation_validator import validate_claims
from ..domain.ai_context import ContextBuilder
from ..domain.ai_provider import AIProvider, AIRequest, FakeProvider, ProviderError
from ..errors import ConsentRequiredError, NotFoundError, ProviderUnavailableError
from ..ids import new_id, utc_now_iso
from ..persistence.schema import ai_citation, ai_consent, ai_conversation, ai_message


class AIService:
    def __init__(self, engine: Engine, providers: dict[str, AIProvider] | None = None):
        self.engine = engine
        self.context_builder = ContextBuilder(engine)
        if providers is None:
            fake = FakeProvider()
            providers = {fake.provider_id: fake}
        self.providers = providers

    def list_providers(self) -> list[dict]:
        return [
            {"provider_id": p.provider_id, "model_id": p.model_id, "status": "available"}
            for p in self.providers.values()
        ]

    def _get_provider(self, provider_id: str) -> AIProvider:
        provider = self.providers.get(provider_id)
        if provider is None:
            raise ProviderUnavailableError(f"provider '{provider_id}' is not configured")
        return provider

    def build_context_preview(
        self, workspace_id: str, question: str, dataset_ids: list[str], provider_id: str, model_id: str | None = None
    ) -> dict:
        provider = self._get_provider(provider_id)
        model_id = model_id or provider.model_id
        ctx = self.context_builder.build(workspace_id, question, dataset_ids, provider_id, model_id)
        return {
            "provider_id": provider_id,
            "model_id": model_id,
            "context_hash": ctx["context_hash"],
            "data_scope": ctx["data_scope"],
            "estimated_tokens": ctx["estimated_tokens"],
            "redacted_preview": ctx["redacted_preview"],
            "requires_consent": True,
        }

    def record_consent(self, workspace_id: str, provider_id: str, context_hash: str, data_scope: dict) -> dict:
        consent_id = new_id()
        consented_at = utc_now_iso()
        with self.engine.begin() as conn:
            conn.execute(
                ai_consent.insert().values(
                    id=consent_id,
                    workspace_id=workspace_id,
                    provider_id=provider_id,
                    context_hash=context_hash,
                    scope_json=json.dumps(data_scope, sort_keys=True),
                    consented_at=consented_at,
                    revoked_at=None,
                )
            )
        return {
            "consent_id": consent_id,
            "workspace_id": workspace_id,
            "provider_id": provider_id,
            "context_hash": context_hash,
            "data_scope": data_scope,
            "consented_at": consented_at,
        }

    def ask(
        self,
        workspace_id: str,
        consent_id: str,
        question: str,
        dataset_ids: list[str],
        provider_id: str,
        model_id: str | None = None,
        save_enabled: bool = False,
        conversation_id: str | None = None,
    ) -> dict:
        provider = self._get_provider(provider_id)
        model_id = model_id or provider.model_id

        with self.engine.connect() as conn:
            consent = conn.execute(select(ai_consent).where(ai_consent.c.id == consent_id)).mappings().first()
        if consent is None or consent["workspace_id"] != workspace_id:
            raise ConsentRequiredError("no consent found for this workspace")
        if consent["revoked_at"] is not None:
            raise ConsentRequiredError("consent has been revoked")
        if consent["provider_id"] != provider_id:
            raise ConsentRequiredError("consent does not match the requested provider")

        ctx = self.context_builder.build(workspace_id, question, dataset_ids, provider_id, model_id)
        if ctx["context_hash"] != consent["context_hash"]:
            raise ConsentRequiredError(
                "question, dataset scope, or provider changed since consent was granted; re-consent required"
            )

        allowed_citation_ids = {c.citation_id for c in ctx["citations"]}
        answer_id = new_id()

        request = AIRequest(
            provider_id=provider_id,
            model_id=model_id,
            question=question,
            context_text=ctx["context_text"],
            context_hash=ctx["context_hash"],
        )
        try:
            response = provider.complete(request)
        except ProviderError as exc:
            return {
                "answer_id": answer_id,
                "status": "provider_error",
                "answer": "",
                "claims": [],
                "citations": [],
                "limitations": [f"provider error ({exc.code}): {exc.message}"],
                "provider": {"provider_id": provider_id, "model_id": model_id},
                "context_hash": ctx["context_hash"],
                "conversation_id": conversation_id,
            }

        validated_claims, unsupported_count = validate_claims(response.claims, allowed_citation_ids)
        used_citation_ids = {cid for claim in validated_claims for cid in claim.citation_ids}
        used_citations = [c for c in ctx["citations"] if c.citation_id in used_citation_ids]

        limitations = []
        if unsupported_count:
            limitations.append(f"{unsupported_count} claim(s) had no valid citation and were marked unsupported.")
        status = "answered" if used_citation_ids else "insufficient_evidence"

        if save_enabled:
            conversation_id = self._persist(
                workspace_id,
                conversation_id,
                question,
                response.answer,
                provider_id,
                model_id,
                ctx["context_hash"],
                consent_id,
                status,
                used_citations,
            )

        return {
            "answer_id": answer_id,
            "status": status,
            "answer": response.answer,
            "claims": [c.to_dict() for c in validated_claims],
            "citations": [c.to_dict() for c in used_citations],
            "limitations": limitations,
            "provider": {"provider_id": provider_id, "model_id": model_id},
            "context_hash": ctx["context_hash"],
            "conversation_id": conversation_id,
        }

    def _persist(
        self,
        workspace_id: str,
        conversation_id: str | None,
        question: str,
        answer_text: str,
        provider_id: str,
        model_id: str,
        context_hash: str,
        consent_id: str,
        status: str,
        citations: list,
    ) -> str:
        now = utc_now_iso()
        with self.engine.begin() as conn:
            if conversation_id is None:
                conversation_id = new_id()
                conn.execute(
                    ai_conversation.insert().values(
                        id=conversation_id,
                        workspace_id=workspace_id,
                        title=question[:80],
                        created_at=now,
                        updated_at=now,
                        save_enabled=1,
                    )
                )
            else:
                conn.execute(
                    ai_conversation.update().where(ai_conversation.c.id == conversation_id).values(updated_at=now)
                )
            conn.execute(
                ai_message.insert().values(
                    id=new_id(),
                    conversation_id=conversation_id,
                    role="user",
                    content=question,
                    provider_id=None,
                    model_id=None,
                    created_at=now,
                    context_hash=None,
                    consent_id=None,
                    status="received",
                )
            )
            assistant_message_id = new_id()
            conn.execute(
                ai_message.insert().values(
                    id=assistant_message_id,
                    conversation_id=conversation_id,
                    role="assistant",
                    content=answer_text,
                    provider_id=provider_id,
                    model_id=model_id,
                    created_at=now,
                    context_hash=context_hash,
                    consent_id=consent_id,
                    status=status,
                )
            )
            for c in citations:
                conn.execute(
                    ai_citation.insert().values(
                        id=new_id(),
                        message_id=assistant_message_id,
                        dataset_id=c.dataset_id,
                        record_id=c.record_id,
                        derived_value_id=c.derived_value_id,
                        field_id=None,
                        locator_json=json.dumps({"source_record_locator": c.source_record_locator}),
                        excerpt=c.excerpt,
                    )
                )
        return conversation_id

    def list_conversations(self, workspace_id: str) -> list[dict]:
        with self.engine.connect() as conn:
            rows = (
                conn.execute(
                    select(ai_conversation)
                    .where(ai_conversation.c.workspace_id == workspace_id)
                    .order_by(ai_conversation.c.updated_at.desc())
                )
                .mappings()
                .all()
            )
        return [dict(r) for r in rows]

    def get_conversation(self, conversation_id: str) -> dict:
        with self.engine.connect() as conn:
            convo = (
                conn.execute(select(ai_conversation).where(ai_conversation.c.id == conversation_id)).mappings().first()
            )
            if convo is None:
                raise NotFoundError(f"conversation '{conversation_id}' not found")
            messages = (
                conn.execute(
                    select(ai_message)
                    .where(ai_message.c.conversation_id == conversation_id)
                    .order_by(ai_message.c.created_at)
                )
                .mappings()
                .all()
            )
        return {"conversation": dict(convo), "messages": [dict(m) for m in messages]}

    def clear_conversation(self, conversation_id: str) -> None:
        with self.engine.begin() as conn:
            result = conn.execute(ai_conversation.delete().where(ai_conversation.c.id == conversation_id))
            if result.rowcount == 0:
                raise NotFoundError(f"conversation '{conversation_id}' not found")
