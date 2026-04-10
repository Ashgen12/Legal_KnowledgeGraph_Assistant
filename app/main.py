from fastapi import FastAPI

from app.api.routes import router
from app.config import get_settings
from app.database.neo4j_client import Neo4jClient
from app.database.schema import ensure_schema
from app.services.embedding import EmbeddingService
from app.services.ingestion_service import IngestionService
from app.services.llm_service import LLMService
from app.services.query_service import QueryService


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(title=settings.app_name)
    app.include_router(router)

    @app.on_event("startup")
    def startup_event() -> None:
        graph_client = Neo4jClient(
            uri=settings.neo4j_uri,
            username=settings.neo4j_username,
            password=settings.neo4j_password,
            database=settings.neo4j_database,
        )
        embedding_service = EmbeddingService(dimensions=settings.vector_dimensions)
        llm_service = LLMService(settings=settings)
        query_service = QueryService(
            settings=settings,
            graph_client=graph_client,
            llm_service=llm_service,
            embedding_service=embedding_service,
        )
        ingestion_service = IngestionService(
            graph_client=graph_client,
            embedding_service=embedding_service,
        )

        app.state.graph_client = graph_client
        app.state.llm_service = llm_service
        app.state.query_service = query_service
        app.state.ingestion_service = ingestion_service

        if settings.bootstrap_schema_on_startup:
            # Schema bootstrap is best-effort so API can still start for debugging.
            try:
                ensure_schema(graph_client, settings)
            except Exception:
                pass

    @app.on_event("shutdown")
    def shutdown_event() -> None:
        graph_client = getattr(app.state, "graph_client", None)
        if graph_client is not None:
            close_fn = getattr(graph_client, "close", None)
            if callable(close_fn):
                close_fn()

    return app


app = create_app()
