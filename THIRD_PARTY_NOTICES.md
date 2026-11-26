# 第三方软件与素材声明

项目有权许可的自有代码和文档采用根目录 `LICENSE` 中的 MIT License。MIT License 不会自动改变下列第三方素材、品牌素材或 AI 生成素材的许可状态；对外分发前必须核对来源、版本、完整许可和再分发范围，并由发布负责人确认。

素材级来源、SHA-256、修改记录与发布状态见 `ASSET_PROVENANCE.md`。两份文件必须同步维护：本文件说明适用权利和上游声明，素材台账负责逐文件追溯与发布门禁。

## 项目来源与上游关系

- **本项目是基于上游开源项目改造的 Windows 适配版**。上游为 <https://github.com/laogou717/local-ops>（"总控台 / local-ops"，由上游作者开发的 **macOS 原版**），许可 MIT，版权 `Copyright (c) 2026 laogou717`。本项目在其 macOS 版本基础上移植、适配，新增 Windows 平台支持；相对上游属于**派生/改造作品**，不是与上游无关的同源项目。
- 本项目本地候选快照 `VERSION` = `1.1.0-rc.1`。相对上游的主要新增/改动包括：Windows 平台适配层与受管进程控制器（`localops_platform/windows.py`、`windows_picker.py`、`windows_job.py`、`windows_controller.py`、`windows_portable.py`）、Windows 条件依赖（`requirements-windows.txt`、`requirements-windows-build.txt`）、Windows W3 portable 构建（`tools/build_windows_portable.py`）、Docker Compose 识别（`localops_platform/compose.py`）及其配套测试与文档。
- **MIT 义务履行**：上游 MIT License 允许修改与再分发，条件是保留原版权声明与许可文本。本项目在根目录 `LICENSE` 中完整保留上游 MIT 许可原文与版权声明 `Copyright (c) 2026 laogou717`（未删除、未改写）；本节与 `ASSET_PROVENANCE.md` 主动说明来源与改动范围，便于接收方追溯。上游原始许可见 <https://github.com/laogou717/local-ops>。
- **改造部分的版权署名**：本项目 Windows 适配等新增内容的版权主体为改造者，署名 **NQuality**（GitHub：<https://github.com/NQuality>）。上游版权 `Copyright (c) 2026 laogou717` 仅指上游原作部分，不覆盖本项目新增内容。发布时 commit 作者/提交者身份按 `RELEASE_CHECKLIST.md` 核对要求处理（不得使用占位邮箱或伪造身份）。
- 对外分发时请同时保留本节与根目录 `LICENSE`，使接收方知悉本项目源自上述上游并了解改动范围。以下内容登记本项目实际使用的第三方素材，其许可状态不因本节改变。

## Lucide Icons

- 位置：`static/icons/*.svg` 与由它们生成的 `static/icons.js`
- 版本：`lucide-static` 0.544.0（依据 SVG 文件头）
- 项目：<https://github.com/lucide-icons/lucide>
- 许可：ISC
- 随包许可原文：`licenses/Lucide-LICENSE.txt`（含部分 Feather 图标适用的 MIT 条款）

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part
of Feather (MIT). All other copyright (c) 2022, Lucide Contributors.

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY
AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM
LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR
OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
PERFORMANCE OF THIS SOFTWARE.

## Geist Mono

- 位置：`static/fonts/GeistMono-Variable.woff2`
- 上游版本：`vercel/geist-font` GitHub Release `v1.7.2`
- 官方附件：<https://github.com/vercel/geist-font/releases/download/v1.7.2/geist-font-v1.7.2.zip>
- 原始条目：`geist-font/GeistMono/webfonts/GeistMono[wght].woff2`（SHA-256 `fba8f577f38a2bbcbe818efa6348dd58f36303a10b8737c42fefad275be563ab`）；仓库文件仅重命名，字节一致
- 项目：<https://github.com/vercel/geist-font>
- 许可：SIL Open Font License 1.1
- 版权：Copyright (c) 2023 Vercel, in collaboration with basement.studio
- 随包许可原文：`licenses/Geist-OFL-1.1.txt`

OFL 1.1 允许字体与软件一同捆绑和再分发，前提是每份副本包含版权声明与 OFL 许可文本，且不将字体文件单独出售。上游原文见：<https://github.com/vercel/geist-font/blob/main/LICENSE.txt>。

## 项目图像

- `static/assets/console-app-icon.png`、`brand-mark.png`、`favicon-32.png`、`favicon.ico`、`apple-touch-icon.png` 与 `总控台.app/Contents/Resources/AppIcon.icns` 来自同一套品牌方向；派生图标由 `tools/gen_brand_assets.py` 生成。
- 现有台账称上述品牌素材由项目维护者在用户选定方向后，于 2026-07-23 在 Codex 中使用 OpenAI Image Generation `image_gen` 工具定向生成，且工具调用未暴露底层模型版本；当前快照缺少可独立核验的原始输出、会话/生成主体凭证和当次适用条款，因此该陈述不是已完成的权利凭证，素材继续标为 `REVIEW_REQUIRED`。

首次公开发行前，发布负责人必须归档原始输出、生成主体、当次适用条款和允许随本项目再分发的书面结论。若结论不支持当前发行方式，应在发布前替换素材并同步更新来源、修改记录、SHA-256 与状态。

## 开发期工具

`tools/gen_brand_assets.py` 使用 `requirements-dev.txt` 精确锁定的 Pillow，并调用 macOS 自带的 `iconutil`；`tools/gen_icons.py` 由 vendored Lucide SVG 重新生成 `static/icons.js`。这些工具只用于重新生成已入库资源，不随总控台运行，也不是运行时依赖。更新版本时必须重新核对各自上游许可和来源记录。
