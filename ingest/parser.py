from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

# Supports both standard headings ("10A. ...") and bracketed headings ("[10A. ...")
SECTION_HEADER_PATTERN = re.compile(r"^\s*\[?\s*(\d+[A-Z]?)\.\s+(.+)$")
SUBSECTION_PATTERN = re.compile(r"^\s*\((\d+[A-Z]?)\)\s+(.+)$")
CLAUSE_PATTERN = re.compile(r"^\s*\(([a-z]{1,2})\)\s+(.+)$")
REFERENCE_PATTERN = re.compile(r"\bsection(?:s)?\s+(\d+[A-Z]?)\b", re.IGNORECASE)
AMENDMENT_SECTION_PATTERN = re.compile(r"(?:in|for)\s+section\s+(\d+[A-Z]?)", re.IGNORECASE)
RULE_INTRO_SUBRULE_PATTERN = re.compile(r"^\s*\(\d+[A-Z]?\)")
RULE_TITLE_NOISE_PATTERN = re.compile(
    r"\b(attachment|pre-?fill|dsc box|optional|srn|cin|din|passport|specimen signatures|board resolution)\b",
    re.IGNORECASE,
)
RULE_BODY_STOP_PATTERN = re.compile(
    r"\b(form\s+no\.|attachments?|declaration|dsc\s+box|pre-?fill|remove\s+attachment)\b",
    re.IGNORECASE,
)


