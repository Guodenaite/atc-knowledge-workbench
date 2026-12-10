"""Adapt checked official articles to session evidence without importing them into the KB."""

from hashlib import sha256
import re

from contracts import Evidence
from public_search import PublicSearchResult, PublicSource, official_article_url, title_key


EDITION = re.compile(
    r"(?P<date>(?:19|20)\d{2})\s*年(?:\d{1,2}\s*月(?:\d{1,2}\s*[日号])?)?\s*(?:修订|修正|修改|公布|发布|版)"
    r"|令\s*(?P<decree>(?:19|20)\d{2})\s*年\s*第"
)


def edition_year(source: PublicSource) -> str | None:
    years = [match["date"] or match["decree"] for match in EDITION.finditer(source.version_note or "")]
    return max(years, default=None)


def public_evidence(result: PublicSearchResult, title: str | None, year: str | None) -> dict[str, Evidence]:
    candidates = [
        source for source in result.results
        if official_article_url(source.url) and (not title or title_key(source.title) == title_key(title))
        and (not year or edition_year(source) == year)
    ]
    if len({source.url for source in candidates}) != 1:
        return {}
    source = candidates[0]
    if not source.article_label or not source.excerpt or source.excerpt_truncated:
        return {}
    version_hash = sha256(source.url.encode("utf-8")).hexdigest()[:16]
    citation_hash = sha256(f"{source.url}\n{source.article_label}\n{source.excerpt}".encode("utf-8")).hexdigest()[:20]
    key = f"WEB-{citation_hash}"
    label = "联网官方原文"
    if source.version_note:
        label += f" · {source.version_note}"
    return {key: Evidence(
        evidence_id=key,
        clause_id=key,
        article_no=source.article_label,
        original_text=source.excerpt,
        document={"title": source.title},
        version={"version_id": f"WEB-{version_hash}", "version_label": label, "source_url": source.url},
        locator={"paragraph": source.article_label},
        source="public_web",
        fetched_at=result.fetched_at.isoformat(),
        published_on=source.published_on.isoformat() if source.published_on else None,
    )}
