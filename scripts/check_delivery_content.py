"""Read-only checks for planned and rendered delivery-shell copy. Stdlib only."""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROLES = {"heading", "label", "meta", "context", "strategy", "rationale", "behavior"}
EXPLANATORY = {"strategy", "rationale", "behavior"}
PROCESS_REVIEW = re.compile(
    r"按(?:照)?(?:你|用户|本轮).{0,12}(?:要求|确认|修改)|"
    r"(?:本轮|这次)(?:修改|更新|调整)|已(?:同步|修复|完成验收)|"
    r"(?:待|尚未)(?:验收|补画|同步)|不写未经确认|"
    r"(?:Figma|图层|节点)\s*(?:ID|编号|[:：])\s*\d+[:：-]\d+|"
    r"(?:Codex|Agent).{0,8}(?:生成|执行|修改|检查)"
)
PROCESS = re.compile(
    r"(?:Codex|Agent).{0,8}(?:生成|执行|修改|检查)|"
    r"(?:Figma|图层|节点)\s*(?:ID|编号|[:：])\s*\d+[:：-]\d+|"
    r"(?:已同步|已修复|已更新).{0,8}(?:原稿|画板|设计稿|Figma)|"
    r"(?:本轮|这次)(?:修改|更新|调整)(?:已|完成|[:：])|"
    r"已完成验收|(?:待|尚未)(?:验收|补画)|不写未经确认"
)
LAYOUT = re.compile(r"(?:先|再|单独).{0,12}(?:展示|单列|摆放).{0,18}(?:路径|分支|页面)|(?:第一|第二|最后)排")
META_INTRO = re.compile(r"集中在此|单独展示|本节(?:包含|展示|介绍)|以下(?:展示|列出)|共\s*\d+\s*(?:屏|页)")


def normalize(value):
    return re.sub(r"[\s，。；、：,.;:]+", "", value).casefold()


