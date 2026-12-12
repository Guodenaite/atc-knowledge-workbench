import json
import unittest
from unittest.mock import Mock

from contracts import (
    ChatRequest, DraftAnswer, Evidence, EvidenceBatch, Hit, HitMatch, ModelMenu, ModelReply, Relation, SearchResult, Snapshot,
)
from upstream import ServiceError
from workflow import (
    RetrievedQuestion, answer_item, choose_followup, keyword_query, lookup_question, query_parts, question_query,
    read_drafts, retrieve, workflow,
)


SNAPSHOT = Snapshot(snapshot_id="test-snapshot", content_sha256="a" * 64)
RELATED = "民航法第31条的关联条款有什么规定"


def evidence(clause: str) -> Evidence:
    return Evidence(
        evidence_id=f"E{clause}", clause_id=clause, article_no=f"第{clause[1:]}条", original_text="测试原文",
        document={"title": "测试法规"},
        version={"version_id": "TEST-2025", "version_label": "测试版本", "source_url": "https://example.test/rules"},
        locator={"paragraph": "测试段落"},
    )


LEAD, TARGET = evidence("C31"), evidence("C34")
LINK = Relation(
    from_clause_id=LEAD.clause_id, to_clause_id=TARGET.clause_id, relation_type="主题关联",
    evidence_ids=[LEAD.evidence_id, TARGET.evidence_id], review_status="confirmed",
)


