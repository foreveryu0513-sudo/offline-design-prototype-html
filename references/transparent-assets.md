# 圆角与透明素材交付门槛

适用于从 Figma 深色画布导出、放入浅色 HTML 的圆角卡片、MOT、弹层、异形图标及带阴影模块。完整矩形产品页或业务上合法的深色背景不强制透明。检查所有声明需要透明的素材，不能只抽查一国、首张卡片或总览首屏。

## 从源节点导出

1. 读取真实产品节点的 Fill、圆角、Mask、裁切、阴影及 `absoluteBoundingBox` / `absoluteRenderBounds`，区分产品背景与交付画布。继承源结构，保留内部深色内容和原阴影；不修改源画板来迁就导出。
2. PNG 格式、RGBA 模式、导出成功都不证明背景透明。部分导出工具会把祖先画布烘焙进图片；拿到首个素材就解码检查实际 alpha，失败时停止沿用该导出结果。
3. Figma Plugin API 可用时，按 figma-use 使用目标节点的 `await node.exportAsync({format:'PNG', contentsOnly:true})`，直接导出节点内容。完整保存返回字节；受工具响应上限影响需要分段时，核对总长度、分段偏移和解码后文件完整性，不截断。工具有问题先按其反馈规则报告；没有可用透明导出能力时说明阻点，不能把不透明素材标成已修复。
4. 记录真实像素尺寸及渲染边界偏移。阴影可能使四边留白不对称；用边界测量定位，禁止按国家、组件名称或经验猜固定 padding。

## 构建必须检查像素

用清单显式声明需要透明的素材，把 `scripts/check_transparent_assets.py` 接到实际构建入口，返回非零即阻止生成/交付。依赖 Pillow。最小清单（路径相对清单）：

```json
{"assets":[{"id":"rounded-card","path":"assets/card.png","expectedSize":[686,292]}]}
```

```bash
python3 /path/to/skill/scripts/check_transparent_assets.py transparent-assets.json --report evidence/transparent-assets.json
```

- 默认检查四个外角各 3×3 像素 alpha=0、文件含透明像素且未整张变空。圆角、异形或阴影使外角本来有内容时，依据真实轮廓显式填写 `clearRegions` 和允许的 `maxAlpha`，不能为了让坏图通过而放宽阈值。
- RGBA 的 alpha 全为 255、外角是画布色、阴影外带矩形底，均失败。保留一处透明像素不能代替四边/轮廓验证。
- 重编码 PNG→WebP 或内嵌后，另检查最终产物里的实际图像。脚本支持 `dataUri` 代替 `path`；也可在浏览器 Canvas 读取最终内嵌图像 alpha。只检查源 PNG 不够。
- 黑底已烘焙时重导源素材；禁止以 CSS 圆角、clip-path、覆盖色块、裁内容或按颜色抠图掩盖。透明图片里的 RGB 黑色在 alpha=0 时合法，不能误当黑边。

## 实际分区验收

离线打开最终单文件，滚到包含这些素材的真实分区：逐张核对浅底上的四角、阴影、抗锯齿边缘、标题间距及同排实际卡片顶边；再核对放大预览和窄屏布局。保留该分区的可读截图，截图须包含完整模块，不能被 sticky 导航或其他浮层遮挡。仅有总览顶部、DOM 存在、naturalWidth>0 或交互路径通过均不能替代此项。

修复同类问题时，用修复前的真实坏素材验证检查器会失败，再用修复后素材和最终内嵌资源验证通过。截图未看、任何素材失败或仅通过 skill 文本校验时，不得报告视觉验收完成。
