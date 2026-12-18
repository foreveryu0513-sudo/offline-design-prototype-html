# 单页打包与下载

在当前项目的生成器中导入 Skill 的 scripts 目录。不要修改旧的发布单文件或把所有项目源文件复制到公开目录。每个页面准备独立目录，明确列出源码、入口、样式、当前页需要的公共模块与资源、文案、依赖锁文件及接入说明。保留能打开的本页预览和必要构建文件。示例数据与真实服务分开，README.md 写清运行方式、参数、事件、宿主依赖和未验证项。普通代码也应包含真实源码。禁止整站打包或仅给截图、压缩后的运行码。

```python
from page_packages import build, render

pages = {"picker": dict(root=source_dir, entry="Picker.vue", files=[
    "Picker.vue", "Picker.scss", "preview.html", "README.md",
    "package.json", "package-lock.json", "build.cjs", *page_assets])}
routes = {"pick": "picker", "pick:empty": "picker"}
packages = build(pages, routes, version="r3")
offline_script, _ = render(packages, routes)
web_script, zips = render(packages, routes, web_root=web_dir)
```

示例中的资源清单由页面构建器给出，含预览所引用的脚本、样式、字体与图片。本地和网页分别在结束 body 前写入对应 script。把 zips 合入原网页清单的 files 与 deferred，保留已有延迟资源。网页点击后才取包，离线版内嵌本版 ZIP。文件内容未改动时复用资源地址。避免后续通用压缩器再次内嵌网页端的 ZIP。

- 打包前复核显式清单和内容，禁止包含个人路径、规则、密钥、敏感数据、无权分发的依赖、其他业务页面和内部配置。工具的路径和内容检查只作辅助。只给有源码权限的受众提供带包版本。外部公开展示默认另生成不含下载脚本、离线源码快照和 ZIP 的纯演示，无源码版须使用隔离目录，不能只隐藏按钮。
- 以实际点击下载的文件验收。对照文件名、哈希和清单，解压到空目录验证安装与构建、预览、数据与事件。确认两页切换不串包、同页状态复用、快速切换能取消旧请求、无包不显示、失败可重试、窄屏无遮挡。网页首屏不得下载 ZIP。复用已验证结果，单纯上线不重新拆包。

上面的带包交付面向有权限的研发。网页[下载本地 HTML](local-html.md)产生的运营版单独生成，使用 download=False，省略下载脚本和全部源码包。

## 固定工具栏

[生成器](../scripts/delivery_toolbar.py)把[样式](../assets/toolbar/toolbar.css)、[选页逻辑](../assets/toolbar/picker.js)、[下拉箭头](../assets/toolbar/chevron-down.svg)和[下载图标](../assets/toolbar/download.svg)直接嵌入网页及离线文件。交付工具栏统一调用这一份实现，不能复制后逐项目改图形。只在交付外壳使用。组件不写入业务页面、生产组件包或历史原件。

```python
from delivery_toolbar import render as render_toolbar
tools = render_toolbar(title, groups, initial_page, prefix="tools", download=True)
```

groups 形如 `[("流程名", [("home", "首页"), ("form", "填写信息")])]`。页面 ID 是项目内唯一字符串。将 tools 原样写进生成的 HTML，与预览容器并列，公共父级使用 `delivery-demo-layout`。保留项目自己的预览尺寸、路由和历史逻辑。产品内容使用独立 iframe 或标注 data-product-root。无代码包时传 download=False，省略下载绑定。每个外壳只使用一个选页入口，避免重复放置下载按钮。

```js
const bar = document.getElementById('tools')
bar.addEventListener('delivery:select', e => navigate(e.detail))
let active = null
const refresh = bindPageDownload(bar.querySelector('.dt-download'),
  bar.querySelector('.dt-status'), () => active)
function onRendered(id) {
  active = id
  if (id !== null) bar.setPage(id)
  refresh()
}
```

下载脚本在绑定前插入。navigate 调用现有页面导航，页面 ID 按实际渲染状态更新，不依赖上次选页值。切页前用 onRendered(null) 取消旧下载，成功渲染、返回或打开深链后传入真实页面 ID。无下载时仍调用 bar.setPage(id) 更新选中态。搜索支持分组名与页面名。方向键移动，Enter 选择，Escape 或选中后回到选择框。再次点击选择框、点击外部或移出焦点时关闭，外部操作仍然生效。

- 选页菜单和选择框共用定位容器，左右边缘对齐，默认在框下方 6px 展开。仅当下方不足 200px 且上方更宽裕时向上展开。搜索固定在菜单顶部，长列表内部滚动。禁止居中弹窗、整页遮罩和锁定预览。

- 桌面工具栏宽 280px，标题 20px，控件文字 14px，圆角 8px，白底选择器和深色下载按钮。可用视口 ≤760px 时默认工具栏在预览上方。≤390px 时选择器独占一行，长文案换行。复用已有外壳时保留其已确认的预览布局。
- 固定箭头 16×16px，描边 1.7，圆端圆角，实际距外边框 16px，末端预留 44px。下载图标 17×17px，小于 360px 时仅保留按钮文字。不要使用字符箭头、字体图标或浏览器自带的箭头代替。

## 下拉框验收

制作阶段字体加载后用浏览器 page.evaluate 执行 [check_page_select.js](../scripts/check_page_select.js)。核对返回数量覆盖每个可见的交付选择器，所有 issues 均为空。收起和展开时都要检查，覆盖箭头路径、实际描边、尺寸、边距、标签与下载按钮。展开后核对同宽、对齐和 6px 间距，确认无模态遮罩、预览可直接操作。对默认、最长和切换后状态分别测量，在窄屏、常用手机、断点两侧和桌面复核实际截图。验证搜索、空结果、键盘、关闭回焦、跳转返回和下载内容。

交付外壳中仍保留的其他原生下拉框使用 [page-select.css](../assets/page-select.css) 和同一枚下拉 SVG，容器 class 为 delivery-page-select。禁止把这套样式应用到产品内部。单纯发布同一版本时复用本地验收，不补截图。
