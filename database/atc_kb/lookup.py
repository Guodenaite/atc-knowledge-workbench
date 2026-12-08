"""Interpret short references using only the names in the chosen snapshot."""

import re
import unicodedata

from .contracts import Document, normalize


NUMERAL = r"(?:[0-9]+|[零〇一二两三四五六七八九十百千]+)"
ARTICLE = re.compile(rf"第\s*(?P<number>{NUMERAL})\s*条(?:\s*之\s*(?P<suffix>{NUMERAL}))?")
ARTICLE_AT_END = re.compile(ARTICLE.pattern + r"$")
DIGITS = "零一二三四五六七八九"


def article_number(value: str) -> str:
    if value.isascii():
        digits = value.lstrip("0") or "0"
        if len(digits) > 4:
            return digits
        parts = []
        for offset, (digit, unit) in enumerate(zip(digits, ("千", "百", "十", "")[-len(digits):])):
            if digit == "0":
                continue
            if offset and digits[offset - 1] == "0":
                parts.append("零")
            parts.append(DIGITS[int(digit)] + unit)
        value = "".join(parts) or "零"
    else:
        value = value.replace("〇", "零").replace("两", "二")
    return value.removeprefix("一") if value.startswith("一十") else value


def article_label(match: re.Match[str]) -> str:
    label = f"第{article_number(match['number'])}条"
    if match['suffix'] is not None:
        label += f"之{article_number(match['suffix'])}"
    return label


def normalize_article(label: str) -> str:
    label = normalize(label)
    match = ARTICLE.fullmatch(label)
    return article_label(match) if match else label


def name_key(label: str) -> str:
    name = normalize(label)
    if name.startswith("《") and name.endswith("》"):
        name = name[1:-1].strip()
    return name


def named_documents(label: str, documents: tuple[Document, ...]) -> tuple[Document, ...]:
    exact = tuple(document for document in documents if document.document_id == label)
    if exact:
        return exact
    key = name_key(label)
    return tuple(
        document for document in documents
        if any(name_key(name) == key for name in (document.title, *document.aliases))
    )


def interpret_query(
    query: str, documents: tuple[Document, ...],
) -> tuple[str | None, str | None, tuple[Document, ...] | None]:
    """Return the article label or keywords, plus any explicit document scope."""
    text = unicodedata.normalize("NFKC", query).strip()
    article = ARTICLE_AT_END.search(text)
    if article:
        prefix = text[:article.start()].rstrip().removesuffix(":").rstrip()
        return article_label(article), None, named_documents(prefix, documents) if prefix else None

    # Longer names take precedence when a title or alias itself contains spaces.
    for separator in reversed(list(re.finditer(r"[\s:]+", text))):
        if separator.end() == len(text):
            continue
        matched = named_documents(text[:separator.start()], documents)
        if matched:
            return None, text[separator.end():], matched
    return None, query, None
