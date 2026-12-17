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

将按钮和提示区放到演示外壳已有的页面工具栏，沿用它的样式。在绑定前保持隐藏。页面 ID 从实际渲染状态读取，非演示视图返回 null。每次切换开始先清空当前 ID 并刷新，渲染成功后再设置真实 ID 并刷新，包括流程内跳转、直接打开链接、浏览器历史和返回动作。

```html
<button type="button" id="downloadPage" hidden>下载当前页代码包</button>
<span id="downloadStatus" role="status"></span>
```
```js
let renderedPageId = null
const refresh = bindPageDownload(document.getElementById('downloadPage'),
  document.getElementById('downloadStatus'), () => renderedPageId)
function onRendered(id) { renderedPageId = id; refresh() }
```

- 打包前复核显式清单和内容，禁止包含个人路径、规则、密钥、敏感数据、无权分发的依赖、其他业务页面和内部配置。工具的路径和内容检查只作辅助。只给有源码权限的受众提供带包版本。外部公开展示默认另生成不含下载脚本、离线源码快照和 ZIP 的纯演示，无源码版须使用隔离目录，不能只隐藏按钮。
- 以实际点击下载的文件验收。对照文件名、哈希和清单，解压到空目录验证安装与构建、预览、数据与事件。确认两页切换不串包、同页状态复用、快速切换能取消旧请求、无包不显示、失败可重试、窄屏无遮挡。网页首屏不得下载 ZIP。复用已验证结果，单纯上线不重新拆包。

## 下拉框验收

演示外壳的单选下拉复用 [page-select.css](../assets/page-select.css)，按下列结构使用。自有样式放前面，按钮和选择器不因窄屏把图标挤到边缘。放不下先将选择器改为独占一行。复杂分组选页保留可搜索菜单，相同间距约束适用于其触发器。

```html
<div class="delivery-page-select">
  <select aria-label="选择演示页面"><option>页面名称</option></select>
  <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor"
       stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
    <path d="m3 6 5 5 5-5"/>
  </svg>
</div>
```

制作阶段在字体就绪后用浏览器 page.evaluate 运行 [check_page_select.js](../scripts/check_page_select.js)。在实际工具栏内检查每个单选框。输出数量须与当前可见控件一致，每个 issues 为空。使用自有结构时给容器标 data-page-select，箭头标 data-select-arrow。若使用自定义菜单触发器，直接量触发器和可见文字、图标的边界。要求箭头距尾边至少 16px、独立预留至少 44px、文字距起始边至少 16px，最长值不截断。验证 320px、常用手机和桌面的默认、最长和切换后状态，并在实际截图上复核。本项不触发已确认版本上线时重新截图。
