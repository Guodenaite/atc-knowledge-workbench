"""Rank the searchable fields before retrieving complete evidence records."""

from dataclasses import dataclass
from functools import cache
from heapq import nsmallest
from operator import itemgetter
from typing import Iterator

from .contracts import Document, Evidence, Match, Synonym, normalize


@dataclass(frozen=True, slots=True)
class SearchCandidate:
    evidence_id: str
    article_no: str
    original_text: str
    document: Document
    version_id: str
    version_label: str | None
    applies_to: str | None
    conditions: str | None
    exceptions: str | None
    evidence: Evidence | None = None

    @classmethod
    def from_evidence(cls, evidence: Evidence) -> "SearchCandidate":
        return cls(
            evidence_id=evidence.evidence_id, article_no=evidence.article_no, original_text=evidence.original_text,
            document=evidence.document, version_id=evidence.version.version_id, version_label=evidence.version.version_label,
            applies_to=evidence.applies_to, conditions=evidence.conditions, exceptions=evidence.exceptions,
            evidence=evidence,
        )


def rank_candidates(
    candidates: tuple[SearchCandidate, ...], terms: tuple[str, ...], structured: bool,
    synonyms: dict[str, list[str]], top_k: int,
) -> tuple[tuple[SearchCandidate, Match], ...]:
    normalize_metadata = cache(normalize)

    def match(candidate: SearchCandidate) -> Match:
        body = normalize(f"{candidate.article_no}\n{candidate.original_text}")
        text_terms = tuple(term for term in terms if term in body)
        if not structured:
            return Match(text_terms=text_terms, metadata_terms=(), synonyms=())

        metadata = "\n".join(normalize_metadata(value) for value in (
            candidate.document.title, *candidate.document.aliases, candidate.version_label,
            candidate.applies_to, candidate.conditions, candidate.exceptions,
        ) if value)
        metadata_terms = tuple(term for term in terms if term in metadata)
        expansions = tuple(
            Synonym(term=term, expansion=expansion)
            for term in terms for expansion in synonyms.get(term, [])
            if expansion in body or expansion in metadata
        )
        return Match(text_terms=text_terms, metadata_terms=metadata_terms, synonyms=expansions)

    def scored() -> Iterator[tuple[tuple[int, int, str], SearchCandidate, Match]]:
        if not terms:
            empty = Match(text_terms=(), metadata_terms=(), synonyms=())
            for candidate in candidates:
                yield (0, 0, candidate.evidence_id), candidate, empty
            return

        for candidate in candidates:
            found = match(candidate)
            covered = set(found.text_terms) | set(found.metadata_terms) | {synonym.term for synonym in found.synonyms}
            if covered:
                rank_key = (-len(covered), -len(found.text_terms), candidate.evidence_id)
                yield rank_key, candidate, found

    if top_k < len(candidates):
        ranked = nsmallest(top_k, scored(), key=itemgetter(0))
    else:
        ranked = sorted(scored(), key=itemgetter(0))
    return tuple((candidate, found) for _, candidate, found in ranked)
