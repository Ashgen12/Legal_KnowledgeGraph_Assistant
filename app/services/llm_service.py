from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from app.config import Settings
from app.models import ParsedIntent, QueryType

try:
    import google.generativeai as genai
except ImportError:  # pragma: no cover
    genai = None


SECTION_PATTERN = re.compile(r"(?:section|sec)\s*(\d+[A-Za-z]?)", re.IGNORECASE)


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model = None
        self._gemini_enabled = bool(settings.llm_enabled and settings.gemini_api_key and genai)

        if self._gemini_enabled:
            genai.configure(api_key=settings.gemini_api_key)
            self._model = genai.GenerativeModel(settings.gemini_model)

    @property
    def mode(self) -> str:
        return "gemini" if self._gemini_enabled else "heuristic"

    def classify_query(self, question: str) -> ParsedIntent:
        if self._gemini_enabled:
            try:
                return self._classify_with_gemini(question)
            except Exception:
                if not self._settings.use_heuristic_fallback:
                    raise

        return self._classify_with_heuristics(question)

    def generate_grounded_answer(
        self,
        question: str,
        query_type: QueryType,
        records: List[Dict[str, Any]],
    ) -> Tuple[str, List[str]]:
        if query_type in {QueryType.RULE_APPLICABILITY, QueryType.AMENDMENT_TRACKING}:
            return self._grounded_answer_with_heuristics(query_type, records), self._extract_citations(records)

        if self._gemini_enabled:
            try:
                answer = self._grounded_answer_with_gemini(question, query_type, records)
                return answer, self._extract_citations(records)
            except Exception:
                if not self._settings.use_heuristic_fallback:
                    raise

        return self._grounded_answer_with_heuristics(query_type, records), self._extract_citations(records)

    def _classify_with_gemini(self, question: str) -> ParsedIntent:
        prompt = f"""
You are a legal query classifier.
Classify the user question into one of these values only:
- section_versioning
- amendment_tracking
- rule_applicability
- context_explanation

Extract section number if present (for example: 3, 10A, 58).
Return strictly valid JSON with this schema:
{{
  "query_type": "<one_value>",
  "section_number": "<string_or_null>",
  "confidence": <0_to_1_float>,
  "reasoning": "<short_reason>"
}}

User question: {question}
""".strip()

        raw = self._generate(prompt)
        payload = self._safe_json_load(raw)

        query_type_raw = str(payload.get("query_type", QueryType.CONTEXT_EXPLANATION.value)).strip()
        if query_type_raw not in QueryType._value2member_map_:
            query_type_raw = QueryType.CONTEXT_EXPLANATION.value

        return ParsedIntent(
            query_type=QueryType(query_type_raw),
            section_number=self._normalize_section(payload.get("section_number")),
            confidence=float(payload.get("confidence", 0.8)),
            reasoning=str(payload.get("reasoning", "classified by gemini")),
        )

    def _classify_with_heuristics(self, question: str) -> ParsedIntent:
        lowered = question.lower()
        section_number = self._extract_section(question)

        if "current" in lowered and "version" in lowered:
            query_type = QueryType.SECTION_VERSIONING
        elif "amend" in lowered:
            query_type = QueryType.AMENDMENT_TRACKING
        elif "rule" in lowered and ("applicable" in lowered or "under" in lowered):
            query_type = QueryType.RULE_APPLICABILITY
        elif "explain" in lowered or "context" in lowered:
            query_type = QueryType.CONTEXT_EXPLANATION
        else:
            query_type = QueryType.CONTEXT_EXPLANATION

        return ParsedIntent(
            query_type=query_type,
            section_number=section_number,
            confidence=0.55,
            reasoning="classified by heuristic intent parser",
        )

    def _grounded_answer_with_gemini(
        self,
        question: str,
        query_type: QueryType,
        records: List[Dict[str, Any]],
    ) -> str:
        if not records:
            return "No graph evidence was found for this question."

        evidence = json.dumps(records[:10], ensure_ascii=True)
        prompt = f"""
You are a legal knowledge assistant.
Answer only from the graph evidence below.
Do not use outside facts.
Mention section/rule/amendment identifiers explicitly.
    If current_text is present and non-empty, use it as the primary basis of the answer.
    Do not say data is missing when current_text or section_title is available.
    When evidence is partial, say exactly which fields are available.

Question: {question}
Query type: {query_type.value}
Graph evidence JSON: {evidence}

Write a short, structured answer.
""".strip()

        return self._generate(prompt)

    def _grounded_answer_with_heuristics(
        self,
        query_type: QueryType,
        records: List[Dict[str, Any]],
    ) -> str:
        if not records:
            if query_type == QueryType.AMENDMENT_TRACKING:
                return "No amendments are linked to this section in the ingested amendment corpus."

            if query_type == QueryType.RULE_APPLICABILITY:
                return "Applicable rules:\nNo derived rules found."

            if query_type == QueryType.SECTION_VERSIONING:
                return "No versioned text was found for the requested section."

            return "No graph evidence was found for this question."

        if query_type == QueryType.SECTION_VERSIONING:
            row = records[0]
            return (
                f"Section {row.get('section_number')} ({row.get('section_title')}) current text effective from "
                f"{row.get('valid_from')}: {row.get('current_text')}"
            )

        if query_type == QueryType.AMENDMENT_TRACKING:
            section_number = None
            section_title = None
            timeline: List[Dict[str, Any]] = []

            for row in records:
                section_number = section_number or row.get("section_number")
                section_title = section_title or row.get("section_title")

                grouped_amendments = row.get("amendments")
                if isinstance(grouped_amendments, list):
                    for amendment in grouped_amendments:
                        if not isinstance(amendment, dict):
                            continue
                        if not amendment.get("amendment_id") and not amendment.get("amendment_title"):
                            continue
                        timeline.append(amendment)
                    continue

                if row.get("amendment_id") or row.get("amendment_title"):
                    timeline.append(
                        {
                            "amendment_id": row.get("amendment_id"),
                            "amendment_title": row.get("amendment_title"),
                            "amendment_year": row.get("amendment_year"),
                            "effective_date": row.get("effective_date"),
                            "change_type": row.get("change_type"),
                        }
                    )

            deduped_timeline: List[Dict[str, Any]] = []
            seen_timeline_keys = set()
            for item in timeline:
                key = (
                    item.get("amendment_title"),
                    item.get("amendment_year"),
                    item.get("effective_date"),
                    item.get("change_type"),
                )
                if key in seen_timeline_keys:
                    continue
                seen_timeline_keys.add(key)
                deduped_timeline.append(item)

            section_label = f"Section {section_number}" if section_number else "this section"
            if section_title:
                section_label = f"{section_label} ({section_title})"

            if not deduped_timeline:
                return f"No amendments are linked to {section_label} in the ingested amendment corpus."

            ordered_timeline = sorted(
                deduped_timeline,
                key=lambda item: str(item.get("effective_date") or ""),
                reverse=True,
            )

            lines = []
            for item in ordered_timeline:
                amendment_name = str(item.get("amendment_title") or item.get("amendment_id") or "Unknown amendment")
                amendment_year = item.get("amendment_year")
                effective_date = item.get("effective_date") or "date unavailable"
                change_type = str(item.get("change_type") or "UNSPECIFIED")
                year_suffix = f", {amendment_year}" if amendment_year else ""
                lines.append(
                    f"- {amendment_name}{year_suffix} | effective: {effective_date} | action: {change_type}"
                )

            return f"Amendments affecting {section_label}:\n" + "\n".join(lines)

        if query_type == QueryType.RULE_APPLICABILITY:
            lines: List[str] = []
            seen_rule_numbers = set()
            sorted_rows = sorted(
                records,
                key=lambda row: int(str(row.get("rule_number"))) if str(row.get("rule_number", "")).isdigit() else 10**9,
            )

            for row in sorted_rows:
                raw_rule_number = row.get("rule_number")
                if raw_rule_number is None:
                    continue

                rule_number = str(raw_rule_number).strip()
                if not rule_number or rule_number in seen_rule_numbers:
                    continue

                seen_rule_numbers.add(rule_number)
                rule_title = str(row.get("rule_title", "")).strip().rstrip(".")
                if rule_title:
                    lines.append(f"- Rule {rule_number}: {rule_title}")
                else:
                    lines.append(f"- Rule {rule_number}")

            return "Applicable rules:\n" + ("\n".join(lines) if lines else "No derived rules found.")

        row = records[0]
        return (
            f"Section {row.get('section_number')} context: {row.get('section_title')}\n"
            f"Current text: {row.get('current_text')}\n"
            f"Rules linked: {len([r for r in row.get('rules', []) if r.get('rule_number')])}\n"
            f"Amendments linked: {len([a for a in row.get('amendments', []) if a.get('title')])}"
        )

    def _extract_citations(self, records: List[Dict[str, Any]]) -> List[str]:
        citations: List[str] = []
        for row in records:
            section_number = row.get("section_number")
            if section_number:
                citations.append(f"Section {section_number}")

            rule_number = row.get("rule_number")
            if rule_number:
                citations.append(f"Rule {rule_number}")

            amendment_title = row.get("amendment_title")
            if amendment_title:
                citations.append(str(amendment_title))

            grouped_amendments = row.get("amendments")
            if isinstance(grouped_amendments, list):
                for amendment in grouped_amendments:
                    if not isinstance(amendment, dict):
                        continue
                    amendment_group_title = amendment.get("amendment_title")
                    if amendment_group_title:
                        citations.append(str(amendment_group_title))

        deduped: List[str] = []
        seen = set()
        for citation in citations:
            if citation in seen:
                continue
            seen.add(citation)
            deduped.append(citation)
        return deduped

    def _extract_section(self, question: str) -> Optional[str]:
        match = SECTION_PATTERN.search(question)
        if not match:
            return None
        return self._normalize_section(match.group(1))

    def _normalize_section(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        normalized = str(value).strip().upper().replace("SECTION", "").strip()
        return normalized or None

    def _safe_json_load(self, text: str) -> Dict[str, Any]:
        cleaned = text.strip()

        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            cleaned = cleaned.replace("json\n", "", 1).strip()

        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

        return json.loads(cleaned)

    def _generate(self, prompt: str) -> str:
        if not self._model:
            raise RuntimeError("Gemini model is not initialized")

        response = self._model.generate_content(
            prompt,
            generation_config={"temperature": 0.1},
        )

        text = getattr(response, "text", None)
        if text:
            return str(text).strip()

        candidates = getattr(response, "candidates", [])
        if candidates:
            parts = getattr(candidates[0].content, "parts", [])
            joined = " ".join(getattr(part, "text", "") for part in parts)
            return joined.strip()

        return ""
