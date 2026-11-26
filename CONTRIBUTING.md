# 参与贡献

感谢你帮助改进总控台。项目处于 Release Candidate 收口阶段，优先接受范围清晰、可验证且不扩大安全边界的修复与文档更正。

## 开始之前

1. 先搜索已有 Issue 和 Pull Request，避免重复工作。
2. 较大的功能、配置 schema 变化、进程管理策略或 UI 主题调整，请先开 Issue 说明动机、用户场景和兼容性影响。
3. 安全漏洞不要公开讨论，按 [`SECURITY.md`](SECURITY.md) 私下报告。
4. 不要提交本机 `data/`、Application Support、Library Logs、个人路径、完整命令、token、用户图标或未脱敏截图。

## 开发环境

共同要求：Python 3.12；Node.js 用于 JavaScript 语法与行为测试；前端保持原生
ES Modules、无构建和无 CDN。不同平台的 Python 环境必须分开：

- macOS 12 或更高版本：产品运行时仅使用 Python 标准库和系统工具；
- Windows W2 源码运行：Windows 10/11 x64，安装精确锁定的
  `requirements-windows.txt`；
- Windows W3 portable 构建：必须使用 Windows x64 CPython 3.12，并在独立环境中
  安装完整且精确锁定的 `requirements-windows-build.txt`。W3 只生成 unsigned
  PyInstaller one-dir 本地 staging，不是正式发行包。

重新生成品牌派生图标时才需要开发依赖：

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-dev.txt
```

Windows W2 源码开发与验证：

```powershell
py -3.12 -m venv .venv-w2
.\.venv-w2\Scripts\python.exe -m pip install -r requirements-windows.txt
.\.venv-w2\Scripts\python.exe -m unittest tests.test_windows_platform tests.test_windows_controller -v
.\.venv-w2\Scripts\python.exe tools/check_project.py
```

Windows W3 必须使用另一套隔离环境；staging 目标目录在运行构建脚本前不得存在：

```powershell
py -3.12 -m venv .venv-w3
.\.venv-w3\Scripts\python.exe -m pip install -r requirements-windows-build.txt
$stage = Join-Path $env:TEMP '总控台 W3 staging'
.\.venv-w3\Scripts\python.exe tools/build_windows_portable.py --staging-dir $stage
$env:LOCALOPS_PORTABLE_STAGE = $stage
.\.venv-w3\Scripts\python.exe -m unittest tests.test_windows_portable -v
```

构建测试不代替在无系统 Python 的目标机、非 ASCII 解压路径、SmartScreen、
controller 崩溃和 Job 树清理等人工验收；完整项目见
[`RELEASE_CHECKLIST.md`](RELEASE_CHECKLIST.md)。

## 修改原则

- 后端保持 Python 标准库实现；前端保持原生 ES Modules、无 CDN、无构建。
- 不得削弱回环绑定、当前 UID、run token、进程组、Host/Origin 或控制令牌等安全校验。
- 不得按端口直接结束未知进程。
- Windows 原生选择器只能使用固定的 `dir` / `script` 动作；不得接受调用方提供的程序、命令、COM 参数或初始执行内容，也不得读取、上传或执行所选文件。
- 选择器测试必须模拟成功、取消和异常结果；自动化测试不得打开真实系统窗口。真实 `IFileDialog` 只列入人工验收。
- Windows `/api/console/stop` 只能正常关闭当前 HTTP/`总控台.exe`，不得接受 PID、程序或命令参数，不得关闭独立 controller 或停止受管项目；console restart 与任意外部进程控制继续 fail closed。
- 配置变更必须有明确 `schemaVersion`、幂等迁移和升级测试。
- DOM 列表应按 key 原地更新，避免轮询造成整表闪烁。
- 危险操作必须有明确确认。
- 修改 `static/icons/*.svg` 后运行 `make generate-icons`，不要手改 `static/icons.js`。

## 素材与许可

新增或替换字体、Logo、App Icon、favicon、插画、照片或声音等素材时，Pull Request 必须同时：

1. 更新 [`ASSET_PROVENANCE.md`](ASSET_PROVENANCE.md)；
2. 记录来源、作者/生成方式、版本、修改过程、许可、SHA-256 和凭证位置；
3. 需要时更新 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 并随包加入许可原文；
4. 确认素材状态不是 `BLOCKED` 或 `TO_REPLACE`。

只有“网上可下载”“AI 生成”或“免费使用”的说明不足以证明可随开源项目再分发。

## 检查

提交前运行：

```bash
make check
```

涉及发行范围、许可证、静态资源或打包逻辑时，再运行：

```bash
make release-check
```

Pull Request 应说明：

- 改了什么、为什么；
- 用户可见影响和风险；
- 执行过的检查及结果；
- 必要的手工验收步骤；
- 是否影响配置、数据、进程生命周期、素材许可或发布范围。

## 变更记录

- 用户可感知的功能、修复、安全或兼容性变化必须写入
  [`CHANGELOG.md`](CHANGELOG.md) 的 `Unreleased`。
- 使用 `Added`、`Changed`、`Fixed`、`Removed` 或 `Security`
  描述用户结果，不记录实现步骤。
- 纯缓存清理、过期本地构建产物和不影响行为的内部重构不必写入；
  Pull Request 中应说明为什么不适用。
- 候选版本将内容移动到明确标注“候选版本（尚未正式发布）”的章节，不虚构日期；
  正式发布后再补真实发布日期，并始终保留空的 `Unreleased` 章节。

## Commit 与 Pull Request

- 使用简洁、可追溯的 commit；不要使用占位邮箱或伪造作者身份。
- 一个 Pull Request 尽量只解决一个主题。
- 不重写他人的历史，不夹带无关格式化或生成文件。
- 如果 UI 有变化，提供不含个人路径和真实服务信息的脱敏截图。
- 贡献即表示你有权提交该内容，并同意项目按根目录 `LICENSE` 及对应素材许可分发。

所有参与者都应遵守 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。
