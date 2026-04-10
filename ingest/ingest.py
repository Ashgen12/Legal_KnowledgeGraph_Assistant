from __future__ import annotations

import argparse
import json

from app.config import get_settings
from app.database.neo4j_client import Neo4jClient
from app.database.schema import ensure_schema
from app.services.embedding import EmbeddingService
from app.services.ingestion_service import IngestionService
from ingest.parser import build_corpus


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest legal PDFs into Neo4j")
    parser.add_argument("--act-pdf", default="Docs/Companies Act, 2013.pdf")
    parser.add_argument("--rules-pdf", default="Docs/Companies Rules, 2014.pdf")
    parser.add_argument("--amendment-pdf", default="Docs/Corporate Laws (Amendment) Act, 2026.pdf")
    parser.add_argument("--dry-run", action="store_true", help="Parse and summarize without writing to Neo4j")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()

    graph_client = Neo4jClient(
        uri=settings.neo4j_uri,
        username=settings.neo4j_username,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )

    try:
        ensure_schema(graph_client, settings)

        corpus = build_corpus(
            act_pdf_path=args.act_pdf,
            rules_pdf_path=args.rules_pdf,
            amendment_pdf_path=args.amendment_pdf,
        )

        ingestion_service = IngestionService(
            graph_client=graph_client,
            embedding_service=EmbeddingService(dimensions=settings.vector_dimensions),
        )
        summary = ingestion_service.ingest_corpus(corpus, dry_run=args.dry_run)
        print(json.dumps(summary.model_dump(), indent=2))
    finally:
        graph_client.close()


if __name__ == "__main__":
    main()
