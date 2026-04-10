from __future__ import annotations

import hashlib
from typing import Any, Dict, List

from app.models import IngestionSummary
from app.services.embedding import EmbeddingService


ALLOWED_AMENDMENT_RELATIONSHIPS = {
    "INSERTS": "INSERTS",
    "SUBSTITUTES": "SUBSTITUTES",
    "DELETES": "DELETES",
}


class IngestionService:
    def __init__(self, graph_client: Any, embedding_service: EmbeddingService) -> None:
        self._graph_client = graph_client
        self._embedding_service = embedding_service

    def ingest_corpus(
        self,
        corpus: Dict[str, Any],
        dry_run: bool = False,
        reset_graph: bool = True,
    ) -> IngestionSummary:
        sections = corpus.get("sections", [])
        rules = corpus.get("rules", [])
        amendments = corpus.get("amendments", [])

        subsection_count = sum(len(section.get("subsections", [])) for section in sections)
        clause_count = sum(
            len(subsection.get("clauses", []))
            for section in sections
            for subsection in section.get("subsections", [])
        )
        reference_count = sum(len(section.get("references", [])) for section in sections)

        summary = IngestionSummary(
            sections=len(sections),
            subsections=subsection_count,
            clauses=clause_count,
            rules=len(rules),
            amendments=len(amendments),
            references=reference_count,
            message="Dry run complete" if dry_run else "Ingestion complete",
        )

        if dry_run:
            return summary

        if reset_graph:
            # Rebuild from scratch so stale noisy nodes from prior parses do not pollute answers.
            self._graph_client.execute_cypher("MATCH (n) DETACH DELETE n", read_only=False)

        act = corpus.get("act", {})
        self._upsert_act(act)

        for section in sections:
            self._upsert_section(act_id=act.get("act_id", "act:companies-2013"), section=section)

        for section in sections:
            self._upsert_section_references(section)

        for rule in rules:
            self._upsert_rule(rule)

        for amendment in amendments:
            self._apply_amendment(amendment)

        return summary

    def _upsert_act(self, act: Dict[str, Any]) -> None:
        query = """
            MERGE (a:Act {act_id: $act_id})
            SET a.title = $title,
                a.enactment_year = $enactment_year
        """
        self._graph_client.execute_cypher(
            query,
            parameters={
                "act_id": act.get("act_id", "act:companies-2013"),
                "title": act.get("title", "THE COMPANIES ACT, 2013"),
                "enactment_year": act.get("enactment_year", 2013),
            },
            read_only=False,
        )

    def _upsert_section(self, act_id: str, section: Dict[str, Any]) -> None:
        section_number = str(section.get("section_number", "")).upper()
        section_id = self._section_id(section_number)
        section_title = str(section.get("title", "Untitled section")).strip()
        body_text = str(section.get("text", "")).strip()
        text = f"{section_title}\n{body_text}".strip() if body_text else section_title
        version_id = self._version_id(section_id, text)

        section_query = """
            MERGE (s:Section {section_id: $section_id})
            SET s.section_number = $section_number,
                s.title = $title,
                s.is_omitted = $is_omitted
            WITH s
            MATCH (a:Act {act_id: $act_id})
            MERGE (a)-[:HAS_SECTION]->(s)
        """
        self._graph_client.execute_cypher(
            section_query,
            parameters={
                "act_id": act_id,
                "section_id": section_id,
                "section_number": section_number,
                "title": section_title,
                "is_omitted": bool(section.get("is_omitted", False)),
            },
            read_only=False,
        )

        version_query = """
            MERGE (v:ProvisionVersion {version_id: $version_id})
            SET v.text = $text,
                v.valid_from = $valid_from,
                v.valid_to = $valid_to,
                v.embedding = $embedding
            WITH v
            MATCH (s:Section {section_id: $section_id})
            MERGE (s)-[:HAS_VERSION]->(v)
            WITH s, v
            OPTIONAL MATCH (s)-[old_rel:CURRENT_VERSION]->(:ProvisionVersion)
            DELETE old_rel
            MERGE (s)-[:CURRENT_VERSION]->(v)
        """
        self._graph_client.execute_cypher(
            version_query,
            parameters={
                "section_id": section_id,
                "version_id": version_id,
                "text": text,
                "valid_from": section.get("valid_from", "2013-01-01"),
                "valid_to": section.get("valid_to"),
                "embedding": self._embedding_service.embed(text),
            },
            read_only=False,
        )

        for subsection in section.get("subsections", []):
            subsection_number = str(subsection.get("subsection_number", "")).strip()
            subsection_id = f"{section_id}:sub:{subsection_number}"
            subsection_query = """
                MATCH (s:Section {section_id: $section_id})
                MERGE (ss:Subsection {subsection_id: $subsection_id})
                SET ss.subsection_number = $subsection_number,
                    ss.text = $text
                MERGE (s)-[:HAS_SUBSECTION]->(ss)
            """
            self._graph_client.execute_cypher(
                subsection_query,
                parameters={
                    "section_id": section_id,
                    "subsection_id": subsection_id,
                    "subsection_number": subsection_number,
                    "text": subsection.get("text", ""),
                },
                read_only=False,
            )

            for clause in subsection.get("clauses", []):
                clause_label = str(clause.get("clause_label", "")).strip()
                clause_id = f"{subsection_id}:clause:{clause_label}"
                clause_query = """
                    MATCH (ss:Subsection {subsection_id: $subsection_id})
                    MERGE (c:Clause {clause_id: $clause_id})
                    SET c.clause_label = $clause_label,
                        c.text = $text
                    MERGE (ss)-[:HAS_CLAUSE]->(c)
                """
                self._graph_client.execute_cypher(
                    clause_query,
                    parameters={
                        "subsection_id": subsection_id,
                        "clause_id": clause_id,
                        "clause_label": clause_label,
                        "text": clause.get("text", ""),
                    },
                    read_only=False,
                )

    def _upsert_section_references(self, section: Dict[str, Any]) -> None:
        source_section_number = str(section.get("section_number", "")).upper()
        source_section_id = self._section_id(source_section_number)

        for ref_number in section.get("references", []):
            normalized_ref = str(ref_number).upper()
            target_section_id = self._section_id(normalized_ref)
            query = """
                MATCH (source:Section {section_id: $source_section_id})
                MERGE (target:Section {section_id: $target_section_id})
                ON CREATE SET target.section_number = $target_section_number,
                              target.title = 'Placeholder section',
                              target.is_omitted = false
                MERGE (source)-[:REFERS_TO]->(target)
            """
            self._graph_client.execute_cypher(
                query,
                parameters={
                    "source_section_id": source_section_id,
                    "target_section_id": target_section_id,
                    "target_section_number": normalized_ref,
                },
                read_only=False,
            )

    def _upsert_rule(self, rule: Dict[str, Any]) -> None:
        rule_number = str(rule.get("rule_number", "")).upper()
        rule_id = f"rule:{rule_number}"
        rule_text = rule.get("text", "")

        rule_query = """
            MERGE (r:Rule {rule_id: $rule_id})
            SET r.rule_number = $rule_number,
                r.title = $title,
                r.text = $text,
                r.embedding = $embedding
        """
        self._graph_client.execute_cypher(
            rule_query,
            parameters={
                "rule_id": rule_id,
                "rule_number": rule_number,
                "title": rule.get("title", "Untitled rule"),
                "text": rule_text,
                "embedding": self._embedding_service.embed(rule_text),
            },
            read_only=False,
        )

        for section_number in rule.get("applies_to_sections", []):
            normalized_section = str(section_number).upper()
            section_id = self._section_id(normalized_section)
            rule_link_query = """
                MATCH (r:Rule {rule_id: $rule_id})
                MERGE (s:Section {section_id: $section_id})
                ON CREATE SET s.section_number = $section_number,
                              s.title = 'Placeholder section',
                              s.is_omitted = false
                MERGE (r)-[:DERIVED_RULE]->(s)
            """
            self._graph_client.execute_cypher(
                rule_link_query,
                parameters={
                    "rule_id": rule_id,
                    "section_id": section_id,
                    "section_number": normalized_section,
                },
                read_only=False,
            )

        for ref_number in rule.get("references", []):
            normalized_ref = str(ref_number).upper()
            target_section_id = self._section_id(normalized_ref)
            reference_query = """
                MATCH (r:Rule {rule_id: $rule_id})
                MERGE (target:Section {section_id: $target_section_id})
                ON CREATE SET target.section_number = $target_section_number,
                              target.title = 'Placeholder section',
                              target.is_omitted = false
                MERGE (r)-[:REFERS_TO]->(target)
            """
            self._graph_client.execute_cypher(
                reference_query,
                parameters={
                    "rule_id": rule_id,
                    "target_section_id": target_section_id,
                    "target_section_number": normalized_ref,
                },
                read_only=False,
            )

    def _apply_amendment(self, amendment: Dict[str, Any]) -> None:
        amendment_id = str(amendment.get("amendment_id", "")).strip() or "amendment:unknown"
        section_number = str(amendment.get("target_section", "")).upper()
        section_id = self._section_id(section_number)

        amendment_query = """
            MERGE (am:Amendment {amendment_id: $amendment_id})
            SET am.title = $title,
                am.year = $year,
                am.effective_date = $effective_date
            WITH am
            MERGE (s:Section {section_id: $section_id})
            ON CREATE SET s.section_number = $section_number,
                          s.title = 'Placeholder section',
                          s.is_omitted = false
            MERGE (s)-[:AMENDED_BY]->(am)
        """
        self._graph_client.execute_cypher(
            amendment_query,
            parameters={
                "amendment_id": amendment_id,
                "title": amendment.get("title", "Unknown amendment"),
                "year": int(amendment.get("year", 0)) if str(amendment.get("year", "")).isdigit() else None,
                "effective_date": amendment.get("effective_date", "2026-01-01"),
                "section_id": section_id,
                "section_number": section_number,
            },
            read_only=False,
        )

        action_raw = str(amendment.get("action", "")).upper()
        relationship = ALLOWED_AMENDMENT_RELATIONSHIPS.get(action_raw)
        if relationship:
            relation_query = f"""
                MATCH (am:Amendment {{amendment_id: $amendment_id}})
                MATCH (s:Section {{section_id: $section_id}})
                MERGE (am)-[:{relationship}]->(s)
            """
            self._graph_client.execute_cypher(
                relation_query,
                parameters={
                    "amendment_id": amendment_id,
                    "section_id": section_id,
                },
                read_only=False,
            )

        new_text = amendment.get("new_text")
        if new_text or action_raw == "DELETES":
            if action_raw == "DELETES":
                new_text = new_text or "[Omitted.]"

            close_current_query = """
                MATCH (s:Section {section_id: $section_id})-[current_rel:CURRENT_VERSION]->(old:ProvisionVersion)
                SET old.valid_to = $valid_to
                DELETE current_rel
            """
            self._graph_client.execute_cypher(
                close_current_query,
                parameters={
                    "section_id": section_id,
                    "valid_to": amendment.get("effective_date", "2026-01-01"),
                },
                read_only=False,
            )

            version_id = self._version_id(section_id, f"{amendment_id}:{new_text}")
            version_query = """
                MATCH (s:Section {section_id: $section_id})
                MERGE (v:ProvisionVersion {version_id: $version_id})
                SET v.text = $text,
                    v.valid_from = $valid_from,
                    v.valid_to = null,
                    v.embedding = $embedding
                MERGE (s)-[:HAS_VERSION]->(v)
                MERGE (s)-[:CURRENT_VERSION]->(v)
                SET s.is_omitted = $is_omitted
            """
            self._graph_client.execute_cypher(
                version_query,
                parameters={
                    "section_id": section_id,
                    "version_id": version_id,
                    "text": new_text,
                    "valid_from": amendment.get("effective_date", "2026-01-01"),
                    "embedding": self._embedding_service.embed(new_text),
                    "is_omitted": action_raw == "DELETES",
                },
                read_only=False,
            )

    def _section_id(self, section_number: str) -> str:
        return f"section:{section_number.upper()}"

    def _version_id(self, section_id: str, text: str) -> str:
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        return f"{section_id}:v:{digest}"
