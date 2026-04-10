from fastapi.testclient import TestClient

from app.main import create_app
from app.models import QueryTrace, QueryType, UserQueryResponse


class FakeQueryService:
    def handle_user_query(self, question):
        return UserQueryResponse(
            answer="Mock answer",
            query_type=QueryType.SECTION_VERSIONING,
            citations=["Section 58"],
            trace=QueryTrace(
                query_type=QueryType.SECTION_VERSIONING,
                cypher="MATCH (s:Section)",
                parameters={"section_number": "58"},
                records=[{"section_number": "58"}],
            ),
        )


class FakeGraphClient:
    def health_check(self):
        return True


class FakeLLMService:
    mode = "heuristic"


def test_query_endpoint_works():
    app = create_app()
    with TestClient(app) as client:
        app.state.query_service = FakeQueryService()
        app.state.graph_client = FakeGraphClient()
        app.state.llm_service = FakeLLMService()
        response = client.post("/query", json={"question": "current version of section 58"})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Mock answer"
    assert body["query_type"] == "section_versioning"


def test_health_endpoint_returns_status():
    app = create_app()
    with TestClient(app) as client:
        app.state.graph_client = FakeGraphClient()
        app.state.llm_service = FakeLLMService()
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert "status" in body
    assert "neo4j_connected" in body
