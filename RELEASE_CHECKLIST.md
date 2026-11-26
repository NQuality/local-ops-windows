# 总控台发布核对表

每一个候选版本都复制一份本文档并逐项签字；完成后的副本归档到
`docs/releases/<version>-checklist.md` 或对应的 GitHub Release，根目录模板保持未勾选。
自动检查通过不等于完成人工验收。

## 1. 发布身份

- [ ] 发布版本：`VERSION` = `____________`
- [ ] 候选 commit：`____________`
- [ ] 发布范围已明确：个人备份 / 内部交付 / 公开发布 / 商业分发
- [ ] `CHANGELOG.md` 已将本次变更从 Unreleased 移入对应版本；候选版本明确标记尚未正式发布且没有虚构日期。
- [ ] `VERSION`、`Info.plist`、发行包名、标签和发行说明的版本一致；预发布后缀只保留在 SemVer/API 中，`CFBundleShortVersionString` 为对应三段数字，`CFBundleVersion` 已递增。
- [ ] 根目录 MIT License 的版权主体与发布说明一致，发行负责人已确认其适用于本次项目自有代码和文档。
- [ ] commit 作者、提交者和签名均为真实可追溯身份，不含 `your-email@example.com` 等占位信息。
- [ ] 如果公开仓库名称、产品名或 Bundle ID 有变化，已在首个公开 Tag 前冻结并完成一致性核对。

## 2. 源码与自动检查

- [ ] Git 工作区干净，没有未审查的改动。
- [ ] `make release-check` 通过，完整输出已归档。
- [ ] 测试数量大于 0，失败与错误均为 0。
- [ ] Node 24 使用显式 TAP reporter 运行 21 个前端测试，项目检查器正确识别 `pass 21 / fail 0`。
- [ ] 已用故意不一致的 patch 版本验证版本门禁必定失败，测试结束后恢复正确版本。
- [ ] Python、JavaScript、Bash、plist 和主题 JSON 语法检查通过。
- [ ] `static/icons.js` 与 `static/icons/*.svg` 同步。
- [ ] 所有引用的静态字体、图像、主题和模块都存在。
- [ ] `SECURITY.md`、`CONTRIBUTING.md`、`CODE_OF_CONDUCT.md` 和 `ASSET_PROVENANCE.md` 已通过复核并进入发行范围。
- [ ] GitHub Bug/Feature Issue 表单与 Pull Request 模板仍符合当前安全、隐私和素材门禁。
- [ ] 已人工复核从上一版本到当前 commit 的完整 diff。

## 3. 安全与进程生命周期

- [ ] HTTP 服务仅绑定 `127.0.0.1`，不会因配置或启动方式变为局域网可访问。
- [ ] 写接口的 Host、Origin/获取站点来源与控制令牌防护已用自动测试覆盖。
- [ ] 错误 Host、跨站 Origin、缺失/错误令牌和非预期 Content-Type 不能触发任何写操作。
- [ ] 普通停止、忽略 SIGTERM、快速自然退出、启动失败和重启均已验收。
- [ ] 两个并发启动/停止/删除请求不会创建孤儿进程或覆盖新 token。
- [ ] 两个总控台实例不能同时写同一配置，或已证明跨进程锁/合并策略正确。
- [ ] 不会按端口误杀外部进程；所有 kill 都验证当前 UID 和受控身份。
- [ ] 配置、日志和运行目录使用最小化权限，不对其他本机用户可读。
- [ ] `/api/health` 不执行 `ps/lsof`，并与 `/api/state` 一致返回当前 `VERSION`、`schemaVersion` 和降级原因。
- [ ] 缺失的工作目录、脚本或运行时会在启动前阻止运行；服务重启预检失败时旧进程保持运行。
- [ ] 任务 exit 0 / 130 / 其他非零 / 总控台中止分别显示成功 / 取消 / 失败 / 中止。
- [ ] 新端口发现首次载入与重连恢复保持静默，后续新端口可加入启动台、忽略隐藏或暂时关闭。
- [ ] 公开仓库已启用 GitHub Private Vulnerability Reporting，`SECURITY.md` 中的报告流程可实际使用。
- [ ] Issue/PR 模板会提醒用户脱敏，且普通公开 Issue 不承载可直接利用的安全细节。

## 4. 数据、升级和回退

- [ ] 空配置首次启动能自动创建必要目录和文件。
- [ ] 在 Application Support/Library Logs 目标不存在时，旧项目 `data/` 的配置、图标和日志只复制一次，旧文件保留不删除。
- [ ] 已存在的新目标不被旧 `data/` 覆盖；显式设置 `CONSOLE_DATA_DIR` / `CONSOLE_LOG_DIR` 时对应自动迁移不发生。
- [ ] 从上一发布版本的真实备份升级成功，应用、图标、标记和主题未丢失；目录为 0700，文件为 0600。
- [ ] 损坏主配置能从备份恢复，且错误对用户可见。
- [ ] `config.json.bak` 是修改前的上一份良好配置；主配置与备份同时损坏时不会被空配置覆盖。
- [ ] 配置 schema 变更有明确版本、幂等迁移和 N-1 升级测试。
- [ ] 升级失败后能用已归档的旧程序和备份回退。
- [ ] 停止/卸载总控台时，已明确告知用户哪些子服务仍在运行。