def check(manifest, snapshot=None, stage="draft"):
    findings = []

    def add(code, key, message):
        findings.append({"code": code, "key": key, "message": message})

    if not isinstance(manifest, dict):
        return [{"code": "schema", "key": "manifest", "message": "清单必须为对象"}]
    if manifest.get("version") != 1:
        add("schema", "version", "需要 version: 1")
    if not isinstance(manifest.get("audience"), list) or not manifest["audience"]:
        add("schema", "audience", "写明交付读者")
    if not isinstance(manifest.get("scope_roots"), list) or not manifest["scope_roots"]:
        add("schema", "scope_roots", "需要实际检查范围")
    if not isinstance(manifest.get("product_roots", []), list):
        add("schema", "product_roots", "产品排除范围必须为数组")
    sections = manifest.get("sections", [])
    items = manifest.get("items", [])
    if not isinstance(sections, list) or not isinstance(items, list):
        add("schema", "manifest", "sections 和 items 必须为数组")
        return findings
    if not items:
        add("empty_scope", "items", "检查范围没有登记文字")

    section_map = {}
    container_ids = set()
    for section in sections:
        if not isinstance(section, dict):
            add("schema", "sections", "章节必须为对象")
            continue
        key = section.get("key")
        if not isinstance(key, str) or not key or key in section_map:
            add("section_key", str(key), "章节 key 必须唯一且非空")
            continue
        section_map[key] = section
        if not isinstance(section.get("level"), int) or section["level"] < 0:
            add("hierarchy_level", key, "level 必须为非负整数")
        if stage == "final":
            for field in ("container_id", "title_id"):
                if not section.get(field):
                    add("binding", key, "最终章节缺少 " + field)
            cid = section.get("container_id")
            if cid and cid in container_ids:
                add("binding", key, "不同章节不能绑定同一容器")
            container_ids.add(cid)
    for key, section in section_map.items():
        parent = section.get("parent")
        if parent is not None:
            if parent not in section_map:
                add("hierarchy_parent", key, "父章节不存在")
            elif isinstance(section.get("level"), int) and isinstance(section_map[parent].get("level"), int):
                if section["level"] != section_map[parent]["level"] + 1:
                    add("hierarchy_level", key, "子章节须比父章节低一级")
        seen = {key}
        while parent in section_map:
            if parent in seen:
                add("hierarchy_cycle", key, "章节存在循环")
                break
            seen.add(parent)
            parent = section_map[parent].get("parent")

    item_map, node_ids, meanings, exact = {}, {}, defaultdict(list), defaultdict(list)
    for item in items:
        if not isinstance(item, dict):
            add("schema", "items", "文字项必须为对象")
            continue
        key = item.get("key")
        if not isinstance(key, str) or not key or key in item_map:
            add("item_key", str(key), "文字 key 必须唯一且非空")
            continue
        item_map[key] = item
        role, text = item.get("role"), item.get("text")
        if role not in ROLES:
            add("role", key, "未分类的文字职责")
        if not isinstance(text, str) or not text.strip():
            add("empty_text", key, "文字内容为空")
            continue
        if item.get("section") is not None and item["section"] not in section_map:
            add("item_section", key, "文字所属章节不存在")
        if not item.get("style_role"):
            add("style_role", key, "需要共用的语义样式角色")
        nid = item.get("node_id")
        if stage == "final" and not nid:
            add("binding", key, "最终文字缺少 node_id")
        if nid:
            if nid in node_ids:
                add("binding", key, "多个文字项绑定同一节点")
            node_ids[nid] = item
        required = []
        if role in EXPLANATORY:
            required += ["meaning_key", "reader_question", "source"]
            meanings[item.get("meaning_key")].append(item)
            exact[normalize(text)].append(item)
        if role in {"strategy", "rationale"}:
            required += ["decision", "why"]
        if role == "behavior":
            required += ["trigger", "outcome", "unseen_detail"]
        if role == "context":
            required += ["source"]
        for field in required:
            if not isinstance(item.get(field), str) or not item[field].strip():
                add("content_admission", key, "缺少实际审查信息：" + field)
        verbatim = item.get("verbatim_request")
        preserve_verbatim = False
        if verbatim is not None:
            preserve_verbatim = (isinstance(verbatim, dict)
                                 and isinstance(verbatim.get("source"), str)
                                 and bool(verbatim["source"].strip())
                                 and verbatim.get("text") == text)
            if not preserve_verbatim:
                add("verbatim_request", key, "原文保留须记录用户明确要求的来源及与本项完全一致的原文")
        reviews = []
        if not preserve_verbatim and PROCESS.search(text):
            add("process_copy", key, "交付文字含明确的修改/执行过程；普通复核理由不能放行")
        elif not preserve_verbatim and PROCESS_REVIEW.search(text):
            reviews.append(("review:possible_process_copy", "关键词可能是业务规则或修改过程，需结合来源复核"))
        if not preserve_verbatim and role in {"strategy", "rationale"} and LAYOUT.search(text):
            reviews.append(("review:layout_as_strategy", "疑似以画板编排代替设计判断"))
        if not preserve_verbatim and role in EXPLANATORY and META_INTRO.search(text):
            reviews.append(("review:directory_intro", "疑似复述目录或可见内容"))
        dispositions = item.get("review_dispositions", {})
        if not isinstance(dispositions, dict):
            add("schema", key, "review_dispositions 必须为对象")
            dispositions = {}
        for code, message in reviews:
            reason = dispositions.get(code)
            if not isinstance(reason, str) or len(reason.strip()) < 12:
                add(code, key, message + "；删除或记录具体保留依据")

    def justified_repeat(item, group):
        original = item_map.get(item.get("repeat_of"))
        return (original in group and original is not item and not original.get("repeat_of")
                and isinstance(item.get("repeat_reason"), str) and len(item["repeat_reason"].strip()) >= 12)

    for mapping, code in ((meanings, "duplicate_meaning"), (exact, "duplicate_text")):
        for value, group in mapping.items():
            if not value or len(group) < 2:
                continue
            if sum(not justified_repeat(item, group) for item in group) > 1:
                add(code, ",".join(item["key"] for item in group), "同一信息有多个主要说明位置")

    if stage == "final":
        if not isinstance(snapshot, dict):
            add("snapshot_required", "snapshot", "最终检查需要从实际产物读取的快照")
            return findings
        if snapshot.get("errors"):
            for error in snapshot["errors"]:
                add("snapshot_read", "snapshot", str(error))
        for field in ("scope_roots", "product_roots"):
            if set(snapshot.get(field, [])) != set(manifest.get(field, [])):
                add("snapshot_scope", field, "快照范围与清单不同")
        actual_sections = {s.get("key"): s for s in snapshot.get("sections", [])}
        for key, expected in section_map.items():
            actual = actual_sections.get(key)
            if not actual or actual.get("parent") != expected.get("parent"):
                add("rendered_hierarchy", key, "实际章节父级与内容树不一致")
        seen_nodes, style_sets = set(), defaultdict(set)
        for actual in snapshot.get("texts", []):
            nid = actual.get("node_id")
            if nid in seen_nodes:
                add("snapshot_duplicate", str(nid), "快照重复读取同一节点")
            seen_nodes.add(nid)
            expected = node_ids.get(nid)
            if expected is None:
                add("unreviewed_text", str(nid), "实际产物存在未登记的页外文字")
                continue
            if actual.get("text") != expected.get("text"):
                add("stale_text", expected["key"], "清单与实际文字不一致")
            if actual.get("section") != expected.get("section"):
                add("rendered_owner", expected["key"], "实际文字归属与清单不一致")
            actual_style = actual.get("style")
            if isinstance(actual_style, str):
                actual_style = snapshot.get("styles", {}).get(actual_style)
            if not actual_style:
                add("snapshot_style", expected["key"], "缺少实际文字样式")
            style_sets[expected.get("style_role")].add(json.dumps(actual_style, sort_keys=True, ensure_ascii=False))
        for nid, expected in node_ids.items():
            if nid not in seen_nodes:
                add("missing_text", expected["key"], "清单文字未出现在实际范围内")
        for role, values in style_sets.items():
            if len(values) > 1:
                add("inconsistent_style", str(role), "同一语义角色存在多套实际样式")
        for key, section in section_map.items():
            title = node_ids.get(section.get("title_id"))
            if not title or title.get("role") != "heading" or title.get("section") != key:
                add("section_title", key, "章节标题必须绑定本章节的 heading")
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--stage", choices=["draft", "final"], required=True)
    parser.add_argument("--snapshot", type=Path)
    args = parser.parse_args()
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8")) if args.snapshot else None
        findings = check(manifest, snapshot, args.stage)
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps({"ok": not findings, "stage": args.stage, "findings": findings}, ensure_ascii=False, indent=2))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