def extract_text_from_pdf(pdf_path: str) -> str:
    source_path = Path(pdf_path)
    if not source_path.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    pdftotext_path = shutil.which("pdftotext")
    if pdftotext_path:
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as handle:
            txt_path = Path(handle.name)

        try:
            command = [pdftotext_path, "-layout", "-enc", "UTF-8", str(source_path), str(txt_path)]
            subprocess.run(command, check=True, capture_output=True)
            return txt_path.read_text(encoding="utf-8", errors="ignore")
        finally:
            if txt_path.exists():
                txt_path.unlink()

    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Install pypdf or ensure pdftotext is available") from exc

    reader = PdfReader(str(source_path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def build_corpus(act_pdf_path: str, rules_pdf_path: str, amendment_pdf_path: str) -> Dict[str, Any]:
    act_text = extract_text_from_pdf(act_pdf_path)
    rules_text = extract_text_from_pdf(rules_pdf_path)
    amendment_text = extract_text_from_pdf(amendment_pdf_path)

    sections = parse_act_text(act_text)
    rules = parse_rules_text(rules_text)
    amendments = parse_amendments_text(amendment_text)

    return {
        "act": {
            "act_id": "act:companies-2013",
            "title": "THE COMPANIES ACT, 2013",
            "enactment_year": 2013,
        },
        "sections": sections,
        "rules": rules,
        "amendments": amendments,
    }


def parse_act_text(text: str) -> List[Dict[str, Any]]:
    parsed = _select_best_blocks(_parse_numbered_blocks(text), kind="section")
    sections: List[Dict[str, Any]] = []

    for item in parsed:
        title = item["title"].strip()
        body = item["text"].strip()
        reference_source = f"{title}\n{body}".strip()

        sections.append(
            {
                "section_number": item["number"],
                "title": title,
                "text": body,
                "is_omitted": "[omitted" in reference_source.lower(),
                "subsections": _extract_subsections(body),
                "references": _extract_references(reference_source),
                "valid_from": "2013-01-01",
                "valid_to": None,
            }
        )

    return sections


def parse_rules_text(text: str) -> List[Dict[str, Any]]:
    all_blocks = _parse_numbered_blocks(text)
    parsed = _select_canonical_rule_run(all_blocks)
    if not parsed:
        parsed = _select_best_blocks(all_blocks, kind="rule")

    rules: List[Dict[str, Any]] = []

    for item in parsed:
        title = item["title"].strip()
        rule_text = _clean_rule_text(item["text"])
        applies_to_sections = _extract_rule_applicability_sections(title, rule_text)
        reference_window = "\n".join(rule_text.splitlines()[:40]).strip()
        reference_source = f"{title}\n{reference_window}".strip()
        references = _extract_references(reference_source)

        rules.append(
            {
                "rule_number": item["number"],
                "title": title,
                "text": rule_text,
                "applies_to_sections": applies_to_sections,
                "references": references,
            }
        )

    return rules


def parse_amendments_text(text: str) -> List[Dict[str, Any]]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    amendments: List[Dict[str, Any]] = []
    current_section = None

    for index, line in enumerate(lines):
        section_match = AMENDMENT_SECTION_PATTERN.search(line)
        if section_match:
            current_section = section_match.group(1).upper()

        if not current_section:
            continue

        lowered = line.lower()
        action = None
        if "shall be inserted" in lowered or "inserted, namely" in lowered:
            action = "INSERTS"
        elif "shall be substituted" in lowered or "the following shall be substituted" in lowered:
            action = "SUBSTITUTES"
        elif "shall be omitted" in lowered or "stand omitted" in lowered:
            action = "DELETES"

        if not action:
            continue

        window = " ".join(lines[index : index + 3]).strip()
        amendments.append(
            {
                "amendment_id": f"amendment:2026:{current_section}:{len(amendments) + 1}",
                "title": "Corporate Laws (Amendment) Act, 2026",
                "year": 2026,
                "effective_date": "2026-01-01",
                "target_section": current_section,
                "action": action,
                "new_text": "[Omitted.]" if action == "DELETES" else window,
            }
        )

    return amendments


def _parse_numbered_blocks(text: str) -> List[Dict[str, str]]:
    lines = text.splitlines()
    blocks: List[Dict[str, Any]] = []

    current_number = None
    current_title = None
    current_position = 0
    buffer: List[str] = []

    for index, line in enumerate(lines):
        header_match = SECTION_HEADER_PATTERN.match(line)
        if header_match:
            if current_number is not None:
                blocks.append(
                    {
                        "number": current_number,
                        "title": current_title or "Untitled",
                        "text": "\n".join(buffer).strip(),
                        "position": current_position,
                    }
                )

            current_number = header_match.group(1).upper()
            title, inline_body = _split_heading_title_and_inline_body(header_match.group(2))
            current_title = title or "Untitled"
            current_position = index
            buffer = [inline_body] if inline_body else []
            continue

        if current_number is not None:
            cleaned = line.rstrip()
            if cleaned:
                buffer.append(cleaned)

    if current_number is not None:
        blocks.append(
            {
                "number": current_number,
                "title": current_title or "Untitled",
                "text": "\n".join(buffer).strip(),
                "position": current_position,
            }
        )

    return blocks


def _split_heading_title_and_inline_body(raw_heading: str) -> Tuple[str, str]:
    heading = raw_heading.strip().strip("]").strip()
    heading = re.sub(r"\s+", " ", heading)

    # Some sections embed body start in the heading line, e.g. "...—(1) A company ..."
    inline_match = re.search(r"\s*[—–-]\s*\((\d+[A-Z]?)\)", heading)
    if inline_match:
        split_at = inline_match.start()
        title = heading[:split_at].strip(" .-–—")
        inline = heading[split_at:].lstrip(" -–—")
        return title, inline

    return heading, ""


def _ascii_alpha_ratio(value: str) -> float:
    if not value:
        return 0.0

    alpha_total = sum(1 for ch in value if ch.isalpha())
    if alpha_total == 0:
        return 0.0

    alpha_ascii = sum(1 for ch in value if ch.isascii() and ch.isalpha())
    return alpha_ascii / alpha_total


def _score_block(block: Dict[str, Any], kind: str) -> float:
    title = str(block.get("title", "")).strip()
    text = str(block.get("text", "")).strip()
    position = int(block.get("position", 0) or 0)

    score = 0.0
    score += min(len(text), 6000)
    score += min(len(title), 200)
    score += 300 * _ascii_alpha_ratio(f"{title} {text}")

    if len(text) < 20:
        score -= 180

    if re.search(r"\(\d+[A-Z]?\)", text):
        score += 180

    if re.search(r"\b(company|act|shall|section|rule)\b", f"{title} {text}", re.IGNORECASE):
        score += 120

    # A small early-document preference helps choose canonical headings among similar candidates.
    score -= position * 0.03

    if kind == "rule" and re.search(r"\bform\b", title, re.IGNORECASE):
        score -= 140

    if kind == "rule":
        if _ascii_alpha_ratio(title) < 0.85:
            score -= 2200

        if not re.search(r"[A-Za-z]{4,}", title):
            score -= 2200

        if RULE_TITLE_NOISE_PATTERN.search(title):
            score -= 1800

        if title.startswith(("(", "*")):
            score -= 1400

        if title.lower().startswith("notice is hereby given"):
            score -= 1400

        if re.fullmatch(r"[.\s_]+", title):
            score -= 2600

        if title.strip().endswith(".-"):
            score += 420

        # Avoid long form payloads dominating shorter canonical rule headings.
        score -= max(len(text) - 4000, 0) * 0.5

        # Rules appear in a contiguous heading run; later form artifacts are heavily penalized.
        score -= position * 0.18

    return score


def _select_best_blocks(blocks: List[Dict[str, Any]], kind: str) -> List[Dict[str, Any]]:
    best_by_number: Dict[str, Tuple[float, Dict[str, Any]]] = {}

    for block in blocks:
        number = str(block.get("number", "")).upper().strip()
        if not number:
            continue

        score = _score_block(block, kind=kind)
        existing = best_by_number.get(number)
        if existing is None or score > existing[0]:
            best_by_number[number] = (score, block)

    selected = [item[1] for item in best_by_number.values()]
    selected.sort(key=lambda item: int(item.get("position", 0) or 0))

    return selected


def _clean_rule_text(text: str) -> str:
    cleaned_lines: List[str] = []

    for line in text.splitlines():
        raw_line = line.rstrip()
        if not raw_line:
            continue

        if RULE_BODY_STOP_PATTERN.search(raw_line):
            break

        if "THE GAZETTE OF INDIA" in raw_line.upper():
            continue

        if re.search(r"\bSEC\.\s*\d+\([^)]*\)", raw_line, re.IGNORECASE):
            continue

        if _ascii_alpha_ratio(raw_line) < 0.45 and len(raw_line) > 40:
            continue

        cleaned_lines.append(raw_line)

    compact = "\n".join(cleaned_lines).strip()
    if len(compact) > 4500:
        compact = compact[:4500].rstrip()

    return compact


def _extract_rule_applicability_sections(title: str, rule_text: str) -> List[str]:
    intro_lines: List[str] = []

    for line in rule_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        if RULE_INTRO_SUBRULE_PATTERN.match(stripped):
            break

        intro_lines.append(stripped)
        if len(intro_lines) >= 8:
            break

    applicability_source = f"{title}\n{' '.join(intro_lines)}".strip()
    sections = _extract_references(applicability_source)
    return sections[:8]


def _numeric_rule_number(number: str) -> int | None:
    if not number or not number.isdigit():
        return None
    return int(number)


def _looks_like_rule_heading(title: str) -> bool:
    compact = re.sub(r"\s+", " ", title).strip()
    if not compact:
        return False

    if _ascii_alpha_ratio(compact) < 0.9:
        return False

    if compact.startswith(("(", "*")):
        return False

    if compact.lower().startswith("notice is hereby given"):
        return False

    if RULE_TITLE_NOISE_PATTERN.search(compact):
        return False

    if re.fullmatch(r"[.\s_]+", compact):
        return False

    return bool(re.search(r"[A-Za-z]{4,}", compact))


def _select_canonical_rule_run(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    candidates = []
    by_number: Dict[int, List[Dict[str, Any]]] = {}

    for block in blocks:
        number_raw = str(block.get("number", "")).strip()
        number = _numeric_rule_number(number_raw)
        title = str(block.get("title", ""))
        if number is None or not _looks_like_rule_heading(title):
            continue

        candidate = {
            "number": number,
            "title": title,
            "text": str(block.get("text", "")),
            "position": int(block.get("position", 0) or 0),
        }
        candidates.append(candidate)
        by_number.setdefault(number, []).append(candidate)

    if not candidates:
        return []

    for same_number in by_number.values():
        same_number.sort(key=lambda item: item["position"])

    candidates.sort(key=lambda item: item["position"])
    best_run: List[Dict[str, Any]] = []

    for start in candidates:
        run = [start]
        current_number = start["number"]
        current_position = start["position"]

        while True:
            next_number = current_number + 1
            next_candidates = [
                item
                for item in by_number.get(next_number, [])
                if item["position"] > current_position and item["position"] - current_position <= 400
            ]
            if not next_candidates:
                break

            next_item = next_candidates[0]
            run.append(next_item)
            current_number = next_number
            current_position = next_item["position"]

        if len(run) > len(best_run):
            best_run = run

    if len(best_run) < 10:
        return []

    return [
        {
            "number": str(item["number"]),
            "title": item["title"],
            "text": item["text"],
            "position": item["position"],
        }
        for item in best_run
    ]


def _extract_subsections(section_text: str) -> List[Dict[str, Any]]:
    subsections: List[Dict[str, Any]] = []
    current_subsection: Dict[str, Any] | None = None

    for line in section_text.splitlines():
        subsection_match = SUBSECTION_PATTERN.match(line)
        if subsection_match:
            current_subsection = {
                "subsection_number": subsection_match.group(1),
                "text": subsection_match.group(2).strip(),
                "clauses": [],
            }
            subsections.append(current_subsection)
            continue

        clause_match = CLAUSE_PATTERN.match(line)
        if clause_match and current_subsection is not None:
            current_subsection["clauses"].append(
                {
                    "clause_label": clause_match.group(1),
                    "text": clause_match.group(2).strip(),
                }
            )
            continue

        if current_subsection is not None and line.strip():
            current_subsection["text"] = f"{current_subsection['text']} {line.strip()}".strip()

    return subsections


def _extract_references(text: str) -> List[str]:
    references = [match.group(1).upper() for match in REFERENCE_PATTERN.finditer(text)]
    deduped: List[str] = []
    seen = set()
    for reference in references:
        if reference in seen:
            continue
        seen.add(reference)
        deduped.append(reference)
    return deduped