## 5. UI 与浏览器验收

- [ ] Ops 指挥台浅色/深色：360、600、900、1024、1280 和宽屏通过。
- [ ] 中间宽度下顶栏、导航块、总览和卡片不异常放大、裁切或重叠。
- [ ] 启动台和服务监控中的主操作在窄屏仍可见、可键盘达到。
- [ ] Windows `processKill=false` 时服务监控不显示通用红色“结束进程”按钮；启动台受管服务的停止/中止入口仍正常显示和工作。
- [ ] Windows `consoleStop=true` 时顶栏“停止”可用，确认后仅退出当前 `总控台.exe`；Controller 与受管项目继续运行，页面重启仍禁用。
- [ ] 退出总控台成功后会尝试关闭当前标签页；浏览器拒绝关闭非脚本打开的标签时，页面明确提示 `Ctrl+W`，不调用浏览器进程控制或新增页面控制 API。
- [ ] 添加、编辑、运行中停止、删除、拖拽、命令面板、日志和诊断的完整流程通过。
- [ ] 点击带端口服务的“启动”会先预留标签页，并只在受管服务实际监听后打开正确本机地址；任务、无端口服务、失败/超时启动不误开，弹窗被拦截时提示用户且端口按钮仍可手动打开。
- [ ] 模态框/抽屉具备焦点限定和返回，Tab/Shift+Tab/Escape/方向键行为正确。
- [ ] 命令面板的 combobox/listbox/option 状态能被辅助技术理解。
- [ ] 断网、HTTP 500、慢请求和乱序响应不会让轮询永久停止或用旧日志覆盖当前应用。
- [ ] 用户向上滚动阅读日志时，自动刷新不会强制拉回底部。
- [ ] `prefers-reduced-motion` 与高对比度/键盘焦点验收通过。

## 6. macOS 安装包

- [ ] 在未安装开发工具、不存在旧 `data/` 的目标 macOS 版本上完成全新安装。
- [ ] 如果交付声称“独立 App”，发行包已捆绑 Python 和所有必要文件，单独复制 `.app` 也能运行。
- [ ] 如果仍是“完整项目目录”交付，README 和安装界面已明确说明 Python 3.12 和目录关系。
- [ ] 缺少或版本不符的 Python 会显示可理解、可操作的错误，不会静默退出。
- [ ] App 具有正确的 bundle id、版本、build 号、最低系统版本和图标。
- [ ] 对外分发包已使用 Developer ID 签名、提交公证并完成 Gatekeeper 验证。

## 7. Windows W2 源码运行验收

