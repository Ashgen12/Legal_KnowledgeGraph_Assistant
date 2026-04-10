from __future__ import annotations

from typing import Any, Dict, List, Protocol

from app.config import Settings
from app.models import ParsedIntent, QueryTrace, QueryType, UserQueryResponse
from app.services.embedding import EmbeddingService
from app.services.llm_service import LLMService
from app.services.query_templates import CONTEXT_VECTOR_TEMPLATE, CYPHER_TEMPLATES


class SupportsCypherExecution(Protocol):
    def execute_cypher(
        self,
        cypher: str,
        parameters: Dict[str, Any] | None = None,
        read_only: bool = True,
    ) -> List[Dict[str, Any]]:
        ...


class QueryService:
    def __init__(
        self,
        settings: Settings,
        graph_client: SupportsCypherExecution,
        llm_service: LLMService,
        embedding_service: EmbeddingService,
    ) -> None:
        self._settings = settings
        self._graph_client = graph_client
        self._llm_service = llm_service
        self._embedding_service = embedding_service

    def handle_user_query(self, question: str) -> UserQueryResponse:
        intent: ParsedIntent = self._llm_service.classify_query(question)

        if intent.query_type != QueryType.CONTEXT_EXPLANATION and not intent.section_number:
            return self._missing_section_response(intent.query_type)

        try:
            cypher, parameters = self._build_query_payload(intent, question)
            records = self._graph_client.execute_cypher(cypher, parameters=parameters, read_only=True)
            answer, citations = self._llm_service.generate_grounded_answer(
                question=question,
                query_type=intent.query_type,
                records=records,
            )

            return UserQueryResponse(
                answer=answer,
                query_type=intent.query_type,
                citations=citations,
                trace=QueryTrace(
                    query_type=intent.query_type,
                    cypher=cypher.strip(),
                    parameters=parameters,
                    records=records,
                ),
            )
        except Exception as exc:
            return UserQueryResponse(
                answer=(
                    "The query pipeline encountered an execution error. "
                    "Please verify Neo4j connection and ingestion state. "
                    f"Error: {exc}"
                ),
                query_type=intent.query_type,
                citations=[],
                trace=QueryTrace(
                    query_type=intent.query_type,
                    cypher="",
                    parameters={},
                    records=[],
                ),
            )

    def _build_query_payload(self, intent: ParsedIntent, question: str) -> tuple[str, Dict[str, Any]]:
        if intent.query_type == QueryType.CONTEXT_EXPLANATION and not intent.section_number:
            embedding = self._embedding_service.embed(question)
            return (
                CONTEXT_VECTOR_TEMPLATE,
                {
                    "index_name": self._settings.provision_vector_index_name,
                    "top_k": 5,
                    "embedding": embedding,
                },
            )

        cypher = CYPHER_TEMPLATES[intent.query_type]
        parameters = {
            "section_number": intent.section_number,
        }
        return cypher, parameters

    def _missing_section_response(self, query_type: QueryType) -> UserQueryResponse:
        return UserQueryResponse(
            answer=(
                "Please include a section number in your question, for example 'Section 58'. "
                "This query type needs a specific legal provision anchor."
            ),
            query_type=query_type,
            citations=[],
            trace=QueryTrace(
                query_type=query_type,
                cypher="",
                parameters={},
                records=[],
            ),
        )
