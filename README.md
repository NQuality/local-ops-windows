![项目 banner](banner.png)

# 总控台

> Windows W3 提供 unsigned、one-dir 的 portable 测试交付路径：解压后双击
> `总控台.exe`，无需预装系统 Python。它保留独立本地 controller 与 Job
> Object 架构；Windows 原生选择器只返回用户主动选择并校验后的本地路径，
> 页面可以安全退出当前 `总控台.exe`，但外部进程结束、认领、页面重启和 favicon
> 抓取仍 fail closed。macOS 的
> 既有控制与零默认运行依赖保持不变。

**Release Candidate · 源码候选**

总控台是一个以 macOS 完整功能为主、并提供 Windows W3 portable 测试交付与源码运行的本地服务与批处理任务工具。它把常用项目命令、长期服务和一次性批处理任务集中到本地网页中；macOS 后端保持 Python 3 标准库零依赖，Windows 用独立锁定的条件依赖完成监控和受控 Job 生命周期。前端是无构建、无 CDN 的原生 HTML/CSS/JavaScript。

> 当前版本为候选版本，仍需完成真实平台验收、素材凭证复核、Git/Tag 以及 macOS 签名公证；`总控台.app` 目前不是可单独复制的自包含应用，也不代表已经完成正式发行。

总控台只服务当前计算机和当前用户，不是远程运维、多人协作或公网管理面板。它能够以当前用户权限执行保存的 shell/cmd 命令；不要将监听地址、反向代理、SSH 隧道或端口映射暴露到不受信任的网络。

## 目录

