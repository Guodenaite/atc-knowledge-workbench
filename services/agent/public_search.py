"""Title search and scoped excerpts from the transport ministry's rules portal."""

import asyncio
from datetime import date, datetime, timezone
import re
from typing import Annotated, Iterator, Literal
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from upstream import ServiceError


SEARCH_URL = "https://hy.mot.gov.cn/was5/web/search"
PORTAL_URL = "https://xxgk.mot.gov.cn/2020/gz/"
EXCERPT_LIMIT = 1800
PAGE_LIMIT = 2_000_000
SEARCH_DEADLINE = 8.0
ARTICLE_PAGE = re.compile(r"/(?:2020/)?gz/[0-9]{6}/t[0-9]{8}_[0-9]+\.html")
ARTICLE_LABEL = re.compile(r"^第([零〇一二三四五六七八九十百两]+|[0-9]{1,3})条(之[一二三四五六七八九十0-9]+)?(?=\s|$)")
SECTION_LABEL = re.compile(r"^第[零〇一二三四五六七八九十百0-9]+[章节编篇](?=\s|$)|^附件(?:[:：]|$)")
CHINESE_DIGITS = {digit: value for value, digit in enumerate("零一二三四五六七八九")}
CHINESE_DIGITS.update({"〇": 0, "两": 2})


class PublicSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    article_number: Annotated[int, Field(strict=True, ge=1, le=999)] | None = None
    article_suffix: Annotated[int, Field(strict=True, ge=1, le=99)] | None = None
    topic_terms: Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=24)]],
                           Field(max_length=6)] = Field(default_factory=list)
    limit: Annotated[int, Field(strict=True, ge=1, le=3)] = 2

    @model_validator(mode="after")
    def validate_scope(self) -> "PublicSearchRequest":
        if self.article_suffix is not None and self.article_number is None:
            raise ValueError("article_suffix requires article_number")
        return self


class PublicSource(BaseModel):
    title: str
    url: str
    status: Literal["excerpt", "official_link"] = "official_link"
    published_on: date | None = None
    version_note: str | None = None
    article_label: str | None = None
    excerpt: str | None = None
    excerpt_truncated: bool = False


class PublicSearchResult(BaseModel):
    source: Literal["public_web"] = "public_web"
    catalogue_url: str = PORTAL_URL
    query: str
    article_number: int | None
    article_suffix: int | None = None
    fetched_at: datetime
    status: Literal["found", "links_only", "no_match"]
    results: list[PublicSource]


async def fetch_html(client: httpx.AsyncClient, url: str, *, params: dict[str, str] | None = None) -> BeautifulSoup:
    async with client.stream("GET", url, params=params) as response:
        response.raise_for_status()
        if "text/html" not in response.headers.get("content-type", "").lower():
            raise ValueError("Expected HTML from the official portal")
        body = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
            body.extend(chunk)
            if len(body) > PAGE_LIMIT:
                raise ValueError("Official page exceeds size limit")
    return BeautifulSoup(bytes(body), "html.parser", from_encoding=response.encoding)


def official_article_url(href: str) -> str | None:
    try:
        url = urlsplit(urljoin(PORTAL_URL, href))
    except ValueError:
        return None
    if (
        url.scheme == "https" and url.netloc == "xxgk.mot.gov.cn"
        and ARTICLE_PAGE.fullmatch(url.path) and not url.query and not url.fragment
    ):
        return url.geturl()
    return None


def title_key(value: str) -> str:
    return re.sub(r"[\W_]+", "", value).casefold()


def search_titles(page: BeautifulSoup, request: PublicSearchRequest) -> list[PublicSource]:
    entries = page.select_one(".rules-list")
    if entries is None:
        raise ValueError("Official search results cannot be read")
    links = entries.select("p.shenglueone11 a[href]")
    if not links and "没有查询到内容" not in entries.get_text(strip=True):
        raise ValueError("Official search results cannot be read")
    terms = [term for word in request.query.split() if (term := title_key(word))]
    if not terms:
        return []
    results: dict[str, PublicSource] = {}
    for link in links:
        url = official_article_url(link["href"])
        title = link.get_text(strip=True)
        normalized = title_key(title)
        if url and all(term in normalized for term in terms):
            results.setdefault(url, PublicSource(title=title, url=url))
        if len(results) == request.limit:
            break
    return list(results.values())


def article_number(value: str) -> int:
    if value.isdecimal():
        return int(value)
    total = 0
    digit = 0
    for char in value:
        if char in ("十", "百"):
            total += (digit or 1) * (10 if char == "十" else 100)
            digit = 0
        else:
            digit = CHINESE_DIGITS[char]
    return total + digit


