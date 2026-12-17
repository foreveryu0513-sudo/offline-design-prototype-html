# Figma 与 HTML 设计交付

用于跨项目 Figma 交付画板、HTML 设计总览与交互原型。入口与规则以 [SKILL.md](SKILL.md) 为准。

## 安装与协作

将整个仓库安装到所用代理的 skills 目录。产品 UI 设计与评审配合 `ui-quality-gates`；Figma 读写需对应工具及操作 skill。普通 PPT/Keynote/Slides 不执行本 skill，只有另需大画板或 HTML 时才进入该交付流程。

业务规则、品牌和私人参考来自当前项目配置。仓库不依赖作者的业务画板或本机历史文件。自带 CSS 为可选主题，需使用 `delivery-overview` 容器与 `delivery-*` 类，不能直接覆盖产品样式或冻结历史版本。

## 交互原型和研发源码

直接说“做一个可操作的 Demo”。AI 先查这个项目的 D2C 规则，已有规则时从第一版就按规则写。没找到会问一次，发规则文件或说“用普通代码”即可。选择按业务项目保存在本机，换项目不会混用。以后给新文件可更新。

新交互页面可以在演示工具栏下载当前页代码包，包含实现、样式、资源和接入说明。独立预览不代表已完成业务联调。已有 HTML 仅上线时不重做。参见[项目规则与实现](references/code-delivery.md)和[单页下载](references/page-packages.md)。

演示外壳使用[固定工具栏](references/page-packages.md#固定工具栏)，页面切换、分组搜索和单页下载沿用统一样式。工具栏与业务页面样式隔离。

## 第一次上线也只需说“上线”

在项目对话里照常说“把这个 HTML 上线”或“做完更新原链接”。不需要单独初始化、写命令或填配置表。

- 有现成发布脚本或平台，AI 继续沿用。
- 首次使用自己的测试机，AI 会查找已授权的目标，核实账号和目录，配置 SSH 并在本机记住该项目。资料齐全时接着发布。
- 找不到机器或有多个目标时，AI 会问你用哪台，或者请你给一个原链接。需要申请权限、登录或确认授权时，按所在团队的正常流程完成。不要把密码或私钥发进聊天。

安装本身不会触发远程操作。只做离线 HTML、设计或本地预览时无需开发机。发布需要支持本地工具的 AI 客户端、可用的团队发布服务或有权限的测试机。详见[自动接入与环境要求](references/ssh-publishing.md)。

## 检查工具

- 内容准入与真实产物回读：`scripts/check_delivery_content.py`。
- 透明素材检查：`scripts/check_transparent_assets.py`，需要 Pillow。
- 用 `scripts/package_delivery.py` 打包离线快照。线上交付另用 `--online`，固定入口按需取用同一版本的资源。历史内容与元数据冻结，切换入口前准备新文件及回滚副本。
- [线上构建与验收](references/web-delivery.md)说明如何接入项目构建器、核验文件摘要、测量首屏加载并检查历史版本。

Python 工具需要 Python 3.9 或更新版本。内容检查、打包和单元测试仅使用标准库。可选的首屏实测脚本需要 Python Playwright 和 Chromium。可将环境变量 `DELIVERY_BROWSER` 设为本机 Chromium 可执行文件路径，一并运行浏览器回归。未设置时跳过浏览器测试。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s scripts -p 'test_*.py'
```

脚本测试不代替实际 Figma/浏览器验收。打包不是远程发布工具；站点接入与发布按用户授权范围执行。
