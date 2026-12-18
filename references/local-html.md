# 从线上链接下载本地 HTML

在线交付页的项目操作区默认提供一个「下载本地 HTML」按钮，交互演示与设计总览共用它。选页工具栏的「下载当前页代码包」保持原行为。历史原件不注入新控件。项目色、窄屏换行和排列适配放在项目外壳。

## 定向外发

内部设计交付保留完整版本、编辑、下载和原稿。外发仅交付选中保司可看的独立副本。复用原按钮和弹窗，一次选一家，多家时不代选。切换保司后按该保司的清单过滤内容，重新勾上「仅展示最新版」。只有当前勾选范围内存在明确允许分享的旧版时才可取消勾选，届时列出将加入的版本。没批准过的旧稿永远不进入文件。设计师存档、业务上线状态与外发许可是三个不同判断。

1. 从项目交付配置找保司资料与可外发范围。首次由 AI 整理在项目自己的 `design-delivery/partner-exports.json`，下次复用。真实名称、受认可的本地 Logo、保单号前缀、特有用语与可展示版本以项目依据为准。缺少时只询问对应资料，缺少许可或字段的保司不开放下载，禁止猜配、套用其他项目、退回完整包或把真实资料写入共享 Skill。只有明确批准的企业才列入配置。
2. 用 [partner_html.py](../scripts/partner_html.py) 的 `read_profiles` 与 `partner_exports`。运营勾选单位可为业务 Tab、子流程或单独区块。每个版本逐项列入允许的页面或内容单元 ID。草稿、下期、不确定项默认不列入。一个页面混有未上线内容时先拆成可独立输出的区块或准备已裁剪的页面数据。禁止把包含多个方案的整图、打包脚本、全量文案库、备份或源数据当作一个获准单元。
3. 明确指定每家获准外发的当前设计轮次 `current`，不按文件日期或版本字符串排序。可省略 `history`，默认空。旧版只能包含当前也批准的模块，需要单独列出每个版本的可发单元。每次导出只包含一个保司。一家公司有多条产品线时用 `fields` 提供产品专用字段，不能跨产品批量替换号码。
4. 从现有项目模板生成无业务数据的独立阅读页，保留项目需要的交互演示、设计总览、语言与离线编辑能力。其唯一数据插槽为 `<!--PARTNER_DATA-->`。读取 `JSON.parse(document.getElementById('partnerData').textContent).versions`，结构为 `[{id,label,blocks:[{id,label,items:[{id,data}]}]}]`，第一项为当前版。按同一数据构造两个视图、可见目录、选项、返回路径及授权导入数据。一个版本不渲染版本切换，不恢复主站状态。模板不能内置品牌、全量页面、跨模块文案或入口，未选内容不得靠 CSS 隐藏。静态图内含保司信息时要替换成该保司专属成品或改为动态绑定。去掉外发范围之外的链接、原稿、注释、源映射、源码 ZIP、再次导出和内部编辑记录。
5. 在内部链接页的构建器中将 `button` 放到原位置，`binding` 放在 body 末尾，`assets` 加入发布文件和 deferred，避免重复绑定。只在确认下载后读取本次所需文件。线上全量入口仍需项目原有的访问控制，只转发下载出来的 HTML。

项目配置结构示意，名称、素材和前缀仅供测试。每家单独一项。Logo 路径相对于配置文件。

```json
[{"id":"a","name":"示例保司 A","logo":"logos/a.png","policyPrefix":"AA-",
  "fields":{"support":"示例服务热线"},
  "current":{"id":"r2","label":"第二版","blocks":{"old":["policy"],"form":["start"]}},
  "history":[{"id":"r1","label":"第一版","blocks":{"old":["policy"]}}]}]
```

```python
from partner_html import read_profiles, partner_exports
profiles = read_profiles(project / "design-delivery/partner-exports.json")
# 业务层只提供干净的单元。按字段绑定，包括重复页面、多语言、总览与动态反馈。
policy = {"name":{"$insurer":"name"}, "logo":{"$insurer":"logo"},
          "number":{"$policy":"2026-001"}, "phone":{"$insurer":"support"}}
pages = {"r2":{"old":{"policy":policy},"form":{"start":{"heading":"提交申请"}}},
         "r1":{"old":{"policy":dict(policy,heading="查看保障")}}}
button, binding, assets = partner_exports(web_root, [("old","老客页"),("form","表单")],
                                         profiles, clean_reader_html, pages,
                                         forbidden=["不可外发的特有标记"])
```

