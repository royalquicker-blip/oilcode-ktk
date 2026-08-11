from __future__ import annotations

import json
import re
from dataclasses import dataclass
from importlib.resources import files

from oilcode.domain import AIEvidenceLink, KnowledgeDocument, Scenario

TOKEN_RE = re.compile(r"[a-zA-Zа-яА-ЯёЁ0-9-]{3,}")


@dataclass(frozen=True)
class KnowledgeChunk:
    source_id: str
    title: str
    text: str
    approved: bool = True


def _tokens(text: str) -> set[str]:
    return {item.lower() for item in TOKEN_RE.findall(text)}


def load_approved_knowledge(
    scenarios: list[Scenario] | tuple[Scenario, ...],
    documents: list[KnowledgeDocument] | None = None,
) -> list[KnowledgeChunk]:
    payload = json.loads(
        files("oilcode").joinpath("data/knowledge.json").read_text(encoding="utf-8")
    )
    chunks = [KnowledgeChunk(**item) for item in payload if item.get("approved")]
    chunks.extend(
        KnowledgeChunk(
            source_id=item.source_id,
            title=item.title,
            text=item.text,
        )
        for item in documents or []
        if item.approved
    )
    for scenario in scenarios:
        procedure = " ".join(
            f"{item.action}: {item.rationale}" for item in scenario.expected_actions
        )
        chunks.append(
            KnowledgeChunk(
                source_id=f"scenario:{scenario.id}",
                title=scenario.title,
                text=(
                    f"{scenario.description} Утверждённый источник: {scenario.source_ref}. "
                    f"Ожидаемая учебная последовательность: {procedure}"
                ),
            )
        )
    return chunks


def retrieve_knowledge(
    question: str,
    scenarios: list[Scenario] | tuple[Scenario, ...],
    scenario_id: str | None = None,
    limit: int = 6,
    documents: list[KnowledgeDocument] | None = None,
) -> list[AIEvidenceLink]:
    query = _tokens(question)
    ranked: list[tuple[float, KnowledgeChunk]] = []
    for chunk in load_approved_knowledge(scenarios, documents):
        document = _tokens(f"{chunk.title} {chunk.text}")
        overlap = len(query.intersection(document))
        score = overlap / max(len(query), 1)
        if scenario_id and chunk.source_id == f"scenario:{scenario_id}":
            score += 1.0
        if score > 0:
            ranked.append((score, chunk))
    ranked.sort(key=lambda item: (-item[0], item[1].source_id))
    selected = ranked[:limit]
    if not selected:
        selected = [
            (0.0, chunk)
            for chunk in load_approved_knowledge(scenarios, documents)
            if chunk.source_id == "kb:scope"
        ][:1]
    return [AIEvidenceLink(source_id=chunk.source_id, fact=chunk.text) for _, chunk in selected]
