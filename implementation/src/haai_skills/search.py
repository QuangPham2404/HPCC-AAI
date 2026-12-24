"""Deterministic keyword search over published skill metadata (SKILLS-DESIGN
§8.1).

Discovery returns only concise published metadata — never full instructions —
and search is a bounded, predictable filter over that metadata: the skill
name, its description and its optional category/scope. The query is split
into lowercase word tokens; each token that matches a metadata token exactly
counts fully, a token that a longer metadata token starts with counts half
(no stemming, no semantics), and a query whose normalized text appears
verbatim in the metadata receives a small phrase bonus. Scores lie in [0, 1]
relative to the number of query tokens, results are ordered by score and then
name, and a query that matches nothing returns an explicit empty result
rather than an arbitrary skill. No vector store, embedding model or LLM is
involved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .config import Config
from .errors import InvalidRequestError
from .retrieval import PublishedSkill, list_published

_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and are as at be by for from how i in is it of on or that the this to use using when with "
    "me my we our you your do does did can could should would please help need want".split()
)
_MIN_TOKEN = 2
_PREFIX_MIN = 4


def tokenize(text: str) -> list[str]:
    return [token for token in _TOKEN.findall(text.lower()) if len(token) >= _MIN_TOKEN and token not in _STOPWORDS]


@dataclass(frozen=True)
class SearchMatch:
    name: str
    description: str
    revision: str
    score: float
    matched: tuple[str, ...]
    category: str | None = None
    scope: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "revision": self.revision,
            "score": round(self.score, 3),
            "matched": list(self.matched),
        }
        for key in ("category", "scope"):
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        return data


@dataclass(frozen=True)
class SearchResult:
    query: str
    matches: list[SearchMatch] = field(default_factory=list)
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "matches": [match.to_dict() for match in self.matches],
            "truncated": self.truncated,
        }


def _metadata_text(skill: PublishedSkill) -> str:
    parts = [skill.name.replace("-", " "), skill.description, skill.category or "", skill.scope or ""]
    return " ".join(parts)


def score_skill(skill: PublishedSkill, query_tokens: list[str], normalized_query: str) -> tuple[float, tuple[str, ...]]:
    text = _metadata_text(skill)
    tokens = tokenize(text)
    matched: list[str] = []
    weight = 0.0
    for token in query_tokens:
        if token in tokens:
            weight += 1.0
            matched.append(token)
        elif len(token) >= _PREFIX_MIN and any(candidate.startswith(token) for candidate in tokens):
            weight += 0.5
            matched.append(token)
    if not query_tokens or weight == 0.0:
        return 0.0, ()
    score = weight / len(query_tokens)
    if normalized_query and normalized_query in text.lower():
        score = min(1.0, score + 0.25)
    return score, tuple(dict.fromkeys(matched))


def search_published(config: Config, query: str) -> SearchResult:
    """Search the active published skills; bounded by
    ``limits.max_search_results`` and validated against
    ``limits.max_query_chars``."""

    if not isinstance(query, str) or not query.strip():
        raise InvalidRequestError("query must be a non-empty string")
    if len(query) > config.max_query_chars:
        raise InvalidRequestError(f"query exceeds {config.max_query_chars} characters")
    tokens = tokenize(query)
    if not tokens:
        raise InvalidRequestError("query contains no searchable words")
    normalized_query = " ".join(tokens)
    scored: list[tuple[float, str, tuple[str, ...], PublishedSkill]] = []
    for skill in list_published(config):
        score, matched = score_skill(skill, tokens, normalized_query)
        if score > 0.0:
            scored.append((score, skill.name, matched, skill))
    scored.sort(key=lambda item: (-item[0], item[1]))
    limited = scored[: config.max_search_results]
    return SearchResult(
        query=query,
        matches=[
            SearchMatch(
                name=skill.name,
                description=skill.description,
                revision=skill.revision,
                score=score,
                matched=matched,
                category=skill.category,
                scope=skill.scope,
            )
            for score, _, matched, skill in limited
        ],
        truncated=len(scored) > len(limited),
    )
