from datetime import datetime, timezone
import json
import os
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app import app
from contracts import EvidenceBatch, Hit, ModelMenu, ModelReply, SearchResult
from public_search import PublicSearchResult, PublicSource
from test_workflow import LEAD, SNAPSHOT
from upstream import ServiceError


TITLE = "民用航空空中交通管制员执照管理规则"
URL = "https://xxgk.mot.gov.cn/gz/202604/t20260410_4203400.html"
QUESTION = f"《{TITLE}》第二条原文是什么？"
EXPLANATION = f"《{TITLE}》第二条覆盖哪些管理环节？"
LOCAL_QUESTION = "空管规则第31条？"
QUOTE = "本规则适用于民用航空空中交通管制员执照的管理。"


def result(kind: str = "excerpt", *, note: str = "交通运输部令2026年第9号公布") -> PublicSearchResult:
    has_excerpt = kind != "official_link"
    return PublicSearchResult(
        query=TITLE, article_number=2, fetched_at=datetime.now(timezone.utc),
        status="found" if has_excerpt else "links_only",
        results=[PublicSource(title=TITLE, url=URL, status="excerpt" if has_excerpt else "official_link", version_note=note,
                              article_label="第二条" if has_excerpt else None, excerpt=QUOTE if has_excerpt else None,
                              excerpt_truncated=kind == "truncated")],
    )


class AutomaticPublicSearchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.kb = Mock()
        self.kb.get_snapshot.return_value = SNAPSHOT
        self.kb.search.side_effect = lambda snapshot, query, **scope: (
            SearchResult(hits=[Hit(evidence=LEAD)]) if query.startswith("空管规则 第31条") else SearchResult(hits=[])
        )
        self.kb.versions.return_value = []
        self.kb.get_evidence_batch.return_value = EvidenceBatch(items=[LEAD], missing_ids=[])
        self.kb.model_menu.return_value = ModelMenu(models=[
            {"id": "fixture", "label": "Structured fixture", "kind": "local", "status": "available"},
        ])
        self.kb.request_counts = {key: 0 for key in (
            "kb_requests", "lookup_requests", "search_requests", "gateway_requests", "model_calls",
        )}
        self.accept_quote = True
        self.kb.chat.side_effect = self.reply
        self.return_value = result()
        for patcher in (
            patch("app.Upstreams", return_value=self.kb),
            patch.dict(os.environ, {"ATC_AUTO_WEB_SEARCH": "1"}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def reply(self, model, messages) -> ModelReply:
        questions = json.loads(messages[-1]["content"])["questions"]
        answers = []
        for question in questions:
            records = question["evidence"]
            answer = {"index": question["index"], "text": "仍缺本题的原文条款。", "evidence_ids": []}
            if records:
                record = records[0]
                answer.update(text="根据本轮条文作答。", evidence_ids=[record["evidence_id"]])
                if record.get("source") == "public_web":
                    answer["text"] = record["original_text"]
                    answer["public_quote"] = QUOTE if self.accept_quote else "这一段并不出现在官方条文中。"
            answers.append(answer)
        return ModelReply(actual_model=model, call_id="fixture", content=json.dumps({"answers": answers}), latency_ms=1)

    def ask(self, question: str = QUESTION, followup: bool = False) -> dict:
        response = self.client.post("/v1/agent/chat", json={
            "question": question, "snapshot_id": SNAPSHOT.snapshot_id, "selected_model": "fixture",
            "enable_followup": followup,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    @patch("workflow.search_public_sources")
    def test_one_normal_chat_returns_both_local_and_public_answers(self, search) -> None:
        search.return_value = self.return_value
        state = self.ask(LOCAL_QUESTION + EXPLANATION)
        search.assert_called_once()
        self.assertEqual(search.call_args.args[0].article_number, 2)
        local, web = state["answers"]
        self.assertEqual(local["evidence_ids"], [LEAD.evidence_id])
        self.assertEqual(web["status"], "supported")
        self.assertIn(QUOTE, web["text"])
        self.assertEqual(web["public_search"]["status"], "used")
        self.assertEqual(web["public_search"]["answer_mode"], "model")
        entry, = (record for record in state["evidence"] if record["evidence_id"] in web["evidence_ids"])
        self.assertEqual((entry["source"], entry["version"]["source_url"]), ("public_web", URL))
        self.assertTrue(entry["fetched_at"])
        self.assertEqual(self.kb.get_evidence_batch.call_args.args[1], [LEAD.evidence_id])
        self.assertEqual(self.kb.chat.call_count, 2)
        first_call = json.loads(self.kb.chat.call_args_list[0].args[1][-1]["content"])
        self.assertEqual([item["question"] for item in first_call["questions"]], [LOCAL_QUESTION.rstrip("？")])
        self.assertFalse(any(entry["evidence_id"] in edge["evidence_ids"] for edge in state["graph"]["edges"]))
        self.assertEqual(state["followup_count"], 0)

    @patch("workflow.search_public_sources")
    def test_mixed_question_preserves_answer_indices_in_either_order(self, search) -> None:
        search.return_value = self.return_value
        web, local = self.ask(EXPLANATION + LOCAL_QUESTION)["answers"]
        self.assertEqual(web["public_search"]["status"], "used")
        self.assertEqual(local["evidence_ids"], [LEAD.evidence_id])

    @patch("workflow.search_public_sources")
    def test_exact_article_request_returns_the_verified_quote_directly(self, search) -> None:
        search.return_value = self.return_value
        answer, = self.ask()["answers"]
        self.assertEqual(answer["status"], "supported")
        self.assertEqual(answer["public_search"]["answer_mode"], "official_quote")
        self.assertIn(QUOTE, answer["text"])
        self.kb.chat.assert_called_once()

    @patch("workflow.search_public_sources")
    def test_stays_local_for_well_supported_missing_input_out_of_scope_and_disabled(self, search) -> None:
        for question, status in (
            (LOCAL_QUESTION, "supported"), ("这个机场是运输机场还是通用机场？", "needs_input"),
            ("《图书馆借阅规则》第二条是什么？", "insufficient"),
        ):
            self.assertEqual(self.ask(question)["answers"][0]["status"], status)
        with patch.dict(os.environ, {"ATC_AUTO_WEB_SEARCH": "0"}):
            self.assertNotIn("public_search", self.ask()["answers"][0])
        search.assert_not_called()

    @patch("workflow.search_public_sources")
    def test_given_topic_can_search_with_one_budget_and_without_sending_the_full_question(self, search) -> None:
        search.return_value = self.return_value
        state = self.ask("管制员执照适用哪些业务？" + QUESTION)
        search.assert_called_once()
        sent = search.call_args.args[0]
        self.assertEqual(sent.query, TITLE)
        self.assertEqual(sent.topic_terms, ["适用"])
        self.assertEqual(state["answers"][0]["status"], "supported")
        self.assertEqual(state["answers"][1]["status"], "insufficient")

    @patch("workflow.search_public_sources")
    def test_keeps_other_answer_on_timeout(self, search) -> None:
        search.side_effect = ServiceError(504, "public_search_timeout", "timeout")
        state = self.ask(LOCAL_QUESTION + QUESTION, followup=True)
        self.assertEqual(state["answers"][0]["status"], "supported")
        self.assertEqual(state["answers"][1]["status"], "insufficient")
        self.assertEqual(state["answers"][1]["public_search"]["status"], "timeout")

    @patch("workflow.search_public_sources")
    def test_links_truncation_version_mismatch_and_false_quote_do_not_become_answers(self, search) -> None:
        cases = (
            (QUESTION, result("official_link"), "links_only"),
            (QUESTION, result("truncated"), "links_only"),
            ("2024年版" + QUESTION, result(), "links_only"),
            (EXPLANATION, result(), "answer_unverified"),
        )
        self.accept_quote = False
        for question, provider_response, expected in cases:
            with self.subTest(expected=expected, question=question):
                search.return_value = provider_response
                answer, = self.ask(question)["answers"]
                self.assertEqual(answer["status"], "insufficient")
                self.assertEqual(answer["public_search"]["status"], expected)
                self.assertFalse(answer["evidence_ids"])
                self.assertIn(URL, answer["text"])
