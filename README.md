# Figma 与 HTML 设计交付

用于跨项目 Figma 交付画板、HTML 设计总览与交互原型。入口与规则以 [SKILL.md](SKILL.md) 为准。

## 安装与协作

将整个仓库安装到所用代理的 skills 目录。产品 UI 设计与评审配合 `ui-quality-gates`；Figma 读写需对应工具及操作 skill。普通 PPT/Keynote/Slides 不执行本 skill，只有另需大画板或 HTML 时才进入该交付流程。

业务规则、品牌和私人参考来自当前项目配置。仓库不依赖作者的业务画板或本机历史文件。自带 CSS 为可选主题，需使用 `delivery-overview` 容器与 `delivery-*` 类，不能直接覆盖产品样式或冻结历史版本。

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
