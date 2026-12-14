"""Regression cases for content ownership, live readback, and reader-facing copy."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from check_delivery_content import check


def fixture():
    manifest = {
        "version": 1, "audience": ["业务", "产品", "技术"],
        "scope_roots": ["board"], "product_roots": ["phone"],
        "sections": [
            {"key": "plan", "container_id": "plan-frame", "title_id": "h1", "parent": None, "level": 0},
            {"key": "flows", "container_id": "flows-frame", "title_id": "h2", "parent": "plan", "level": 1}],
        "items": [
            {"key": "h1", "node_id": "h1", "section": "plan", "role": "heading", "style_role": "chapter", "text": "设计方案"},
            {"key": "h2", "node_id": "h2", "section": "flows", "role": "heading", "style_role": "section", "text": "【场景流程】"},
            {"key": "rule", "node_id": "rule", "section": "flows", "role": "behavior", "style_role": "note", "text": "用户确认后提交；取消操作保留原输入。", "meaning_key": "cancel-retains-input", "reader_question": "取消是否丢失已填信息？", "trigger": "取消操作", "outcome": "保留原输入", "unseen_detail": "静态按钮不能表达数据保留行为", "source": "已确认交互"}]
    }
    snapshot = {"scope_roots": ["board"], "product_roots": ["phone"], "errors": [],
                "sections": [{"key": s["key"], "parent": s["parent"]} for s in manifest["sections"]],
                "texts": [{"node_id": i["node_id"], "section": i["section"], "text": i["text"], "style": {"size": 36 if i["role"] == "behavior" else 72}} for i in manifest["items"]]}
    return manifest, snapshot


class DeliveryContentTests(unittest.TestCase):
    def codes(self, m, s=None, stage="final"):
        return {x["code"] for x in check(m, s, stage)}

    def test_valid_rule_is_not_rejected_for_user_confirmation_language(self):
        m, s = fixture()
        self.assertEqual(check(m, s, "final"), [])
        self.assertEqual(check(m, stage="draft"), [])

    def test_ambiguous_business_copy_can_be_reviewed_without_rewriting_it(self):
        m, s = fixture()
        item = m["items"][-1]
        item["text"] = "按用户确认的收款账户付款。"
        codes = self.codes(m, stage="draft")
        self.assertNotIn("process_copy", codes)
        self.assertIn("review:possible_process_copy", codes)
        item["review_dispositions"] = {"review:possible_process_copy": "此处用户是产品使用者，确认的是收款账户，描述付款规则而非设计修改过程。"}
        s["texts"][-1]["text"] = item["text"]
        self.assertEqual(check(m, s, "final"), [])

    def test_review_reason_cannot_bypass_definite_process_copy(self):
        m, _ = fixture()
        item = m["items"][-1]
        item["text"] = "已同步原稿。"
        item["review_dispositions"] = {"process_copy": "希望保留这句话作为说明，填写足够长的理由也不能绕过。"}
        self.assertIn("process_copy", self.codes(m, stage="draft"))

    def test_verbatim_request_is_item_scoped_and_requires_exact_text(self):
        m, s = fixture()
        item = m["items"][-1]
        item["text"] = "本轮修改已同步。"
        item["verbatim_request"] = {"source": "本轮用户消息要求逐字保留该句", "text": item["text"]}
        s["texts"][-1]["text"] = item["text"]
        self.assertEqual(check(m, s, "final"), [])
        item["text"] += "额外说明。"
        self.assertIn("verbatim_request", self.codes(m, stage="draft"))
        self.assertIn("process_copy", self.codes(m, stage="draft"))

    def test_verbatim_does_not_skip_readback_or_coverage(self):
        m, s = fixture()
        item = m["items"][-1]
        item["verbatim_request"] = {"source": "用户指定原文", "text": item["text"]}
        s["texts"][-1]["text"] = "被改写的内容"
        self.assertIn("stale_text", self.codes(m, s))
        s["texts"].append({"node_id": "outside", "text": "已同步原稿。", "style": {"size": 20}})
        self.assertIn("unreviewed_text", self.codes(m, s))

    def test_process_copy_is_blocked_even_with_filled_review_fields(self):
        m, _ = fixture()
        m["items"][-1]["text"] = "按用户要求修改地点，已同步原稿。"
        self.assertIn("process_copy", self.codes(m, stage="draft"))

    def test_previous_strategy_failure_is_flagged(self):
        m, _ = fixture()
        item = m["items"][-1]
        item.update(role="strategy", text="先完整展示四条正常报案路径，再单列按条件补问、确认与修改。", decision="展示路径", why="便于阅读")
        self.assertIn("review:layout_as_strategy", self.codes(m, stage="draft"))

    def test_same_meaning_in_different_words_has_one_owner(self):
        m, _ = fixture()
        duplicate = copy.deepcopy(m["items"][-1])
        duplicate.update(key="other", node_id="other", text="取消不会清空已填写内容。")
        m["items"].append(duplicate)
        self.assertIn("duplicate_meaning", self.codes(m, stage="draft"))
        duplicate.update(repeat_of="rule", repeat_reason="在取消弹窗旁保留一句提示，供无法看到前文的读者理解数据去向。")
        self.assertNotIn("duplicate_meaning", self.codes(m, stage="draft"))

    def test_rendered_parent_must_match_requested_hierarchy(self):
        m, s = fixture()
        s["sections"][1]["parent"] = None
        self.assertIn("rendered_hierarchy", self.codes(m, s))

    def test_cycle_and_missing_parent_do_not_pass(self):
        m, s = fixture()
        m["sections"][0]["parent"] = "flows"
        self.assertIn("hierarchy_cycle", self.codes(m, s))
        m["sections"][0]["parent"] = "missing"
        self.assertIn("hierarchy_parent", self.codes(m, s))

    def test_snapshot_must_cover_every_visible_external_text(self):
        m, s = fixture()
        s["texts"].append({"node_id": "forgotten", "text": "漏审说明", "section": "flows", "style": {"size": 32}})
        self.assertIn("unreviewed_text", self.codes(m, s))
        s["texts"] = s["texts"][1:]
        self.assertIn("missing_text", self.codes(m, s))

    def test_stale_text_and_wrong_owner_are_found(self):
        m, s = fixture()
        s["texts"][-1].update(text="旧文案", section="plan")
        self.assertTrue({"stale_text", "rendered_owner"}.issubset(self.codes(m, s)))

    def test_same_role_cannot_hide_different_actual_styles(self):
        m, s = fixture()
        duplicate = dict(m["items"][1], key="h3", node_id="h3", text="另一流程")
        m["items"].append(duplicate)
        s["texts"].append({"node_id": "h3", "section": "flows", "text": "另一流程", "style": {"size": 100}})
        self.assertIn("inconsistent_style", self.codes(m, s))

    def test_rule_without_nonvisual_reason_is_not_admitted(self):
        m, _ = fixture()
        del m["items"][-1]["unseen_detail"]
        self.assertIn("content_admission", self.codes(m, stage="draft"))

    def test_deduplicated_style_catalog_is_resolved_and_missing_styles_fail(self):
        m, s = fixture()
        s["styles"] = {"note": s["texts"][-1]["style"]}
        s["texts"][-1]["style"] = "note"
        self.assertEqual(check(m, s, "final"), [])
        del s["styles"]["note"]
        self.assertIn("snapshot_style", self.codes(m, s))

    def test_final_requires_actual_snapshot_and_matching_scope(self):
        m, s = fixture()
        self.assertIn("snapshot_required", self.codes(m))
        s["product_roots"] = ["entire-board"]
        self.assertIn("snapshot_scope", self.codes(m, s))

    def test_cli_returns_failure_for_old_strategy_and_success_for_valid_readback(self):
        m, s = fixture()
        script = Path(__file__).with_name("check_delivery_content.py")
        with tempfile.TemporaryDirectory() as temp:
            mp, sp = Path(temp) / "manifest.json", Path(temp) / "snapshot.json"
            mp.write_text(json.dumps(m), encoding="utf-8")
            sp.write_text(json.dumps(s), encoding="utf-8")
            result = subprocess.run([sys.executable, str(script), str(mp), "--stage", "final", "--snapshot", str(sp)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)
            m["items"][-1]["text"] = "本轮修改已同步。"
            mp.write_text(json.dumps(m), encoding="utf-8")
            result = subprocess.run([sys.executable, str(script), str(mp), "--stage", "draft"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