def articles(page: BeautifulSoup) -> Iterator[tuple[str, str, int, int | None]]:
    body = page.select_one(".rule-content .content .text")
    if body is None:
        return
    marker = None
    paragraphs: list[str] = []
    for paragraph in body.find_all("p"):
        text = paragraph.get_text(" ", strip=True)
        next_marker = ARTICLE_LABEL.match(text)
        boundary = next_marker or "cnt_chapter" in paragraph.get("class", []) or SECTION_LABEL.match(text)
        if boundary:
            if marker and "\n".join(paragraphs).strip() != marker[0].strip():
                yield marker[0], "\n".join(paragraphs), article_number(marker[1]), (
                    article_number(marker[2][1:]) if marker[2] else None
                )
            marker = next_marker
            paragraphs = [text] if marker else []
        elif marker and text:
            paragraphs.append(text)
    if marker and "\n".join(paragraphs).strip() != marker[0].strip():
        yield marker[0], "\n".join(paragraphs), article_number(marker[1]), (
            article_number(marker[2][1:]) if marker[2] else None
        )


def extract_article(page: BeautifulSoup, request: PublicSearchRequest) -> tuple[str | None, str | None]:
    records = articles(page)
    if request.article_number is not None:
        for label, excerpt, number, suffix in records:
            if (number, suffix) == (request.article_number, request.article_suffix):
                return label, excerpt
        return None, None
    if request.topic_terms:
        terms = {term for word in request.topic_terms if (term := title_key(word))}
        ranked = ((sum(term in title_key(excerpt[len(label):]) for term in terms), label, excerpt)
                  for label, excerpt, _, _ in records)
        score, label, excerpt = max(ranked, key=lambda row: row[0], default=(0, None, None))
        return (label, excerpt) if score else (None, None)
    return next(((label, excerpt) for label, excerpt, _, _ in records), (None, None))


async def verify_source(client: httpx.AsyncClient, source: PublicSource, request: PublicSearchRequest) -> PublicSource:
    try:
        page = await fetch_html(client, source.url)
    except (ValueError, httpx.HTTPError):
        return source
    title = page.select_one(".rule-content .tit_bt")
    if title is None or title_key(title.get_text(strip=True)) != title_key(source.title):
        return source
    note = page.select_one(".rule-content .tit_tz")
    version_note = note.get_text(" ", strip=True) if note else ""
    published = page.select_one('meta[name="PubDate"]')
    date_text = str(published.get("content", ""))[:10] if published else ""
    try:
        published_on = date.fromisoformat(date_text)
    except ValueError:
        published_on = None
    label, excerpt = extract_article(page, request)
    return PublicSource(
        title=source.title,
        url=source.url,
        status="excerpt" if excerpt else "official_link",
        published_on=published_on,
        version_note=version_note or None,
        article_label=label,
        excerpt=excerpt[:EXCERPT_LIMIT] if excerpt else None,
        excerpt_truncated=bool(excerpt and len(excerpt) > EXCERPT_LIMIT),
    )


async def collect_public_sources(request: PublicSearchRequest) -> PublicSearchResult:
    params = {"channelid": "243771", "searchscope": "title", "orderby": "RELEVANCE", "searchword": request.query}
    async with httpx.AsyncClient(timeout=httpx.Timeout(5, connect=3), trust_env=False, follow_redirects=False) as client:
        try:
            candidates = search_titles(await fetch_html(client, SEARCH_URL, params=params), request)
        except httpx.TimeoutException as error:
            raise ServiceError(504, "public_search_timeout", "官方规章检索超时，请稍后再试。") from error
        except (ValueError, httpx.HTTPError) as error:
            raise ServiceError(502, "public_search_unavailable", "暂时无法读取官方规章检索结果。") from error
        results = await asyncio.gather(*(verify_source(client, source, request) for source in candidates))
    status = "no_match"
    if results:
        status = "found" if any(item.excerpt for item in results) else "links_only"
    return PublicSearchResult(
        query=request.query,
        article_number=request.article_number,
        article_suffix=request.article_suffix,
        fetched_at=datetime.now(timezone.utc),
        status=status,
        results=results,
    )


def search_public_sources(request: PublicSearchRequest) -> PublicSearchResult:
    async def bounded_search() -> PublicSearchResult:
        return await asyncio.wait_for(collect_public_sources(request), timeout=SEARCH_DEADLINE)

    try:
        return asyncio.run(bounded_search())
    except TimeoutError as error:
        raise ServiceError(504, "public_search_timeout", "官方规章查证超时。") from error