`$policy` 接受去掉旧前缀的号码主体，保留前导零。`$insurer` 按白名单读取当前保司的 name、logo、policyPrefix 或 fields 中被引用的字段。不全局替换文本，不把保司库写入下载包。禁止将业务脚本、HTML 或模板当作用户输入执行。页面数据用 textContent 和安全属性赋值。复杂项目可复用同一选择接口与审核清单定制独立渲染器，严禁套用内部全量 HTML。

**外发验收** 在真实下载文件里核查选中范围、单版本默认值、换保司重置、无许可历史、交互与总览一致、Logo 和全部保单号。单独核查有无遗漏的跨页入口、文字、资源、内嵌数据、脚本、旧版与另一家保司特有标记。断网重开并手输被排除的深链，检查无法恢复。验证取消、失败重试、窄屏和长名称。不得仅以弹窗或文字扫描证明安全，检查实际资源内容和所有分支。

没有保司差异、仍需按版本和范围外发时，用同模块的 `version_exports(web_root, tabs, current, clean_reader_html, pages, history=history)`。current 与 history 沿用上述格式，省略保司选项。只有单一版本或未授权历史时固定仅最新版。未知项目先找已确认的范围，不能把所有内部 Tab 默认当成已授权。下面的旧接口仅适用于内部文件或已在源头完成隔离的内容。

## 内部运营下载

- 逐项列出本次发布的业务 Tab，按项目顺序使用稳定 ID 和可识别的名称。首次打开全部勾选，可任意组合。至少保留一项，空选禁用下载并提示。单分组也能导出。取消、Esc 和失败不改动正在演示的页面，生成时防止重复提交，失败保留选择并支持重试。
- 使用同一份选择生成交互演示和全部画板。筛选场景、分组选页、搜索、标题、说明、放大预览、体验此页、原稿定位、路由、复制链接、重演及导入图谱。共享节点保留所需依赖。检查跨组按钮、返回、浏览器前进后退和恢复草稿。缺失的目标只允许改走已确认的保留路径，否则关闭该操作。初始页和恢复入口落在保留范围内，手工深链不能重新打开已排除的内容。
- 运营版是一份断网可用的 HTML。保留所选内容的真实交互、素材、语言切换及项目已有编辑和导入能力。文件名体现项目与范围。不要序列化当前网页、表单、草稿、上传材料或登录状态。工具栏使用 `download=False`，移除下载绑定、ZIP 数据、源码地址和再次导出入口。研发原件与历史快照独立保留。交互脚本本身仍可查看，不能当作保密措施。
- 生成用的资源按内容摘要写入线上清单并列入 deferred。仅确认下载后请求，首屏不加载。避免向运营版暴露可回到完整包的历史导航。

## 复用内部下载组件

使用 [local_html.py](../scripts/local_html.py)。每份交付只插入一次按钮和对话框。在项目自己的构建器中先按选择裁剪数据和路径，保留共享依赖，再渲染自包含 HTML。组件不推测业务归属。

```python
from local_html import render, static_editions
tabs = [('start', '首次使用'), ('follow', '后续服务')]
button, dialog = render(tabs)
# 仅少量固定组合适合预构建。render_file 由项目提供。
editions = {ids: render_file(ids, download=False) for ids in
            [('start',), ('follow',), ('start', 'follow')]}
binding, assets = static_editions(web_root, tabs, editions)
# button 放入项目操作区，dialog + binding 放在 body 结束前。
# 将 assets 同时加入当前发布包的资源列表与 deferred。
```

分组多时使用同一按钮和对话框，直接调用 `bindLocalHtml(async (ids, signal) => ...)`。按需加载公共部分和所选模块，使用 signal 支持取消，返回独立的 HTML 字符串或 text/html Blob。避免为大量 Tab 穷举组合。生成逻辑沿用项目已有模板与打包源。网页下载版与研发存档可分别构建。

## 验收

在真实 HTTP 入口点按钮，检查默认全选、空选、取消、重复提交、失败重试、全选、单选、去掉首项和中间项。少量分组覆盖所有非空组合。检查窄屏与键盘操作。将实际下载文件移到空目录，禁网重新打开，逐项验证演示、总览、搜索、深链、跨组操作、返回、资源与导入目标。核对无下载代码按钮、下载绑定、ZIP 和遗漏的隐藏分组。最后验证线上原选项、逐页代码包、历史快照及首屏按需加载不受影响。
