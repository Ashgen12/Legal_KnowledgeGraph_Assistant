# Legal Knowledge Graph Assistant

Graph-based legal query system for the Companies Act corpus using Neo4j as the primary knowledge store.
The system ingests Act, Rules, and Amendment documents, then answers natural language legal questions with traceable graph evidence.

## Core Features

1. Section versioning
	- Returns current effective text for a section.
2. Amendment tracking
	- Returns amendments affecting a section with action type and date.
3. Rule applicability
	- Returns rules derived for a section.
4. Context explanation
	- Returns a structured explanation using section text, references, rules, and amendments.
5. Explainability
	- Every answer includes citations.
	- UI provides Show Trace to inspect Cypher, parameters, and returned records.
6. Voice input
	- Frontend microphone pipeline supports speech-to-query flow.

## Tech Stack

1. Database: Neo4j
2. Backend API: FastAPI
3. Intelligence layer: Gemini 2.5 Pro plus deterministic graph querying
4. Frontend: Chainlit

## Project Layout

1. Backend
	- app/main.py: app bootstrap
	- app/api/routes.py: API endpoints
	- app/services/query_service.py: query orchestration
	- app/services/llm_service.py: query interpretation and response generation
	- app/services/ingestion_service.py: graph write pipeline
2. Ingestion
	- ingest/parser.py: legal document parsing
	- ingest/ingest.py: ingestion runner
3. Frontend
	- app.py: Chainlit app entrypoint
	- .chainlit/config.toml: frontend settings
4. Validation
	- tests/: backend tests
	- scripts/ui_e2e_test.py: websocket E2E flow checks
5. Documents
	- Docs/: input/reference files

## Input Documents

Required legal source files are stored under Docs:

1. Docs/Companies Act, 2013.pdf
2. Docs/Companies Rules, 2014.pdf
3. Docs/Corporate Laws (Amendment) Act, 2026.pdf

Default ingestion paths are already configured to these locations.

## Setup

1. Create and activate virtual environment

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

2. Configure environment

```powershell
copy .env.example .env
```

Set Neo4j and Gemini values in .env.

## Neo4j Prerequisite (Docker)

If your Neo4j is running in Docker, Docker must be running before ingestion or API usage.

1. Start Docker Desktop.
2. Ensure the Neo4j container is running.
3. Then run ingestion and start the app.

Example commands (adjust to your setup):

```powershell
docker start <neo4j_container_name>
# or
docker compose up -d neo4j
```

Quick validation after app startup:

1. Call `GET /health`
2. Confirm `neo4j_connected: true`

## Build Graph

```powershell
python -m ingest.ingest --dry-run
python -m ingest.ingest
```

## Run Application

Option A: start backend and frontend together

```powershell
powershell -ExecutionPolicy Bypass -File .\start-all.ps1
```

Option B: run separately

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
chainlit run app.py --host 127.0.0.1 --port 8501
```

Stop both services:

```powershell
powershell -ExecutionPolicy Bypass -File .\stop-all.ps1
```

## How To Interact

1. Open UI at http://127.0.0.1:8501
2. Type legal queries in plain language
3. Use starter prompts for common queries
4. Use microphone button for speech input
5. Click Show Trace on answers for graph-level explainability

## Demo Screenshots

These screenshots are from the demo folder and show the application flow.

| Home Screen and Starter Prompts | In-App README and Feature Overview |
| --- | --- |
| ![Home Screen and Starter Prompts](demo/1.png) | ![In-App README and Feature Overview](demo/2.png) |

| Amendment Query Response with Citations | Execution Trace and Voice Input State |
| --- | --- |
| ![Amendment Query Response with Citations](demo/3.png) | ![Execution Trace and Voice Input State](demo/4.png) |

| Section 3 Context Explanation (Part 1) | Section 3 Context Explanation (Part 2) |
| --- | --- |
| ![Section 3 Context Explanation Part 1](demo/5.png) | ![Section 3 Context Explanation Part 2](demo/6.png) |

## API Endpoints

1. GET /health
2. POST /query
3. POST /ingest

Example query request:

```json
{
  "question": "What amendments affected Section 58?"
}
```

## Quality Checks

```powershell
pytest -q
python -m compileall app ingest app.py
python scripts/ui_e2e_test.py
```

## Assignment Alignment Summary

1. Neo4j as primary legal representation: implemented
2. Graph modeling with legal nodes and relationships: implemented
3. Cypher-driven mandatory query types: implemented
4. AI layer for natural language interpretation and grounded responses: implemented
5. Traceable outputs with evidence from graph: implemented
