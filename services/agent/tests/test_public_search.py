import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import httpx

from app import app
from public_search import SEARCH_URL


ENDPOINT = "/v1/agent/public-search"
TITLE = "民用航空测试规章"
SOURCE_URL = "https://xxgk.mot.gov.cn/gz/202604/t20260410_111.html"


def html(content: str) -> BeautifulSoup:
    return BeautifulSoup(content, "html.parser")


def search_page(url: str = SOURCE_URL) -> BeautifulSoup:
    return html(f'<div class="rules-list"><p class="shenglueone11"><a href="{url}">{TITLE}</a></p></div>')


def source_page(title: str = TITLE) -> BeautifulSoup:
    return html(f"""
    <meta name="PubDate" content="2026-04-10 09:36">
    <div class="rule-content"><div class="content">
      <p class="tit_bt">{title}</p><p class="tit_tz">版本测试文本</p>
      <div class="text">
        <p>第一条 第一条测试段落</p>
        <p><span>第二条</span> 第二条测试段落</p><p>第二条续段</p>
        <p>第二条之一 单独的附加条款</p>
        <p>第三条 第三条测试段落</p>
      </div>
    </div></div>
    """)


class PublicSearchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    @patch("public_search.fetch_html")
    def test_reads_the_requested_article_from_the_official_page(self, fetch) -> None:
        fetch.side_effect = [search_page(), source_page()]
        response = self.client.post(ENDPOINT, json={"query": TITLE, "article_number": 2})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["source"], "public_web")
        self.assertEqual(result["status"], "found")
        entry, = result["results"]
        self.assertEqual(entry["url"], SOURCE_URL)
        self.assertEqual(entry["status"], "excerpt")
        self.assertEqual(entry["article_label"], "第二条")
        self.assertEqual(entry["excerpt"], "第二条 第二条测试段落\n第二条续段")
        self.assertEqual(entry["published_on"], "2026-04-10")
        self.assertEqual(entry["version_note"], "版本测试文本")
        self.assertEqual(fetch.call_args_list[0].args[1], SEARCH_URL)
        self.assertEqual(fetch.call_args_list[1].args[1], SOURCE_URL)

    @patch("public_search.fetch_html")
    def test_keeps_official_link_if_the_article_is_absent(self, fetch) -> None:
        fetch.side_effect = [search_page(), source_page()]
        body = self.client.post(ENDPOINT, json={"query": TITLE, "article_number": 99}).json()
        entry, = body["results"]
        self.assertEqual(body["status"], "links_only")
        self.assertEqual(entry["url"], SOURCE_URL)
        self.assertIsNone(entry["excerpt"])

    @patch("public_search.fetch_html")
    def test_searches_topic_in_the_body_and_preserves_article_suffix(self, fetch) -> None:
        cases = (
            ({"topic_terms": ["第三条测试段落"]}, "第三条"),
            ({"article_number": 2, "article_suffix": 1}, "第二条之一"),
            ({"topic_terms": ["无关测试词"]}, None),
        )
        for params, target in cases:
            with self.subTest(params=params):
                fetch.side_effect = [search_page(), source_page()]
                body = self.client.post(ENDPOINT, json={"query": TITLE, **params}).json()
                self.assertEqual(body["results"][0]["article_label"], target)

    @patch("public_search.fetch_html")
    def test_does_not_open_links_outside_the_official_document_site(self, fetch) -> None:
        fetch.return_value = search_page("https://example.org/gz/202604/t20260410_111.html")
        body = self.client.post(ENDPOINT, json={"query": TITLE}).json()
        self.assertEqual(body["status"], "no_match")
        self.assertEqual(fetch.call_count, 1)

    @patch("public_search.fetch_html")
    def test_reports_no_matches_from_the_portal(self, fetch) -> None:
        fetch.return_value = html('<div class="rules-list">很抱歉，没有查询到内容。</div>')
        body = self.client.post(ENDPOINT, json={"query": TITLE}).json()
        self.assertEqual(body["status"], "no_match")
        self.assertEqual(body["results"], [])

    @patch("public_search.fetch_html", side_effect=httpx.ReadTimeout("fixture"))
    def test_reports_search_timeout_separately_from_no_match(self, _) -> None:
        response = self.client.post(ENDPOINT, json={"query": TITLE})
        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.json()["error"]["code"], "public_search_timeout")

    @patch("public_search.fetch_html")
    def test_keeps_the_link_when_the_document_times_out(self, fetch) -> None:
        fetch.side_effect = [search_page(), httpx.ReadTimeout("fixture")]
        body = self.client.post(ENDPOINT, json={"query": TITLE}).json()
        entry, = body["results"]
        self.assertEqual(body["status"], "links_only")
        self.assertEqual(entry["url"], SOURCE_URL)
        self.assertEqual(entry["status"], "official_link")

    @patch("public_search.fetch_html")
    def test_cannot_attribute_an_excerpt_to_a_different_document(self, fetch) -> None:
        fetch.side_effect = [search_page(), source_page("另一份民用航空规章")]
        body = self.client.post(ENDPOINT, json={"query": TITLE}).json()
        self.assertEqual(body["status"], "links_only")
        self.assertIsNone(body["results"][0]["excerpt"])

    @patch("public_search.fetch_html")
    def test_rejects_invalid_fields_before_network_use(self, fetch) -> None:
        response = self.client.post(ENDPOINT, json={"query": TITLE, "article_number": "2"})
        self.assertEqual(response.status_code, 422)
        fetch.assert_not_called()
