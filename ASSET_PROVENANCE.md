# 素材来源与发布状态

本文件是发行门禁的一部分，登记会进入源码仓库或发行包的字体、图标、Logo、App Icon 和插画。根目录 MIT 许可证只覆盖项目有权许可的代码和文档，不会自动改变第三方素材的许可，也不能替代 AI 生成平台或素材提供方的条款核验。

状态含义：

- `CLEARED`：来源、许可和再分发条件已在仓库中形成可核验记录；
- `REVIEW_REQUIRED`：有初步来源，但仍需补齐原文、校验值或授权判断；
- `BLOCKED`：不得进入公开发行包，必须补证或替换；
- `TO_REPLACE`：已决定替换，替换完成前不得公开发行。

公开发行前，`RELEASE_CHECKLIST.md` 要求发行范围内不存在 `BLOCKED` 或 `TO_REPLACE` 项。自动检查会核对正式素材路径与当前 SHA-256 是否在本文件中登记，但不能替代人工权利核验。

## 每项记录必须包含

新增或替换素材时，至少记录：

1. 仓库路径和用途；
2. 原始文件名、来源 URL 或生成工具/模型；
3. 作者、版权方或生成操作人；
4. 获取/生成日期与上游版本；
5. 对原始素材执行的裁切、压缩、描摹、子集化等修改；
6. 适用许可和允许捆绑再分发的依据；
7. 当前文件 SHA-256；
8. 原始文件、许可快照、订单或授权邮件等凭证的归档位置；
9. 状态、复核人和复核日期。

凭证可能包含个人信息时，只在本文件记录受控归档位置，不要把私人邮件、订单或账户信息提交到仓库。

## 当前素材登记

### Lucide 图标

- 路径：`static/icons/*.svg`、生成文件 `static/icons.js`
- 用途：界面功能图标
- 来源/版本：Lucide Static 0.544.0；SVG 文件头带版本与许可标记
- 修改：`tools/gen_icons.py` 清理注释并生成 JavaScript 注册表；不改变图标路径语义
- 许可：ISC；部分 Feather 来源图标同时保留 MIT 条款
- 凭证：`licenses/Lucide-LICENSE.txt`、`THIRD_PARTY_NOTICES.md`
- 状态：`CLEARED`
- 复核：发布负责人仍需在每次上游升级后重新核对版本与许可

### Geist Mono

- 路径：`static/fonts/GeistMono-Variable.woff2`
- 用途：数据与代码字体
- 来源/版本：Vercel `vercel/geist-font` 官方 GitHub Release `v1.7.2` 的附件 `geist-font-v1.7.2.zip`
- 下载 URL：<https://github.com/vercel/geist-font/releases/download/v1.7.2/geist-font-v1.7.2.zip>
- 原始条目：`geist-font/GeistMono/webfonts/GeistMono[wght].woff2`，71,368 字节
- 原始文件 SHA-256：`fba8f577f38a2bbcbe818efa6348dd58f36303a10b8737c42fefad275be563ab`
- 修改：仅将上游条目重命名为 `GeistMono-Variable.woff2`；文件字节未修改，当前文件大小和 SHA-256 与官方 release 附件中的原始条目一致
- 许可：SIL Open Font License 1.1
- 凭证：官方 [v1.7.2 release](https://github.com/vercel/geist-font/releases/tag/v1.7.2)、`licenses/Geist-OFL-1.1.txt`、`THIRD_PARTY_NOTICES.md`；2026-08-23 已重新下载 release 附件并逐条目核对字节数与 SHA-256
- 状态：`CLEARED`
- 复核：上游升级时必须重新记录 release/tag、附件 URL、原始条目与校验值；不要把 tag 源码树中的同名构建产物视为已核对的 release 附件

### 统一品牌标识与图标导出

- 路径与 SHA-256：
  - `static/assets/console-app-icon.png`：`464d5ed1ca52d33c64de4f004df126f280f27f20346620ef0b2e6cb4143ccec3`
  - `static/assets/brand-mark.png`：`44644d14d7e3cf91808fa2f03e7735f7f4a9ab6c635f29eb98cf7ad4c85eaa0f`
  - `static/assets/favicon-32.png`：`6c1c34a718d9f26737fc1edc2a1a1fd3838e66826e0a19284e116449f031abbb`
  - `static/assets/favicon.ico`：`71b9aa89ea479762f7ed7c54a665c88ef7786089523417119292d446ea12648d`
  - `static/assets/apple-touch-icon.png`：`1108214aa511f206409c2daf7a3f7ac318dd4d2554a95476f2f606bfe8b49621`
  - `总控台.app/Contents/Resources/AppIcon.icns`：`3ed34bba75ec6a2440d44d9c254ee079ac72b7f2bbc1605a873472131cf56568`
- 用途：macOS App Icon、浏览器 favicon、Apple Touch Icon 与网页顶栏品牌标识
- 设计：琥珀色“长期服务”轨道与紫色“批处理任务”轨道汇聚到青柠色状态节点，呼应产品的两类本地操作与统一监测
- 现有生成记录：台账原记录称“项目维护者在用户选定方向后，于 2026-07-23 在 Codex 中使用 OpenAI Image Generation `image_gen` 生成，工具未暴露底层模型版本”。当前快照没有原始会话、账户/操作人凭证或原始输出，无法独立确认生成主体及该日期，仅将其保留为待补证陈述
- 可复现修改范围：`tools/gen_brand_assets.py` 可从当前 `console-app-icon.png` 使用 Pillow Lanczos 与 macOS `iconutil` 重新生成 favicon、Apple Touch Icon 和 ICNS；该脚本不能从原始生成输出重建 `console-app-icon.png` 或 `brand-mark.png`，两者的裁切、透明通道与安全留白过程目前没有可复现记录
- 当前可核验凭证：`tools/gen_brand_assets.py`、本文件所列当前派生文件 SHA-256。原台账指向的本地维护档案 `tmp/brand/` 在本快照中不存在，Git 历史也因当前目录没有 `.git` 而无法核查
- 许可/再分发结论：尚未形成。不能仅以“定向生成”推导公开开源或商业再分发权利
- 状态：`REVIEW_REQUIRED`
- 用户需提供：① 原始生成输出及其原始文件 SHA-256；② 能识别实际生成操作人/账户法律主体、平台和生成时间的会话或导出凭证；③ 生成当日、对应账户类型和地区适用的 OpenAI 条款快照；④ 从原始输出到两个品牌 PNG 的处理记录；⑤ 发布负责人针对计划发行范围（源码、二进制、公开及商业再分发、品牌使用）的书面结论
- 发布阻塞：上述材料与结论补齐前不得将本项改为 `CLEARED`，也不具备公开发行素材门禁条件；如果无法补齐，应在公开发行前替换品牌素材并重新登记。若未来需要可编辑矢量主源，应另行重绘，不能把当前 PNG 描摹为“原始矢量”

## 更新规则

- 文件内容变化后必须更新 SHA-256 和修改说明。
- 上游素材升级后必须重新核对许可原文、版本和版权声明。
- AI 生成素材不能只记录“AI 生成”；必须能说明生成主体、平台/模型、生成日期、适用条款和原始输出凭证。
- 发行负责人必须对最终解压产物重新计算校验值，而不是只核对开发工作区。
