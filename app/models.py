from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class QueryType(str, Enum):
    SECTION_VERSIONING = "section_versioning"
    AMENDMENT_TRACKING = "amendment_tracking"
    RULE_APPLICABILITY = "rule_applicability"
    CONTEXT_EXPLANATION = "context_explanation"


class UserQueryRequest(BaseModel):
    question: str = Field(..., min_length=3)


class ParsedIntent(BaseModel):
    query_type: QueryType
    section_number: Optional[str] = None
    confidence: float = 0.0
    reasoning: str = ""


class QueryTrace(BaseModel):
    query_type: QueryType
    cypher: str
    parameters: Dict[str, Any]
    records: List[Dict[str, Any]]


class UserQueryResponse(BaseModel):
    answer: str
    query_type: QueryType
    citations: List[str] = Field(default_factory=list)
    trace: QueryTrace


class HealthResponse(BaseModel):
    status: str
    neo4j_connected: bool
    llm_mode: str


class IngestRequest(BaseModel):
    act_pdf_path: str
    rules_pdf_path: str
    amendment_pdf_path: str
    dry_run: bool = False


class IngestionSummary(BaseModel):
    sections: int = 0
    subsections: int = 0
    clauses: int = 0
    rules: int = 0
    amendments: int = 0
    references: int = 0
    message: str = ""