- [ ] 在 Windows 10/11 x64 与实际 CPython 3.12 的全新隔离环境中，只安装精确锁定的 `requirements-windows.txt`，W2 全套项目/平台/controller 测试通过。
- [ ] `%LOCALAPPDATA%\LocalOps` 与 `Logs\` 完全承载配置、secret、状态和日志；项目目录、系统目录、注册表与全局 PATH 无运行期写入。
- [ ] 数据目录、配置、secret、pipe metadata 和状态文件均为受保护的当前用户 + SYSTEM ACL，继承已禁用；reparse point 数据目录或文件被 fail-closed 拒绝。
- [ ] HTTP 服务正常退出后重新启动，可重连原 controller 与仍存活的精确 Job；旧 controller/run/app identity 不被错误复用。
- [ ] controller 被强制结束或崩溃时，`KILL_ON_JOB_CLOSE` 清理其全部受管 Job 树，没有孤儿子进程。
- [ ] 忽略普通停止信号的任务会超时并保留身份，不自动升级；只有单独二次确认后发送 `force:true` 才结束同一个已验证 Job。
- [ ] Windows `nativePicker` 仅在无 UI 的 `IFileOpenDialog` 自检成功后启用；目录/脚本成功、取消、中文/空格/非 ASCII、路径不存在、类型不匹配、设备/管道/UNC/ADS/保留名与异常降级均由 mock 自动化覆盖，自动测试不会弹窗。
- [ ] Windows 实机分别点击“选择…”和“选择脚本…”，实际系统窗口可用；取消不改表单，选择工作区后触发项目识别，选择脚本生成正确引用的命令。此项必须人工验收，不得以 mock 结果代替。
- [ ] `/api/kill`、attach/`attachPid`、favicon 抓取和页面内 console restart 在 Windows 均保持 501 fail-closed，且没有按端口、名称或普通 PID 的替代路径；`/api/console/stop` 不接受目标参数，只退出当前 HTTP 进程。
- [ ] 只读进程扫描的每个候选 PID 均验证 Token SID 为当前用户；不可读 cwd 只降级局部字段，不扩大控制能力。

## 8. Windows W3 portable 验收

- [ ] 使用 Windows x64 CPython 3.12 的独立环境，只安装精确锁定的 `requirements-windows-build.txt`，从不存在的 staging 目录完成 one-dir 构建。
- [ ] 在未安装、移除或无法从 PATH 发现系统 Python 的目标 Windows 10/11 x64 机器上，解压后双击 `总控台.exe` 可启动且无持续控制台窗口。
- [ ] 最终 ZIP 分别解压到包含中文、空格和其他非 ASCII 字符的当前用户可写路径，`总控台.exe` 与独立 `LocalOpsController.exe` 均可正常启动和通信。
- [ ] 结束 HTTP EXE 后重新双击可重连原 controller 与仍存活的 Job；controller 崩溃时受管 Job 树全部清理，无孤儿进程。
- [ ] portable 中普通停止超时不会自动 force；显式 `force:true` 只终止已验证的精确 Job。原生选择器自检成功并可在无系统 Python 时打开；外部 kill/attach/favicon 和 console restart 仍返回 501，console self-stop 后 Controller/Job 存活且可重连。
- [ ] portable 运行期数据仅写入 `%LOCALAPPDATA%\LocalOps`；解压目录保持只读内容语义，ACL 与无 reparse 路径检查和 W2 相同。
- [ ] 对解压树和 ZIP 逐项扫描，确认不含 `config.json`、日志、controller secret/状态、pipe metadata、用户绝对路径、`__pycache__`、`.pyc`、缓存、临时文件、符号链接或 reparse point。
- [ ] manifest 覆盖全部文件并逐项匹配路径、大小和 SHA-256；ZIP 成员顺序、时间戳、权限与元数据符合规范；同一 staging 重复生成 ZIP 以及锁定输入下两次全新 staging 构建均字节完全一致，`.sha256` 校验通过。
- [ ] 最终验收使用解压后的 portable，而不是开发工作区或系统 Python；记录系统版本、解压路径、ZIP SHA-256 和测试产物来源。
- [ ] 交付说明明确该产物 unsigned、无安装器/自动更新/商店元数据，可能触发 SmartScreen“未知发布者”；不建议关闭系统保护，也不把本地 staging 描述为正式签名发行。

## 9. 许可、隐私与发行包内容

- [ ] `THIRD_PARTY_NOTICES.md` 中每一项的来源、版本、版权和许可与实际文件相符。
- [ ] `ASSET_PROVENANCE.md` 已覆盖发行范围内的全部字体、Logo、favicon、App Icon 和插画，当前文件 SHA-256 与台账一致。
- [ ] 发行范围内不存在状态为 `BLOCKED` 或 `TO_REPLACE` 的素材；`REVIEW_REQUIRED` 项已有本次发布负责人的书面结论。
- [ ] 发行包只包含台账中已登记的字体；系统字体栈不以字体文件形式捆绑。
- [ ] Logo、favicon 与 App Icon 来自同一获准发布的品牌主源，原始设计、导出过程、小尺寸验收和授权范围均已归档。
- [ ] AI 生成品牌图已记录生成操作人/法律主体、平台/可得模型信息、生成日期、原始输出及校验值、修改过程、当次适用条款和再分发结论；无法补齐者保持 `REVIEW_REQUIRED` 并阻止公开发行，或已替换。
- [ ] 发行包不包含旧 `data/`、任何用户 Application Support/Library Logs 数据、`tmp/`、`__pycache__/`、`.DS_Store`、本地虚拟环境或覆盖率文件。
- [ ] 发行包不包含个人绝对路径、shell 命令、PID、run token、日志或用户图标。
- [ ] README、Issue/PR 模板、示例 JSON、截图和录屏中的用户名、主目录和真实服务信息均已脱敏。
- [ ] 用解压后的最终产物而不是开发工作区完成了验收。

## 10. 交付与回滚凭证

- [ ] 生成发行包 SHA-256：`________________________________________`
- [ ] 发行包字节数：`____________`
- [ ] 最终解压/安装/启动/停止验收记录已归档。
- [ ] 上一版本产物、校验值和兼容数据备份仍可用。
- [ ] 已创建并验证版本 Tag，Tag 指向与发行包一致的 commit。
- [ ] 发行说明包含：主要变更、破坏性变更、升级步骤、已知问题、回退步骤和校验值。

## 签字

- 开发验收：`____________`  日期：`____________`
- 安全验收：`____________`  日期：`____________`
- 设计/UI 验收：`____________`  日期：`____________`
- 发布批准：`____________`  日期：`____________`