class WorkflowTest(unittest.TestCase):
    def test_single_sft_cited_text_preserves_verified_citations(self) -> None:
        item = RetrievedQuestion("法规怎么规定？", "法规", {LEAD.evidence_id: LEAD})
        reply = ModelReply(actual_model="qwen3-14b-atc-sft", call_id="test", latency_ms=0,
                           content=f"1. 法规怎么规定\n条款正文。\n\n证据编号：{LEAD.evidence_id}")
        draft = read_drafts(reply, {1}, single_question=item)[1]
        self.assertEqual(answer_item(item, draft, False), ("supported", "条款正文。", [LEAD.evidence_id]))

        for content in (reply.content.replace(LEAD.evidence_id, "UNKNOWN"),
                        reply.content.replace("法规怎么规定", "另一道题"),
                        reply.content.replace("1.", "2.")):
            with self.subTest(content=content), self.assertRaises(ServiceError):
                read_drafts(reply.model_copy(update={"content": content}), {1}, single_question=item)
        with self.assertRaises(ServiceError):
            read_drafts(reply, {1, 2})
        with self.assertRaises(ServiceError):
            read_drafts(reply.model_copy(update={"actual_model": "qwen3-14b"}), {1}, single_question=item)

    def test_rewrites_public_natural_language_question(self) -> None:
        self.assertEqual(
            keyword_query("请查阅空管规则，指出哪条正文提到区域管制服务？"),
            "空管规则 区域管制服务",
        )
        self.assertEqual(keyword_query("第31条？"), "第31条")
        self.assertEqual(
            keyword_query("我想查一下空管规则中区域管制服务的定义"),
            "空管规则 区域管制服务",
        )
        self.assertEqual(
            query_parts("请查询2022年修正版空管规则第６条"),
            ("空管规则", "第6条", "2022"),
        )

    def test_recognizes_target_article_in_context(self) -> None:
        self.assertEqual(keyword_query("手写记录只留了第３１条。这条是哪份文件里的？"), "第31条")
        self.assertEqual(
            keyword_query("材料里引用了空管规则的第三十一条，请帮我定位原文。"),
            "空管规则 第三十一条",
        )
        self.assertEqual(keyword_query("笔记里提到第十二条 之 一，想核对出处。"), "第十二条之一")
        self.assertNotEqual(keyword_query("以第31条为背景，区域管制服务是什么？"), "第31条")
        self.assertNotEqual(keyword_query("请比较第31条与第34条"), "第31条")

    def test_long_question_keeps_named_scope_and_emits_bounded_terms(self) -> None:
        query, document, year = question_query("我想弄清空管规则里的机场、进近和区域管制服务分别如何划分")
        self.assertEqual(document, "空管规则")
        self.assertTrue(query.startswith("空管规则 "))
        self.assertIn("区域管制服务", query.split())
        self.assertIsNone(year)
        self.assertLessEqual(len(keyword_query("很长的检索词" * 100).split()), 24)

    def test_protects_domain_terms_embedded_in_phrases(self) -> None:
        duty = keyword_query("民航法对管制员值勤与酒精影响的规定是什么？")
        self.assertEqual(set(duty.split()), {"民航法", "管制员", "值勤", "酒精"})
        self.assertIn("应急预案", keyword_query("空管规则要求管制单位如何建立应急预案？").split())
        self.assertEqual(keyword_query("空中交通服务包括哪几类？"), "空中交通服务 包括")

    def test_keeps_airspace_terms_and_contextual_effective_date_scope(self) -> None:
        self.assertEqual(keyword_query("空管规则怎样划设空域，需要考虑哪些因素？").split()[:3],
                         ["空管规则", "划设", "空域"])
        query, document, year = question_query("会议纪要提到2025 年修订的民航法，哪一天开始施行？")
        self.assertEqual((document, year), ("民航法", "2025"))
        self.assertIn("施行", query.split())
        _, _, compared_year = question_query("请比较2010年修订的民航法与2025年修订的民航法的施行日期")
        self.assertIsNone(compared_year)

    def test_factor_match_is_weak_only_without_informative_words(self) -> None:
        kb = Mock()
        for terms, weak in ((["因素"], True), (["因素", "空域"], False)):
            with self.subTest(terms=terms):
                kb.search.return_value = SearchResult(hits=[Hit(evidence=LEAD, match=HitMatch(text_terms=terms))])
                item = lookup_question(kb, SNAPSHOT, "空管规则下的航路设计因素", "空管规则 航路设计 因素")
                self.assertEqual(item.weak_matches, weak)
                request = ChatRequest(question=item.question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                                      enable_followup=True)
                decision = choose_followup({"request": request, "retrieved": [item], "drafts": {}})
                self.assertEqual(decision["events"][0]["reason"], "weak_initial_lookup" if weak else "no_distinct_query")

    def test_short_retry_keeps_meaningful_words_and_does_not_split_protected_term(self) -> None:
        for question, first, target in (
            ("民航法 零散表述应急准备义务", "民航法 应急准备 零散表述", "民航法 应急"),
            ("民航法 区域管制服务", "民航法 区域管制服务", None),
        ):
            with self.subTest(question=question):
                item = RetrievedQuestion(question, first, {}, document_id="MHL", version_id="MHL-2025")
                request = ChatRequest(question=question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                                      enable_followup=True)
                plan = choose_followup({"request": request, "retrieved": [item], "drafts": {}})["followup"]
                self.assertEqual(plan.target if plan else None, target)

    def test_generic_matches_retry_without_changing_scope_and_do_not_support_answer(self) -> None:
        kb = Mock()
        kb.search.return_value = SearchResult(hits=[
            Hit(evidence=LEAD, match=HitMatch(text_terms=["规定"])),
        ])
        question = "空管规则 规定 预案协调机制"
        item = lookup_question(kb, SNAPSHOT, question, question, document_id="KGZ", version_id="KGZ-2022")
        self.assertTrue(item.weak_matches)
        draft = DraftAnswer(index=1, text="只有泛词上下文", evidence_ids=[LEAD.evidence_id])
        self.assertEqual(answer_item(item, draft, False)[0], "insufficient")
        request = ChatRequest(question=question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                              enable_followup=True)
        result = choose_followup({"request": request, "retrieved": [item], "drafts": {1: draft}})
        self.assertEqual(result["followup"].action, "search")
        self.assertTrue(result["followup"].target.startswith("空管规则 "))
        self.assertEqual(result["events"][0]["reason"], "weak_initial_lookup")

    def test_exact_article_hits_with_empty_match_metadata_are_not_weak(self) -> None:
        kb = Mock()
        kb.search.return_value = SearchResult(hits=[Hit(evidence=LEAD, match=HitMatch())])
        item = lookup_question(kb, SNAPSHOT, "民航法第31条", "民航法 第31条")
        self.assertFalse(item.weak_matches)

    def test_weak_followup_keeps_first_evidence_and_strong_followup_can_reuse_id(self) -> None:
        weak_hit = Hit(evidence=LEAD, match=HitMatch(text_terms=["规定"]))
        strong_hit = Hit(evidence=LEAD, match=HitMatch(text_terms=["预案"]))
        for first, second in ((strong_hit, weak_hit), (weak_hit, strong_hit)):
            with self.subTest(first=first.match.text_terms):
                kb = Mock()
                kb.get_snapshot.return_value = SNAPSHOT
                kb.search.side_effect = [SearchResult(hits=[hit]) for hit in (first, second)]
                kb.get_evidence_batch.return_value = EvidenceBatch(items=[LEAD], missing_ids=[])
                kb.model_menu.return_value = ModelMenu(models=[
                    {"id": "fixture", "label": "Structured fixture", "kind": "local", "status": "available"},
                ])
                kb.chat.side_effect = [
                    ModelReply(actual_model="fixture", call_id="test", latency_ms=1,
                               content=json.dumps({"answers": [answer]}, ensure_ascii=False))
                    for answer in (
                        {"index": 1, "text": "需核对", "evidence_ids": [], "followup_query": "空管规则 应急预案"},
                        {"index": 1, "text": "测试支持结论", "evidence_ids": [LEAD.evidence_id]},
                    )
                ]
                request = ChatRequest(question="空管规则 规定 预案协调机制", selected_model="fixture",
                                      snapshot_id=SNAPSHOT.snapshot_id, enable_followup=True)
                state = workflow.invoke({"request": request, "upstreams": kb})
                item, = state["retrieved"]
                self.assertEqual(list(item.candidates), [LEAD.evidence_id])
                self.assertFalse(item.weak_matches)
                self.assertEqual(state["session"]["followup_count"], 1)
                recovered = first is weak_hit
                self.assertEqual(kb.chat.call_count, 2 if recovered else 1)
                self.assertEqual(state["session"]["answers"][0]["status"], "supported" if recovered else "insufficient")

    def test_missing_user_input_keeps_valid_reference_without_answering(self) -> None:
        item = RetrievedQuestion("缺条件的题", "测试", {LEAD.evidence_id: LEAD})
        draft = DraftAnswer(
            index=1, text="可供参考的条文", needs_input="请补充具体条件。",
            evidence_ids=[LEAD.evidence_id, TARGET.evidence_id],
        )
        self.assertEqual(answer_item(item, draft, False), ("needs_input", "请补充具体条件。", [LEAD.evidence_id]))
        request = ChatRequest(question=item.question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                              enable_followup=True)
        self.assertIsNone(choose_followup({"request": request, "retrieved": [item], "drafts": {1: draft}})["followup"])

    def test_first_pass_with_complete_relation_is_supported_in_both_modes(self) -> None:
        draft = DraftAnswer(index=1, text="目标条文的测试结论", evidence_ids=[TARGET.evidence_id])
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                kb = Mock()
                kb.get_snapshot.return_value = SNAPSHOT
                kb.search.return_value = SearchResult(hits=[Hit(evidence=LEAD), Hit(evidence=TARGET)])
                kb.get_evidence_batch.return_value = EvidenceBatch(items=[LEAD, TARGET], missing_ids=[])
                kb.relations.return_value = [LINK]
                request = ChatRequest(question=RELATED, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                                      enable_followup=enabled)
                state = {"request": request, "upstreams": kb, "drafts": {1: draft}}
                state.update(retrieve(state))
                item, = state["retrieved"]
                self.assertEqual(answer_item(item, draft, False), ("supported", draft.text, [TARGET.evidence_id]))
                self.assertIsNone(choose_followup(state)["followup"])
                kb.search.assert_called_once()
                kb.relations.assert_called_once_with(SNAPSHOT, LEAD.clause_id)

    def test_first_pass_requires_proof_of_the_requested_relation(self) -> None:
        item = RetrievedQuestion(RELATED, "民航法 第31条", {LEAD.evidence_id: LEAD, TARGET.evidence_id: TARGET})
        draft = DraftAnswer(index=1, text="测试结论", evidence_ids=[TARGET.evidence_id])
        self.assertEqual(answer_item(item, draft, False)[0], "insufficient")
        request = ChatRequest(question=item.question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                              enable_followup=True)
        self.assertEqual(
            choose_followup({"request": request, "retrieved": [item], "drafts": {1: draft}})["followup"].action,
            "relation",
        )

    def test_model_asking_for_official_text_does_not_block_evidence_lookup(self) -> None:
        item = RetrievedQuestion(RELATED, "民航法 第31条", {LEAD.evidence_id: LEAD})
        draft = DraftAnswer(index=1, text="已查到基础条款", needs_input="请补充可定位的官方原文后再查证。",
                            evidence_ids=[LEAD.evidence_id])
        request = ChatRequest(question=item.question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                              enable_followup=True)
        self.assertEqual(answer_item(item, draft, False)[0], "insufficient")
        self.assertEqual(
            choose_followup({"request": request, "retrieved": [item], "drafts": {1: draft}})["followup"].action,
            "relation",
        )
        user_gap = draft.model_copy(update={"needs_input": "请补充机型和对应的官方原文。"})
        self.assertEqual(answer_item(item, user_gap, False)[0], "needs_input")

    def test_empty_scoped_topic_retries_even_without_a_model_rewrite(self) -> None:
        item = RetrievedQuestion("空管规则 区域管制服务概念", "空管规则 区域管制服务概念", {}, document_id="KGZ")
        request = ChatRequest(question=item.question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                              enable_followup=True)
        state = {"request": request, "retrieved": [item], "drafts": {}}
        result = choose_followup(state)
        plan = result["followup"]
        self.assertIsNotNone(plan)
        self.assertEqual(plan.action, "search")
        self.assertTrue(plan.target.startswith("空管规则 "))
        self.assertNotEqual(plan.target, item.query)
        self.assertEqual(result["events"][0]["reason"], "empty_initial_lookup")
        draft = DraftAnswer(
            index=1, text="还缺原文", evidence_ids=[], followup_query="区域管制服务定义 正文",
        )
        with_model = choose_followup({**state, "drafts": {1: draft}})
        self.assertEqual(with_model["followup"], plan)
        state["request"] = request.model_copy(update={"enable_followup": False})
        self.assertIsNone(choose_followup(state)["followup"])

    def test_empty_exact_reference_and_out_of_domain_question_do_not_broaden(self) -> None:
        for question, expected in (("民航法第999条", "exact_article_unmatched"), ("火星红色土豆", "no_distinct_query")):
            with self.subTest(question=question):
                item = RetrievedQuestion(question, keyword_query(question), {})
                request = ChatRequest(question=question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                                      enable_followup=True)
                result = choose_followup({"request": request, "retrieved": [item], "drafts": {}})
                self.assertIsNone(result["followup"])
                self.assertEqual(result["events"][0]["reason"], expected)

    def test_regulatory_topic_can_retry_without_a_named_document(self) -> None:
        question = "条款中的设备检查交接要求是什么？"
        item = RetrievedQuestion(question, keyword_query(question), {})
        request = ChatRequest(question=question, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                              enable_followup=True)
        result = choose_followup({"request": request, "retrieved": [item], "drafts": {}})
        self.assertEqual(result["followup"].action, "search")
        self.assertNotIn("条款", result["followup"].target)
        self.assertEqual(result["events"][0]["reason"], "empty_initial_lookup")

    def test_known_related_clause_takes_budget_over_empty_topic(self) -> None:
        topic = RetrievedQuestion("空管规则 区域管制服务概念", "空管规则 区域管制服务概念", {})
        related = RetrievedQuestion(RELATED, "民航法 第31条", {LEAD.evidence_id: LEAD})
        request = ChatRequest(question=RELATED, selected_model="test", snapshot_id=SNAPSHOT.snapshot_id,
                              enable_followup=True)
        result = choose_followup({"request": request, "retrieved": [topic, related], "drafts": {}})
        self.assertEqual(result["followup"].index, 2)
        self.assertEqual([event["decision"] for event in result["events"]], ["budget_exhausted", "selected"])

    def test_explicit_missing_version_does_not_search_another_version(self) -> None:
        kb = Mock()
        kb.get_snapshot.return_value = SNAPSHOT
        kb.versions.return_value = [LEAD.version]
        request = ChatRequest(question="民航法2020年修订版第31条", selected_model="test",
                              snapshot_id=SNAPSHOT.snapshot_id, enable_followup=True)
        result = retrieve({"request": request, "upstreams": kb})
        item, = result["retrieved"]
        self.assertEqual(answer_item(item, None, False)[0], "insufficient")
        kb.search.assert_not_called()

    def test_structured_model_session_keeps_the_other_subquestions_result(self) -> None:
        upstreams = Mock()
        upstreams.get_snapshot.return_value = SNAPSHOT
        upstreams.search.side_effect = [
            SearchResult(hits=[Hit(evidence=LEAD)]), SearchResult(hits=[Hit(evidence=TARGET)]),
        ]
        upstreams.get_evidence_batch.return_value = EvidenceBatch(items=[LEAD, TARGET], missing_ids=[])
        upstreams.model_menu.return_value = ModelMenu(models=[
            {"id": "structured-fixture", "label": "Simulated structured model", "kind": "local", "status": "available"},
        ])
        upstreams.chat.return_value = ModelReply(
            actual_model="structured-fixture", call_id="test", latency_ms=1,
            content=json.dumps({"answers": [
                {"index": 1, "text": "第一项测试结论", "evidence_ids": [LEAD.evidence_id]},
                {"index": 2, "text": "第二项有参考证据", "evidence_ids": [TARGET.evidence_id],
                 "needs_input": "请补充适用条件。"},
            ]}, ensure_ascii=False),
        )
        request = ChatRequest(
            question="第一问？第二问？", selected_model="structured-fixture",
            snapshot_id=SNAPSHOT.snapshot_id, enable_followup=True,
        )
        session = workflow.invoke({"request": request, "upstreams": upstreams})["session"]
        self.assertEqual([answer["status"] for answer in session["answers"]], ["supported", "needs_input"])
        self.assertEqual([answer["evidence_ids"] for answer in session["answers"]], [[LEAD.evidence_id], [TARGET.evidence_id]])
        self.assertEqual(session["followup_count"], 0)
