from app.config import Settings
from app.models import ParsedIntent, QueryType
from app.services.embedding import EmbeddingService
from app.services.query_service import QueryService


class FakeGraphClient:
    def execute_cypher(self, cypher, parameters=None, read_only=True):
        if "CURRENT_VERSION" in cypher and "section_number" in (parameters or {}):
            return [
                {
                    "section_number": parameters["section_number"],
                    "section_title": "Transfer and Transmission of Securities",
                    "current_text": "Current version text",
                    "valid_from": "2026-01-01",
                    "valid_to": None,
                }
            ]

        if "db.index.vector.queryNodes" in cypher:
            return [
                {
                    "section_number": "58",
                    "section_title": "Transfer and Transmission of Securities",
                    "current_text": "Context text",
                    "similarity": 0.81,
                    "rules": [],
                    "amendments": [],
                }
            ]

        return []


class FakeLLMService:
    def __init__(self, intent):
        self._intent = intent
        self.mode = "heuristic"

    def classify_query(self, question):
        return self._intent

    def generate_grounded_answer(self, question, query_type, records):
        return "Grounded answer", ["Section 58"]


def test_section_versioning_query_success():
    settings = Settings()
    llm_service = FakeLLMService(
        ParsedIntent(
            query_type=QueryType.SECTION_VERSIONING,
            section_number="58",
            confidence=0.9,
            reasoning="test",
        )
    )

    service = QueryService(
        settings=settings,
        graph_client=FakeGraphClient(),
        llm_service=llm_service,
        embedding_service=EmbeddingService(),
    )

    response = service.handle_user_query("What is the current version of section 58?")
    assert response.query_type == QueryType.SECTION_VERSIONING
    assert response.answer == "Grounded answer"
    assert response.trace.parameters["section_number"] == "58"


def test_missing_section_for_rule_query():
    settings = Settings()
    llm_service = FakeLLMService(
        ParsedIntent(
            query_type=QueryType.RULE_APPLICABILITY,
            section_number=None,
            confidence=0.8,
            reasoning="test",
        )
    )

    service = QueryService(
        settings=settings,
        graph_client=FakeGraphClient(),
        llm_service=llm_service,
        embedding_service=EmbeddingService(),
    )

    response = service.handle_user_query("Which rules apply?")
    assert "Please include a section number" in response.answer


def test_context_query_without_section_uses_vector_search():
    settings = Settings()
    llm_service = FakeLLMService(
        ParsedIntent(
            query_type=QueryType.CONTEXT_EXPLANATION,
            section_number=None,
            confidence=0.8,
            reasoning="test",
        )
    )

    service = QueryService(
        settings=settings,
        graph_client=FakeGraphClient(),
        llm_service=llm_service,
        embedding_service=EmbeddingService(),
    )

    response = service.handle_user_query("Explain transfer of securities")
    assert response.query_type == QueryType.CONTEXT_EXPLANATION
    assert "db.index.vector.queryNodes" in response.trace.cypher
