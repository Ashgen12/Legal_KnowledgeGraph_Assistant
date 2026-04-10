from fastapi import APIRouter, HTTPException, Request

from app.models import HealthResponse, IngestRequest, UserQueryRequest, UserQueryResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    graph_client = getattr(request.app.state, "graph_client", None)
    llm_service = getattr(request.app.state, "llm_service", None)

    neo4j_connected = bool(graph_client and graph_client.health_check())
    llm_mode = llm_service.mode if llm_service else "unknown"

    return HealthResponse(
        status="ok" if neo4j_connected else "degraded",
        neo4j_connected=neo4j_connected,
        llm_mode=llm_mode,
    )


@router.post("/query", response_model=UserQueryResponse)
def query(payload: UserQueryRequest, request: Request) -> UserQueryResponse:
    query_service = getattr(request.app.state, "query_service", None)
    if query_service is None:
        raise HTTPException(status_code=503, detail="Query service is unavailable")

    return query_service.handle_user_query(payload.question)


@router.post("/ingest")
def ingest(payload: IngestRequest, request: Request):
    ingestion_service = getattr(request.app.state, "ingestion_service", None)
    if ingestion_service is None:
        raise HTTPException(status_code=503, detail="Ingestion service is unavailable")

    try:
        from ingest.parser import build_corpus

        corpus = build_corpus(
            act_pdf_path=payload.act_pdf_path,
            rules_pdf_path=payload.rules_pdf_path,
            amendment_pdf_path=payload.amendment_pdf_path,
        )
        return ingestion_service.ingest_corpus(corpus, dry_run=payload.dry_run)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {exc}") from exc