- [功能](#功能)
- [界面预览](#界面预览)
- [系统要求](#系统要求)
- [安装](#安装)
- [运行](#运行)
- [使用](#使用)
- [数据、隐私与备份](#数据隐私与备份)
- [升级](#升级)
- [卸载](#卸载)
- [安全边界](#安全边界)
- [故障排查](#故障排查)
- [开发](#开发)
- [发布](#发布)
- [参与贡献与安全](#参与贡献与安全)
- [许可与第三方素材](#许可与第三方素材)

## 功能

- 每 2 秒查看当前用户的本地监听服务、CPU、内存和运行时长。
- 保存常用服务或批处理任务，集中启动、停止、重启、查日志和诊断。
- Docker Compose 服务通过本机引擎的结构化配置、容器标签与发布绑定核实端口；支持直接的 `docker compose … up`（含 `-f`、`-p`、`--project-directory`、`--env-file`、`--profile`）。复杂 Shell 包装、远程引擎或不匹配的旧目录容器会明确提示无法确认，不按端口猜测归属。停止只处理核实后的容器 ID，保留容器卷和数据。
- 在当前页面会话中发现新出现的、尚未管理的监听端口，可直接加入启动台或忽略隐藏。
- 运行前检查工作目录、脚本和运行时；明确失效时直接给出修复入口，不必先失败一次。
- 从项目文件夹识别常用启动命令，但不安装依赖、不执行项目代码。
- Windows 可用系统文件夹/文件窗口选择工作区或启动脚本；选择本身只返回路径，不读取或执行文件。
- 通过运行 token、进程组和当前 UID 联合识别受控进程，不会因端口相同就杀死外部进程。
- Ops 指挥台单一主题：深空蓝黑/雾灰双色，左侧导航轨、KPI 概览卡、实时动态侧栏，浅色、深色和跟随系统。
- 全局命令面板可直接添加服务或批处理任务；启动台卡片支持鼠标拖拽和键盘排序。

## 界面预览

以下截图使用脱敏演示数据，不包含真实用户名、目录、命令或服务信息。

| 启动台 | 服务监控 |
| --- | --- |
| ![Ops 指挥台 · 启动台](docs/screenshots/ops-launchpad.jpg) | ![Ops 指挥台 · 服务监控](docs/screenshots/ops-services.jpg) |

## 系统要求

- macOS 12 或更高版本，Python 3.12；macOS 运行时仅使用标准库和系统自带的 `ps`、`lsof`、`osascript`。
- 或 Windows 10/11 x64；portable 包自带 Python 运行时，不要求系统 Python。源码开发仍需要 Python 3.12 和精确锁定的 `requirements-windows.txt`。
- Safari、Chrome 或其他支持 ES Modules 的现代浏览器。

`VERSION` 是项目版本的唯一权威来源。候选版本的 SemVer 预发布后缀保留在
`VERSION` 和 API 展示中；macOS `CFBundleShortVersionString` 只写对应的三个数字
部分，`CFBundleVersion` 每次候选构建递增。当前 `1.1.0-rc.1` 因此映射为
`CFBundleShortVersionString=1.1.0`、`CFBundleVersion=101`。项目检查器会拒绝三段
版本不一致或把预发布后缀写入 marketing version 的情况。

## 安装

### Windows portable（本地验证 staging，非正式发行）

将测试 ZIP 完整解压到当前用户可写目录（中文和空格路径均支持），保持
`总控台.exe`、`LocalOpsController.exe`、`_console/` 与 `_controller/` 的相对
结构，然后双击 `总控台.exe`。入口为 windowed EXE：不会保留终端窗口，会在
`127.0.0.1:9600–9609` 启动后打开浏览器；重复双击会发现同一数据目录锁并安全
退出（能识别既有端口时会打开原窗口）。

它不需要管理员权限、不会写注册表/系统目录/全局 PATH，也不会安装启动项。所有
配置、日志、controller secret、pipe metadata 与运行状态仍在
`%LOCALAPPDATA%\LocalOps`；关闭浏览器不会停止 HTTP server 或 controller。
结束 HTTP EXE 后再次双击会重连同一 controller 和仍存活的 Job；controller
自身崩溃则由 `KILL_ON_JOB_CLOSE` 结束其受管进程树。

此路径当前只允许由 `tools/build_windows_portable.py` 生成本地 staging/test ZIP，
不等同于签名、安装器、自动更新或正式发行包。

#### Windows portable 使用与安全边界

1. 将 ZIP **完整解压**到当前用户可写的位置（支持中文、空格和其他非 ASCII
   路径），保持 `总控台.exe`、`LocalOpsController.exe`、`_console/` 和
   `_controller/` 的相对结构不变。
2. 双击 `总控台.exe`。它是 windowed 入口，会在本机回环地址启动并打开浏览器；
   不需要系统 Python，也不会留下持续显示的终端窗口。关闭浏览器不会停止总控台。
3. 此 portable 故意保持 **unsigned**。Windows/SmartScreen 或下载来源标记可能
   显示“未知发布者”或阻止运行；只应在你已核对来源、SHA-256 和本地测试范围后，
   以自己的风险选择“仍要运行”。本项目不建议也不要求关闭系统级安全保护，且不
   把本地 staging 描述为可对外分发的正式版本。

用户数据不在解压目录：配置、`config.json.bak`、图标、controller secret 和运行
状态位于 `%LOCALAPPDATA%\LocalOps`，日志位于其 `Logs\` 子目录。备份前先停止
总控台及受管应用，再复制整个 `%LOCALAPPDATA%\LocalOps` 目录到受保护位置；其中
可能包含本地绝对路径、命令和日志，不能随 ZIP 或故障报告传播。卸载时先停止受管
应用，删除解压目录；确认不再需要数据后，再由用户手动删除
`%LOCALAPPDATA%\LocalOps`。程序不写注册表、系统目录、全局 PATH 或启动项。

Windows 的原生选择器经 `IFileOpenDialog` 自检后启用，只接受 `dir` / `script`
两种固定动作，只返回用户主动选择且经存在性、绝对路径、文件类型和特殊路径校验的
本机路径；它不读取目录或文件内容、不上传文件、不执行脚本，也不会自动启动项目。
自检失败时按钮禁用并显示真实原因，手动输入仍可使用。Windows 继续只读展示外部
进程，且不会提供任意外部进程的 kill、attach/attachPid、favicon 抓取或页面内
console restart；这些入口保持 501 fail-closed。顶栏“停止”只让当前 HTTP/
`总控台.exe` 正常退出，不退出 `LocalOpsController.exe`，也不停止受管项目。仅由总控台新启动并进入精确
Job 的 service/task 才能由 controller 安全地停止、重启或强制结束。

这里的 staging 是本机验收产物：它不含安装器、签名、自动更新、商店发布元数据或
正式发行包承诺，不能上传或当作对外发布物。

### macOS 源码候选（完整项目目录）

总控台以完整项目目录运行，`总控台.app` 是项目内启动器，不是可以单独复制的自包含应用。

1. **下载并解压**：将发行 zip 解压到一个你有读写权限的位置（如 `~/Applications` 或文稿下的固定目录）。解压后请保持目录结构完整，不要单独移动 `总控台.app`。
2. **确认 Python 3.12**：在「终端」运行：

   ```bash
   python3 --version
   ```

   显示 3.12 或更高即可。未安装或版本过低时，到 <https://www.python.org/downloads/> 下载官方 macOS 安装包，按向导安装一次即可（之后不再需要操作）。
3. **首次打开（未签名应用，二选一）**：
   - 图形方式：在 `总控台.app` 上**点右键 → 打开**，在弹窗中再点「打开」。只需做一次。
   - 命令行方式（等价，适合批量或远程）：

     ```bash
     xattr -dr com.apple.quarantine "总控台.app"
     ```

     之后即可正常双击。这是 macOS 对互联网下载应用的常规隔离提示，不是程序损坏。

## 运行

在 macOS 完整项目目录中，启动总控台有且只有三种方式，效果相同，按习惯选择：

| 方式 | 操作 | 适用场景 |
| --- | --- | --- |
| 双击应用 | 双击 `总控台.app` | 日常使用。后台运行，无 Terminal 窗口和 Dock 图标 |
| 双击脚本 | 双击 `start.command` | 想在 Terminal 里看实时输出 |
| 命令行 | `python3 server.py` | 调试、脚本化或远程 SSH 启动 |

命令行还有两个可选参数：

```bash
python3 server.py --no-browser        # 只启动服务，不自动打开浏览器
python3 server.py --preferred-port 9603  # 在 9600-9609 内指定优先端口
```

Windows 源码运行：

```powershell
python -m pip install -r requirements-windows.txt
python server.py
```

Windows 默认数据目录为 `%LOCALAPPDATA%\LocalOps`。启动时会分别自检独立 named-pipe 控制器与原生文件选择器；控制器成功后只启用新启动应用的 `start/stop/restart`、安全更新和删除，选择器成功后启用“选择…”和“选择脚本…”。任一能力不可用时对应按钮会预先禁用并显示原因，手动填写与只读监控仍可工作。

启动后程序只绑定 `127.0.0.1`，从 9600 起尝试端口，被占用则递增（最多 10 个），并自动打开浏览器。命令行参数、环境变量（`CONSOLE_DATA_DIR` / `CONSOLE_LOG_DIR`）见下文“数据、隐私与备份”。

**实际地址在哪里看**：顶栏「重启 :9600」按钮上直接显示当前端口；或看终端输出 / `~/Library/Logs/总控台/console.log`。浏览器手动访问 `http://127.0.0.1:端口号/` 即可。

**停止与重启**：macOS 顶栏「重启 / 停止」控制网页服务；Windows 顶栏「停止」只正常退出当前 `总控台.exe`，页面重启仍关闭。退出成功后页面会请求浏览器关闭当前标签；由地址栏、书签或 EXE 打开的标签可能被浏览器安全策略拒绝自动关闭，此时页面明确提示按 `Ctrl+W`。停止 HTTP server **不会**停止启动台里已经运行的应用：macOS 用独立进程组，Windows 由独立控制器继续持有 Job；下次双击 `总控台.exe` 会安全重连。日常无需退出 `LocalOpsController.exe`；它自身退出或崩溃时，Windows Job 的 KILL_ON_JOB_CLOSE 会结束其应用树，防止孤儿。

## 使用

打开页面后，左侧是导航轨，右侧是信息栏；所有数据每 2 秒自动刷新。

### 启动台（管理你的服务与任务）

- **添加服务/任务**：点「+ 添加服务」卡片或页头快捷按钮。选择工作区文件夹后会自动识别项目类型（Node/pnpm、Hexo/Hugo、Django/FastAPI、Go、Rust、静态站点等）并给出候选命令；也可以「选择脚本」或完全手动填写。`service` 是长期服务（带端口语义），`task` 是有明确结束时间的批处理（强制无端口）。
- **卡片**：大按钮启动/停止（任务是运行/中止）；带配置端口的服务会在确认端口已监听后自动打开新的本机网页标签，若浏览器拦截弹窗则给出提示。批处理任务、无端口服务、启动失败或端口未就绪不会误开页面；端口按钮仍可随时手动打开。受控 WSL 启动器的本机 `wslrelay.exe` 转发端口会显示为「WSL 转发已就绪」并可打开；它只用于导航，绝不会被当作可停止或可认领的受管进程。右侧一排小按钮（复制链接/日志/诊断/重启/编辑/删除）常显。Windows 普通停止失败时才会提供单独确认的 Job force stop，绝不自动从正常停止升级。运行中显示端口与时长；配置失效会直接标出原因并禁用启动。
- **筛选**：每个分区右上角可按 全部/运行中/已停止/异常（任务为 全部/运行中/成功/失败/已取消）过滤，点按即时切换。
- **排序**：鼠标拖拽，或聚焦卡片后按空格进入键盘排序（方向键移动，空格确认）。
- **批量停止**：右侧「快捷操作」里可一键停止全部运行中的应用（有确认框，逐个安全停止，绝不按端口杀进程）。

### 服务监控（看这台计算机在跑什么）

- **概览卡**：在线服务/后台应用/总 CPU/总内存（带最近一分钟负载曲线）/端口警告/最后更新。
- **服务表格**：每个服务的 PID、端口、目录、负载、时长、状态，以及启动者徽标。macOS 可认领/结束经校验的当前用户进程；Windows W2 仍不认领或结束任意外部进程，因此不显示通用“结束进程”按钮，只读展示、置顶和隐藏保持可用。由总控台启动的服务请回到启动台卡片中停止。
- **发现新端口**：页面打开期间新出现的监听端口会单独提醒，可一键「加入启动台」（自动识别项目并原子认领进程）、「忽略并隐藏」或「暂时关闭」。
- **后台与已隐藏**：系统/GUI 应用进程默认折叠在「应用后台」；被隐藏的服务可随时恢复。
- **关注的进程**：输入关键字（如 `ffmpeg`）回车，匹配进程实时列出。

### 日志中心（⌘J）

导航轨「日志中心」或快捷键 ⌘J（⌘L 是浏览器保留键）：所有应用按运行中优先排列，点开任意一行看实时日志；底部固定总控台自身日志入口。

### 设置中心

导航轨齿轮：任务完成通知开关（系统通知，切走页面也能收到）、外观三态（自动/浅色/深色）、版本/端口/工作目录/数据目录信息。

### 命令面板（⌘K）

全局搜索并执行：添加服务/任务、启动/停止/重启任意应用、打开页面、查看日志、切换视图、开关任务通知、查看总控台日志等，全键盘操作。

### 使用要点

- 红色按钮会结束进程或删除应用，需要二次确认。
- 批处理任务自然退出 `0` 表示成功，其他非零退出码表示失败；脚本内部用户主动取消请退出 `130`（显示为「已取消」）；总控台按钮主动中止单独显示为「已中止」。
- 选择批处理脚本时，总控台只保存脚本的绝对路径和生成的执行命令，不会复制或托管脚本内容。脚本移动、改名或删除后，任务会失效；建议将个人脚本放在长期稳定、会单独备份的自动化目录中。
- 停止总控台不会自动停止已启动的独立服务；配置里的应用、图标、关注关键字和隐藏/置顶标记都会保留。

### 批处理退出码约定

任务自然退出 `0` = 成功，其他非零 = 失败；脚本内部用户主动取消请退出 `130`（显示为「已取消」而非失败）；总控台按钮中止显示为「已中止」。Python 用 `raise SystemExit(130)`，Shell 用 `exit 130`，Node.js 设 `process.exitCode = 130`。此约定只用于 `task`，长期服务仍按普通退出处理。

### 新端口发现的基线规则

「服务监控」只提醒**页面打开后新出现**、尚未纳入启动台的本地服务。首次载入、页面从后台恢复、断线重连或总控台重启后的第一份状态只用于建立静默基线，不会把已有端口全部弹一遍。「忽略并隐藏」写入配置并可恢复；「暂时关闭」只影响当前页面会话。

## 数据、隐私与备份

运行数据与程序目录分离，默认放在 macOS 用户资料库：

| 路径 | 内容 | 备份建议 |
| --- | --- | --- |
| `~/Library/Application Support/总控台/config.json` | 应用命令、本地路径、端口、标记和运行识别信息 | 必须 |
| `~/Library/Application Support/总控台/config.json.bak` | 上一份已知良好的配置 | 必须 |
| `~/Library/Application Support/总控台/icons/` | 用户上传的图标和站点图标 | 按需 |
| `~/Library/Logs/总控台/` | 应用与总控台运行日志 | 通常不需 |

Windows 对应为 `%LOCALAPPDATA%\LocalOps\config.json{,.bak}`、`icons\` 和 `Logs\`。数据目录、认证 secret、控制器状态和日志使用受保护的当前用户 + SYSTEM ACL，并拒绝 reparse 路径；认证 secret 不进入 API 或前端。

macOS 目录权限会收紧为 `0700`，配置、图标和日志文件为 `0600`；Windows 则以上述受保护 ACL 实现对应的当前用户 + SYSTEM 边界。这些文件仍可能含个人路径、完整 shell 命令和日志内容；不应进入 Git，也不应随发行包或故障报告对外传播。

### 旧版数据首次迁移

如果新目标目录尚不存在，首次启动会将项目内旧 `data/config.json{,.bak}` 和 `data/icons/` 安全复制到 Application Support，将 `data/logs/` 复制到 Library Logs。迁移使用临时目录后原子落位，并且：

- 旧 `data/` 始终保留，不会自动删除。
- 目标已存在时绝不覆盖或合并，避免把更新的用户数据换回旧版。
- 符号链接和非普通文件不会被复制。
- 显式设置 `CONSOLE_DATA_DIR` 或 `CONSOLE_LOG_DIR` 时，对应目录不执行旧数据自动迁移。

需要自定义路径时：

```bash
CONSOLE_DATA_DIR="/private/path/console-data" \
CONSOLE_LOG_DIR="/private/path/console-logs" \
python3 server.py
```

自定义值必须是非空的绝对路径，并指向总控台专用的非符号链接子目录；不要直接填 `/`、用户主目录或项目根目录。

### 备份

1. 不再执行新的启动、停止或编辑操作。
2. 停止总控台。
3. 将 `~/Library/Application Support/总控台/` 复制到受保护的备份目录。
4. 记录当前 `VERSION`，以便恢复时匹配配置格式。

### 恢复

1. 确保总控台已停止，并另存当前 `~/Library/Application Support/总控台/`。
2. 将备份中的 `config.json` 和 `icons/` 复制回对应位置，权限分别设为 `0600` 和 `0700`。
3. 重新启动，逐项确认命令、工作目录和端口。

如果主配置损坏，程序会验证 `config.json.bak` 并恢复主文件。如果两份都不可用，服务进入只读保护状态，不会用空配置覆盖它们。`config.json.bak` 保留的是每次修改之前的上一份良好配置，而不是主文件的同内容副本。

## 升级

1. 阅读 `CHANGELOG.md`，确认是否有配置或平台变更。
2. 停止总控台并完整备份 `~/Library/Application Support/总控台/`。
3. 用新版本替换程序文件；用户数据保持在 Library 目录中。
4. 运行 `make check`。
5. 启动后检查应用数量、主题、关注关键字和一个可控服务的完整启停。

配置包含 `schemaVersion`，启动时逐版执行显式、幂等迁移。新程序不会静默降级它不认识的更高 schema；回退程序时仍应同时恢复与该版本匹配的数据备份。

## 卸载

1. 如果不希望已启动的服务继续运行，先在启动台逐个停止它们。
2. 停止总控台。
3. 按需导出 `~/Library/Application Support/总控台/` 备份。
4. 将整个项目目录移到废纸篓。
5. 确认不再需要数据后，手动删除 `~/Library/Application Support/总控台/` 和 `~/Library/Logs/总控台/`。

程序不会安装系统启动项，卸载时也不会自动删除用户数据。

## 安全边界

总控台不是多用户服务器或远程管理面板。它能以当前操作系统用户的权限执行你保存的命令，因此：

- 只添加你已检查且信任的命令和工作目录。
- 不要将服务绑定到 `0.0.0.0`，不要通过反向代理、SSH 隧道或端口映射对外暴露。
- 不要在共享或不受信任的用户账户中运行。
- 不要把 Application Support 中的 `config.json`、Library Logs 日志或故障截图未经脱敏就上传。
- 本地回环绑定只是第一层边界，不能替代写接口的 Host/Origin/控制令牌防护。发布验收时必须执行 `RELEASE_CHECKLIST.md` 中的安全项。

## 故障排查

### 双击后没有界面

- 确认 `python3 --version` 可用且符合要求。
- 查看 `~/Library/Logs/总控台/console.log`。
- 用 `python3 server.py` 从终端启动，直接查看错误。
- 不要单独移动 `总控台.app`；它必须保持在项目根目录。

### 9600 打不开

程序可能已选择 9601–9609。查看终端输出或 `~/Library/Logs/总控台/console.log` 中的实际地址。服务可访问时，`GET /api/health` 会返回程序版本、配置 schema 和降级原因，且不会执行 `ps/lsof` 扫描。

### 应用启动失败

- 先打开该应用的日志和“启动诊断”。
- 确认工作目录仍然存在、命令可在普通 shell 中运行。
- 检查启动瞬间配置端口是否正被其他进程占用；不同项目允许保存相同的常见开发端口。
- Finder 启动的应用不会读取你的 shell 配置；总控台会补入常用 Node/Homebrew 路径，但非标准安装仍可能需要显式绝对路径。

### 配置丢失或损坏

停止总控台，保留当前 `config.json`，然后按上文“恢复”流程使用已知良好的 `config.json.bak` 或离线备份。

## 开发

macOS 运行时无第三方 Python 依赖；Windows 源码运行依赖精确锁定的 psutil/pywin32。W3 portable 构建额外使用独立锁定的 `requirements-windows-build.txt`（PyInstaller one-dir 及其闭包），不进入 macOS 默认依赖。重新生成品牌图标派生文件或图标库时需要开发依赖：

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-dev.txt
```

主要目录：

```text
server.py                 Python 标准库后端
localops_platform/        macOS/Windows 窄平台层与 Windows W2 控制器
static/                   原生前端、主题、品牌、图标和字体
tests/                    后端、前端契约、发布与交付检查
tools/gen_brand_assets.py 从品牌主图生成 favicon 与 macOS App Icon
tools/gen_icons.py         由 vendored SVG 生成 icons.js
tools/check_project.py     统一的只读项目检查
tools/build_windows_portable.py Windows one-dir 本地 staging/ZIP 构建与审计
data/                      旧版运行数据（仅首次迁移源，不进 Git/发行包）
```

### 检查

提交前的权威命令是：

```bash
make check
```

它会检查 Python/JavaScript/Bash/plist/JSON 语法、版本一致性、主题和资源引用、生成的图标是否同步，并显式发现和运行测试。测试数量为 0 时会失败，不会出现“0 tests 也算通过”。

只运行后端测试：

```bash
make test
# 等价的显式命令：
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

正式发布前还应运行：

```bash
make release-check
```

它会额外检查 Git 状态和不应进入发行范围的文件；不会代替 `RELEASE_CHECKLIST.md` 中的人工验收。

Windows portable staging 只能在 Windows CPython 3.12 的隔离环境中构建：

```powershell
python -m pip install -r requirements-windows-build.txt
python tools/build_windows_portable.py --staging-dir "$env:TEMP\总控台 W3 staging"
$env:LOCALOPS_PORTABLE_STAGE = "$env:TEMP\总控台 W3 staging"
python -m unittest tests.test_windows_portable -v
```

脚本拒绝既有 staging 目录、缺失资源、敏感/运行时文件、符号链接、用户绝对路径和
非规范 ZIP；它固定 PyInstaller 构建的 hash seed 与 PE 时间戳，验证同一 staging
重复生成的 ZIP，并要求锁定输入下的两次独立构建可作字节比较。它只输出测试性质的
one-dir staging、manifest、ZIP 与 SHA-256，不会调用 `build_release.py` 或创建正式
发行物。

### 重新生成资源

```bash
make generate-icons
make generate-brand
make check
```

`static/icons.js` 是生成文件，不应手工修改。`generate-brand` 以 `static/assets/console-app-icon.png` 为主源，需要 macOS 自带的 `iconutil`。重新生成品牌图标后，只提交预期的差异，并同步更新 `ASSET_PROVENANCE.md` 的 SHA-256。

## 发布

请按 `RELEASE_CHECKLIST.md` 逐项验收。一个可对外交付的版本至少需要：

- 与根目录 MIT 许可证一致的版权信息，以及全部第三方素材和项目图像的来源、许可与授权凭证。
- 干净、可追溯的 Git commit 和带签名版本 Tag。
- 通过 `make release-check` 和人工 UI/安全/升级/回滚验收。
- 不含任何项目内旧 `data/`、用户 Library 数据、日志、绝对路径、token 或缓存的发行包。
- 针对目标 Mac 的签名、公证、完整性校验、全新安装和回退证据。

## 参与贡献与安全

- 提交代码前请阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md)，并运行 `make check`。
- 行为规范见 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。
- 安全问题不要作为普通公开 Issue 披露；报告方式和脱敏要求见 [`SECURITY.md`](SECURITY.md)。
- 新增或替换字体、图标、插画等素材时，必须同步更新 [`ASSET_PROVENANCE.md`](ASSET_PROVENANCE.md) 和 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。

## 许可与第三方素材

本项目是基于上游开源项目 [laogou717/local-ops](https://github.com/laogou717/local-ops)（macOS 原版，MIT）改造的 Windows 适配版；根目录 [`MIT License`](LICENSE) 保留了上游的版权声明与许可原文，Windows 适配等新增内容的来源与改动说明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 的「项目来源与上游关系」章节。项目自有代码和文档采用 MIT；Lucide、Geist Mono 以及项目生成图像等素材可能适用各自的许可或发布限制，不因根目录 MIT 许可证而自动改变，详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 与 [`ASSET_PROVENANCE.md`](ASSET_PROVENANCE.md)。
