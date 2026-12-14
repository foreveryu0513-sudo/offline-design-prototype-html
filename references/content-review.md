# 交付文字的内容准入

## 决定写什么

先按业务、产品、技术和汇报读者会问的问题审文案。不要从聊天记录逐条提取“修改要求”填满画板，也不要先写满标题和说明再缩字。

| 文字职责 | 可以写 | 应删或移出 |
| --- | --- | --- |
| 标题、页名 | 标明所属章节、场景、页面或状态 | 在标题里夹带修改指令、长操作说明；为每个标题配一段目录复述 |
| 背景 | 已确认的业务目标、需要解决的问题 | 未经证实的用户研究、收益和效果 |
| 设计策略、理由 | 具体采用什么做法，以及为什么这个做法有必要 | 先展示哪些页面、再单列哪些分支；没有设计判断的流程目录 |
| 必要规则 | 图中无法判断的适用条件、提交边界、取消/恢复结果、分支去向 | 点击什么后出现图中已清楚展示的结果；把同一条规则在简介、页旁和总结中各写一次 |
| 身份信息 | 已确认的作者、日期、版本 | 自动补造定稿状态、上线状态或日期 |

对每段策略/理由问：**具体设计动作是什么，什么问题使这个动作有必要？** 对每条规则问：**读者只看图会误解或无法确定哪件事？** 答不出来就删除。不要补一句空泛收益来为原句找理由。

例如，“先完整展示四条路径，再单列异常分支”是画板安排；“已有信息优先带入，只补问缺失的必填内容，减少重复填写”解释了设计取舍。示例仅说明判断方法，不是所有项目的固定文案。

内容树从本轮要求及实际结构得到，不固定套七层目录或某一项目的三个章节。用户确认的标题层级、括号形式与命名优先。只有真实子分组才降级；同语义角色共用样式。

## 内部清单

清单只覆盖本次受影响范围。冻结历史原件不参加当前外壳的措辞或样式归一，另以版本哈希和可访问性检查保真；共用导航和本轮新增文字仍须登记。所有范围内的页外可见文字都要登记；产品页面本体通过准确的 `product_roots` 排除，不能把不想检查的交付说明排除。清单不能成为新的交付材料。

```json
{
  "version": 1,
  "audience": ["业务", "产品", "技术"],
  "scope_roots": ["board-or-section-id"],
  "product_roots": ["actual-product-frame-id"],
  "sections": [
    {"key":"plan", "container_id":"plan-frame", "title_id":"plan-title", "parent":null, "level":0},
    {"key":"flows", "container_id":"flows-frame", "title_id":"flows-title", "parent":"plan", "level":1}
  ],
  "items": [
    {"key":"plan-title", "node_id":"plan-title", "section":"plan", "role":"heading", "style_role":"chapter", "text":"设计方案"},
    {"key":"flows-title", "node_id":"flows-title", "section":"flows", "role":"heading", "style_role":"section", "text":"【场景流程】"},
    {"key":"recovery-rule", "node_id":"note-id", "section":"flows", "role":"behavior", "style_role":"note", "text":"取消操作后保留原输入。", "meaning_key":"cancel-preserves-input", "reader_question":"取消是否清空已经填写的内容？", "trigger":"取消操作", "outcome":"保留原输入", "unseen_detail":"静态取消按钮不表达数据是否保留", "source":"本轮已确认交互"}
  ]
}
```

`role` 仅使用 `heading`、`label`、`meta`、`context`、`strategy`、`rationale`、`behavior`。策略和理由补充 `decision`、`why`；背景、策略、理由和规则均写 `source`。策略、理由和规则使用 `meaning_key` 标记主要信息，并写真实的 `reader_question`。确需重复时填 `repeat_of`（原项 key）及具体 `repeat_reason`，不能写“保持一致”等空话。

`style_role` 对应已选模板的语义文字角色，不把每个节点各命名为一种样式来逃避检查。新增层级须由内容树或本轮明确要求支持。

草稿阶段允许新节点尚无 `node_id`、`container_id`、`title_id`。最终阶段必须补齐实际绑定。最终快照必须从最终产物读取，不能手填成与清单一致。

## 运行

```bash
python3 scripts/check_delivery_content.py manifest.json --stage draft
python3 scripts/check_delivery_content.py manifest.json --stage final --snapshot snapshot.json
```

Figma：读取 `scripts/export_figma_delivery.js`，通过 `figma-use` 执行；在工具代码内先声明从本地清单读取的 `manifest`，再追加该脚本。导出器只读取节点，按真实祖先关系计算章节归属，返回所有未被产品根节点排除的可见文字及实际样式。按工具要求加载 skill、建立文件会话，并将返回 JSON 保存为快照。

HTML：从最终页面 DOM 读取同等结构的 `sections` 和 `texts`，用稳定元素标识绑定节点，`style` 使用 computed 字体、字号、字重、行高、颜色、字距及对齐值。不能只读源 CSS；本工具不替代浏览器检查。

检查器会拦截：层级循环/越级、最终归属偏离清单、文字遗漏或未登记、清单与产物文字不一致、同语义样式不一致、同义键重复、明显的修改过程及编排文案。它也会要求策略和规则具备必要的审查信息，但**不证明这些信息正确**。对业务依据、语义重复、理由是否牵强以及说明是否确有必要，Codex 仍须逐条审查。

关键词有歧义时返回 `review:possible_process_copy`（例如“按用户确认的收款账户付款”），不能仅因出现“用户确认”认定为执行过程。Codex 根据实际业务来源判断；无需用户再次确认正常设计判断。

只有关键词存在歧义的 `review:*` 项可记录解释后放行：在对应 item 的 `review_dispositions` 中以检查代码为键写具体理由。确定的过程泄漏、实际结构错误和覆盖缺项不可用此方式跳过。程序不会修改或删除画板文字，也不会替用户批准设计。

用户明确要求原文照录时，仅在对应 item 填 `verbatim_request: {"source":"本轮要求原样保留的具体消息或文件位置", "text":"要保留的完整原文"}`。原文必须与该 item 完全一致；来源须能核查，不能自行制造授权。该例外只豁免这项文字的过程/编排措辞检查，仍检查实际回读、归属、遗漏、样式、重复与来源等要求，不支持整板豁免。
