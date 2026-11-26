# 总控台 (Console)

本地服务监控与快速启动控制台。macOS 运行时保持 **Python 3 标准库零依赖**；Windows W2 通过独立锁定的 `requirements-windows.txt` 条件依赖提供只读监控，并由独立本地控制器安全管理总控台新启动的 service/task。前端仍为无构建原生实现。macOS 推荐双击 `总控台.app` 后台运行（不显示 Terminal/Dock）；`start.command` 保留为终端调试入口。

## 结构

- `server.py` — 单一后端产品入口（Python 3.12）；macOS 仅标准库，Windows W2 通过窄平台层与独立控制器使用条件依赖
- `localops_platform/` — 窄平台适配层；`macos.py` 保留 ps/lsof/flock/UID/PGID 语义，`windows.py` 提供 Token SID、受保护 ACL、LockFileEx、psutil 只读扫描与原生选择器能力自检，`windows_picker.py` 以固定参数调用 Windows `IFileOpenDialog`；`windows_job.py` 用 `PROC_THREAD_ATTRIBUTE_JOB_LIST` 在创建时原子加入 Job，`windows_controller.py` 是持有 Job 句柄的单实例、HMAC 认证 named-pipe helper。产品/API 仍在同一 `server.py`
- `localops_platform/compose.py` — 标准库 Docker CLI 适配：解析明确的 Compose up 命令，以本机引擎、解析后的项目名、工作目录/配置文件标签和实际 TCP 发布绑定验证容器及端口；后台查询总预算 6 秒，缓存刷新 2 秒、超过 8 秒失效。停止仅针对重新核实的精确容器 ID，不移除容器、网络或卷。
- `requirements-windows.txt` — Windows Python 3.12 条件运行依赖，精确锁定；不进入 macOS 默认运行依赖
- `requirements-windows-build.txt` / `tools/build_windows_portable.py` — W3 独立精确锁定 PyInstaller one-dir 本地 staging 构建；生成 `总控台.exe` 与独立 `LocalOpsController.exe`，不生成正式发行包。`localops_platform/windows_portable.py` 仅提供两个 frozen 入口，产品 API 仍由同一 `server.py` 提供
- `static/index.html` / `static/app.js`（入口）/ `static/js/{core,launchpad,services,overlays,picker,ports,start_navigation,console_control,widgets}.js`（原生 ES Modules，无构建）/ `static/icons.js` — 前端（原生，禁框架/CDN/构建）；`core.js` 承载工具/API/浮层/状态/主题注册，`launchpad.js` 卡片+拖拽+诊断+启动台 KPI/分区过滤，`services.js` 表格+监控 KPI 火花线，`overlays.js` 模态+抽屉，`picker.js` 承载跨平台路径与选择结果纯函数，`ports.js` 端口归一化纯函数，`start_navigation.js` 承载启动服务后预留标签页、等待端口就绪与安全跳转的纯行为，`console_control.js` 独立计算总控台重启/自停止能力和跨平台启动器名称，`widgets.js` 右侧信息栏（实时动态/告警、TOP5、小贴士、快捷操作）与导航轨状态；模块间用 `window.__poll` 共享轮询入口
- 布局 v2：左侧 `.rail` 图标导航轨（启动台/服务监控视图切换 + 日志中心/设置中心弹层入口）+ 顶栏 + 内容/右侧信息栏双栏网格（≤1280px 侧栏下沉到底部、≤900px 导航轨隐藏）；结构样式集中在 `static/base.css` 末尾「布局 v2」段（主题令牌驱动），主题包负责视觉皮肤
- `static/themes/` — **单一主题**：当前仅内置 `ops`（指挥台，`DEFAULT_UI_THEME` 常量指定并在清单中固定排首位）。`{id}.css` 整包样式 + `{id}.json` 清单（`id/name/author/desc/colors[]`）的注册机制保留：`GET /api/state` 返回 `themes` 与 `uiTheme`；`POST /api/ui/theme {theme}` 校验 id 后落盘。产品不提供主题选择界面（已随多主题一并移除），深浅色切换仍保留。
- `static/fonts/GeistMono-Variable.woff2` — vendored 数据/代码字体；中文与正文使用 macOS 系统字体栈；`static/icons/*.svg` — Lucide 图标源文件（vendored）；`tools/gen_icons.py` — 由 svg 重新生成 `icons.js`（勿手改 icons.js）
- `static/assets/` — 品牌素材：`console-app-icon.png` 为 App Icon 主图，`brand-mark.png` 为顶栏标识；`favicon-32.png` / `favicon.ico` / `apple-touch-icon.png` 与 `.app` 内 `AppIcon.icns` 由 `tools/gen_brand_assets.py` 生成
- `~/Library/Application Support/总控台/config.json`（Windows 为 `%LOCALAPPDATA%\LocalOps\config.json`）— 用户配置；`icons/` 为应用图标。macOS 使用 0700/0600，Windows 使用受保护的当前用户 + SYSTEM ACL
- `~/Library/Logs/总控台/{appId}.log`（Windows 为 `%LOCALAPPDATA%\LocalOps\Logs\{appId}.log`）— 应用启动日志；`console.log` 为 `.app` 启动日志，Windows 控制器日志为 `controller.log`
- `data/` — 旧版项目内数据，仅在新目标不存在的首次启动中复制迁移；保留不删除
- `start.command` — macOS 双击启动脚本（chmod +x）
- `总控台.app` — macOS 无终端窗口启动器（`LSUIElement` 后台应用；内部直接启动 `server.py`，输出写入 `~/Library/Logs/总控台/console.log`）

## 运行

`python3 server.py` → 绑定 `127.0.0.1`，端口从 **9600** 起尝试，被占则 +1（最多 10 个）。启动后自动打开浏览器。`/favicon.ico` 返回统一品牌图标。双击 `总控台.app` 会先识别同目录的现有总控台，可直接打开或安全重启，不需要用户输入命令，也不会出现 Terminal 窗口。

Windows W2：Python 3.12 安装 `requirements-windows.txt` 后运行 `python server.py`。默认数据目录为 `%LOCALAPPDATA%\LocalOps`，日志位于其 `Logs` 子目录。控制器自检成功时仅启用 `appControl` 与 `managedProcessIdentity`，支持由总控台新启动的 service/task 的 start/stop/restart、`stopBeforeUpdate` 与安全删除；控制器不可用时二者自动降级关闭。Windows `IFileOpenDialog` 自检成功时独立启用 `nativePicker`，只返回用户主动选择且经验证的本机绝对目录/普通文件路径；失败时按钮禁用并显示 `capabilityReasons.nativePicker`，手动填写仍可用。Windows 独立启用 `consoleStop`，仅允许页面让当前 HTTP/`总控台.exe` 正常退出；独立 controller 与受管项目继续运行并可在下次启动时重连。页面重启、任意外部进程 kill、attach/`attachPid` 和 favicon 抓取仍固定关闭并返回 501。

Windows W3 portable：只接受 unsigned PyInstaller **one-dir** 本地 staging。用户解压后双击 `总控台.exe`（windowed，无持续控制台窗口）即可使用内置 Python 运行时；其同级 `LocalOpsController.exe` 是明确、独立的 controller 入口，绝不在 frozen 包中使用 `sys.executable -m`。二者资源分别位于 `_console/` / `_controller/`，运行期仍只写 `%LOCALAPPDATA%\LocalOps`（或显式测试覆盖），不会写解压目录、系统目录、注册表或 PATH。HTTP 死亡后 controller/Job 必须可重连；controller 关闭时 KILL_ON_JOB_CLOSE 必须清理树。

## API 契约（全部 JSON；icon 上传为原始字节）

### `GET /api/state` — 前端唯一轮询接口
```json
{
  "services": [{
    "key": "python3.12:8791", "instanceKey": "54252:8791",
    "pid": 54252, "name": "python3.12", "port": 8791,
    "cwd": "/Users/example/xx项目", "project": "xx项目", "cmd": "python3 app.py",
    "cpu": 0.3, "mem": 1.2, "uptimeSec": 7980,
    "group": "mine", "pinned": false, "hidden": false, "promoted": false,
    "appId": null, "appName": null,
    "origin": {"label": "Codex", "icon": "bot"}
  }],
  "watched": [{"pid": 1, "name": "ffmpeg", "cmd": "...", "cpu": 0.0, "mem": 0.5, "uptimeSec": 60, "keyword": "ffmpeg"}],
  "apps": [{
    "id": "a1b2c3d4", "name": "我的博客", "command": "python3 -m http.server 8080",
    "cwd": "/path", "port": 8080, "emoji": "🚀", "glyph": "rocket", "icon": "/icons/a1b2c3d4.png",
    "kind": "service", "attached": false,
    "running": true, "pid": 1234, "uptimeSec": 120,
    "listening": true, "portOccupied": false, "portOccupiedPid": null,
    "portConflict": false, "portConflictApps": [],
    "lastExit": {"status": "succeeded", "code": 0, "at": 1700000000, "startedAt": 1699999998750, "durationSec": 1.25},
    "health": {"status": "ok", "blocking": false, "issues": []},
    "favicon": "/icons/fav-a1b2c3d4.png",
    "ports": [8080],
    "listening": true, "portOccupied": false, "portOccupiedPid": null,
    "portOwner": null, "portConflict": false, "portConflictApps": []
  }],
  "watchedKeywords": ["ffmpeg"],
  "consolePort": 9600, "consolePid": 123, "consoleCwd": "/path/to/总控台",
  "platform": {"id": "windows", "name": "Windows"},
  "capabilities": {"appControl": true, "managedProcessIdentity": true, "nativePicker": true, "consoleControl": false, "consoleStop": true},
  "capabilityReasons": {},
  "version": "1.1.0-rc.1", "schemaVersion": 2,
  "degraded": false, "degradedReasons": []
}
```
- `GET /api/health` — 不运行 `ps/lsof` 的轻量健康检查，返回 `status/version/schemaVersion/degraded/issues/config`
- `group`: `"mine"` | `"background"`；`icon`/`emoji`/`port`/`cwd`/`project`/`appId`/`appName`/`lastExit` 可为 `null`
- `lastExit`：最近一次退出结果。任务状态为 `succeeded`（exit 0）/`canceled`（脚本主动 exit 130）/`failed`（其他自然退出）/`stopped`（总控台中止，code=null）；旧数据可能只有 `code/at`，API 输出时会兼容推导但不改写磁盘。批处理启动时保留上一次完成历史，自然退出或中止后覆盖
- `health`：每次状态读取时只读检查配置，返回 `status: ok|error|unknown`、`blocking` 与 `issues[{kind,severity,title,detail,fix,action}]`。明确缺失的 cwd、脚本或运行时会阻止启动；复杂 Shell 命令无法静态判断时为 unknown，不阻止运行
- `kind`：`"service"`（长期服务，有端口语义）| `"task"`（批处理任务，强制 port=null，主按钮为「运行」）；旧数据缺省视为 `service`。启动台按 kind 分两个区渲染
- `running`：macOS 仅表示通过本次启动 token、进程组与当前 UID 三重校验；Windows 仅表示 controller id + run id + app id、Job membership 与 Token SID 全部匹配。不以端口、进程名或普通 PID 猜测运行身份
- Compose 服务另返回 `compose`（普通服务为 null）：`status=checking|unavailable|unverified|starting|failed|stopped|running|ready`、`detail/verified/project/running/listening/ports/openHosts` 与容器状态。Compose 容器在 CLI 进程树之外；仅当结构化项目归属核实后，存活容器才可独立贡献卡片的 `running`，就绪发布绑定贡献 `listening/ports/openHosts`。这些容器不会被提升为本机受管 PID；`created` 不算存活，成功退出的 setup 依赖不算失败，已停止容器的历史健康结果不参与运行期失败判断。
- `attached`：用户从服务监控明确认领的外部服务身份。此类服务的监听子进程换 PID 后，可按配置端口 + 当前 UID + 真实 cwd 唯一重新关联；普通卡片仍不得仅凭端口自动认领
- 服务行的 `key` 保持 `name:port` 以兼容隐藏/置顶配置；`instanceKey` 使用 `pid:port` 区分同名同端口后来出现的新进程实例，前端发现与 DOM 对账均使用它
- `listening`：受控进程是否正在监听配置端口；`portOccupied`：该端口当前被不属于本卡片的进程占用；多张卡片允许保存同一个常见开发端口，`portConflict/portConflictApps` 仅为旧前端兼容字段并固定返回 `false/[]`；`legacyManaged`：是否通过旧版 PID+端口+UID+cwd 兼容身份识别
- Windows 的 `wslrelay.exe` 是 WSL 的本机端口转发层，不能据此推断进程归属、开放 attach/kill/stop 或改变 `listening`/`portOccupied` 的后端语义；前端仅在卡片本身已通过 controller/Job 身份校验、启动命令确为 WSL、转发器属于当前用户且只监听 loopback 时，将其作为可打开的「WSL 转发已就绪」端点。
- `project`：cwd 最后一段目录名（用于区分同名进程）；`appId`/`appName`：该端口命中启动台应用时的关联信息
- 排除控制台自身进程；只返回当前用户的进程
- **进程溯源**：`origin` 沿 PPID 链（≤12 层）识别启动者——跳过壳/包管理器/运行时包装层与 launchd，优先匹配已知 AI 编程助手（codex/claude/kimi/gemini/aider/opencode 等）、`.app` 包（VS Code/Cursor/iTerm/Warp 等）、tmux/screen 与总控台 run-token 标记（「总控台」）；未识别的中间层先记为候选、有更优答案即覆盖，全部落空才以最近未识别进程命名；`label` 为展示名、`icon` 取 bot/code/terminal/package/rocket/server，仅用于展示，不影响启停判定

### 服务操作
- `POST /api/kill` `{pid, force?}` → `{ok}` / `{ok:false, error}`（macOS force 用 SIGKILL；Windows 固定 501，不开放任意进程 kill）
- `POST /api/services/flag` `{key, flag: "hidden"|"pinned"|"promoted", value: bool}` → `{ok}`（promoted=false 即「移回后台」，前端对 `svc.promoted` 的行显示该按钮）
- `POST /api/watch` `{keyword, action: "add"|"remove"}` → `{ok, keywords}`

### 启动台应用
- `POST /api/apps` `{name, command, cwd?, port?, emoji?, glyph?, kind?, attachPid?}` → app 对象（`kind` 缺省 `service`；`task` 强制 port=null；macOS 服务监控来源可带 `attachPid` 原子认领；Windows `attachPid` 固定 501）
- `POST /api/pick` `{what: "dir"|"script"}` → `{ok:true, path, command?}` / `{ok:false, canceled:true}`（macOS 保持 osascript；Windows 使用固定参数的 `IFileOpenDialog`。仅返回用户主动选择且通过绝对路径、存在性、类型与特殊路径校验的路径；不读取内容、不执行脚本）
- `POST /api/project/detect` `{cwd}` → `{ok, cwd, name, files, candidates:[{command,label,source,port,kind,detail}]}`（只读分析项目根目录，不执行项目代码；识别 package.json scripts 与包管理器锁文件、Hexo/Hugo/Jekyll、Django/FastAPI/Flask/Streamlit、Docker Compose、Go、Rust、常用启动脚本及纯静态站点。Hexo 无 scripts 时仍返回 `hexo s` 服务与 `hexo cl` 任务）
- `POST /api/apps/reorder` `{ids: [...]}` → `{ok}`（按 ids 重排 apps 数组；Python sort 稳定，未涉及的 id 相对顺序不变，服务/任务两区可独立拖拽排序互不干扰）
- `PUT /api/apps/{id}`（部分更新同字段，可带 `stopBeforeUpdate:true`）→ app 对象；运行中修改 command/cwd/port/kind 时，缺少该标记返回 `{ok:false, requiresStop:true}`，带标记则安全停止后原子保存
- `DELETE /api/apps/{id}` → `{ok}`（先停止再删，连同图标/日志）
- `POST /api/apps/{id}/start` → `{ok, pid}` / `{ok:false, error, health?}`（已运行则报错；启动前复查配置健康，明确失效返回 422；批处理启动后立即返回，由退出监视线程记录结果，快速成功任务不会被误判成启动失败）
- `POST /api/apps/{id}/stop` `{force?: bool}` → `{ok}` / `{ok:false, error}`（Windows 普通停止超时不自动升级；只有显式 `force:true` 才对已验证的精确 Job 调用 `TerminateJobObject`）
- `POST /api/apps/{id}/restart` → `{ok, pid}` / `{ok:false, error}`（仅重启 token 校验通过的受管进程；等待旧进程退出后再启动，不自动 SIGKILL）
- `POST /api/apps/{id}/diagnose` → `{ok, issues:[{kind,title,detail,fix,action?}], summary}`（本地规则诊断，不调外部 AI：合并运行前健康检查，并覆盖依赖未装/模块缺失、npm 脚本名错误、运行时端口占用、权限不足、pip 包缺失与退出码兜底判读；前端在配置失效或运行失败时显示诊断入口）
- `POST /api/apps/{id}/attach` `{pid}` → `{ok, pid, cwdUpdated?, cwd?}` / `{ok:false, error}`（仅 macOS；Windows 固定 501，绝不认领外部进程）
- `POST /api/apps/{id}/icon`（body 为 png/jpg/webp 原始字节）→ `{ok, icon}`
- `POST /api/apps/{id}/favicon` → `{ok, favicon}` / `{ok:false, error}`（仅 macOS；Windows 固定 501，不执行网络抓取）
- `DELETE /api/apps/{id}/icon` → `{ok}`
- `GET /api/apps/{id}/logs?tail=300` → `{text}`

### 总控台自身
- `POST /api/console/restart` → `{ok, pid, helperPid, port}`（仅 macOS；Windows 固定 501。Windows HTTP 进程可由外部正常重启并重连独立控制器）
- `POST /api/console/stop` → `{ok, pid, port}`（macOS 与 Windows 均可用；Windows 只正常退出当前 HTTP/`总控台.exe`，不退出独立 controller，不停止受管项目，也不接受 PID、程序或命令参数）
- `POST /api/ui/theme` `{theme}` → `{ok, theme}` / `{ok:false, error}`（校验主题 id 存在后写入 `config.json` 的 `uiTheme`；主题清单由 `/api/state` 的 `themes` 字段返回）

### 静态
`GET /` → `static/index.html`；`/app.js`、`/js/*`、`/themes/*`、`/assets/*`、`/fonts/*` 等映射 `static/`；`/icons/xxx` → Application Support 的 `icons/xxx`。防路径穿越。

## 后端实现要点

- **macOS 端口/进程**：用 `lsof`/`ps` 批量读取并按 `(pid, port)` 去重，只保留当前 UID；cwd 用 `lsof -d cwd`。
- **Windows 端口/进程**：用 psutil 只读扫描，所有候选 PID 再以进程 Token SID 等于当前 SID 为准；cwd 不可读时只降级局部字段。
- **Windows 原生选择器**：启动时在独立 STA 线程只创建并释放 `IFileOpenDialog` 做无 UI 自检；选择目录/脚本时固定选项且不接受调用方传入程序、参数或初始内容。结果必须是本机盘符绝对路径，拒绝设备、命名管道、UNC、ADS 与保留设备名，并分别验证真实目录/普通文件；选择动作不读取或执行目标。
- **etime 解析**：`[[dd-]hh:]mm:ss` → 秒。
- **分组逻辑**（按优先级）：用户 `promoted` → `mine`；进程名含开发关键词（python node ollama docker 等，见 `DEV_KEYWORDS`，只匹配 name 不匹配 args，避免 VS Code `--ms-enable-electron-run-as-node` 这类误伤）→ `mine`（覆盖下方规则，Ollama/Docker 这类在 .app 内的守护进程仍算服务）；可执行路径含 `.app/Contents/`（GUI 应用及其 helper）→ `background`；comm 以系统路径开头（`/usr/libexec/`、`/usr/sbin/`、`/sbin/`、`/System/`、`/usr/lib/`）→ `background`；comm 或 cwd 含 `/Library/Containers/`（沙盒应用）→ `background`；其余默认 `mine`。`hidden` 仅是标记，照常返回。
- **关注进程**：`ps -axo pid=,uid=,comm=,args=,etime=,%cpu=,%mem=`，args 小写包含关键字即命中，只保留当前用户并排除自身及 ps/lsof。
- **macOS 应用状态**：每次启动生成随机 `runToken`，只有 `lastPgid` + 当前 UID + token 全部匹配才算 running；旧版/attached 身份仍要求 PID/端口/UID/真实 cwd 全匹配。
- **Windows 应用状态**：schema v2 使用独立 `windowsControllerId`/`windowsRunId`，绝不解释或写入 `lastPgid`。控制器跨 HTTP 生命周期持有 KILL_ON_JOB_CLOSE Job；新 HTTP server 只按 controller/run/app identity、Job 成员和 Token SID 恢复。控制器退出/崩溃时句柄关闭会结束整棵 Job 树。
- **Windows IPC/单实例**：同一 data dir 仅一个控制器；named pipe DACL 仅当前用户 + SYSTEM 且拒绝远程客户端，双方验证 pipe peer Token SID。32 字节受保护 secret 对严格限长、版本化、时间窗和 request-id 防重放消息做 HMAC-SHA256 请求/响应认证；状态原子写入。
- **W3 构建/供应链**：`tools/build_windows_portable.py` 只接受尚不存在的明确 staging 目录，先验证 Python 3.12、锁定 PyInstaller 与来源资源，并固定 `PYTHONHASHSEED`/`SOURCE_DATE_EPOCH`，后扫描 one-dir 输出拒绝 secret/config/log/cache/调试文件、符号链接与用户绝对路径。ZIP 成员顺序、时间戳和元数据固定；manifest、SHA-256、同一 staging 的重复 ZIP 与锁定输入下的独立重复构建必须验证。不得用它替换、放宽或调用 macOS `tools/build_release.py` gate。
- **应用启停**：多张卡片可保存相同端口；启动前只拒绝失效配置和真实端口占用。重启先健康预检、确认旧 Job/进程组完全退出后再启动。macOS 只信号已验证进程组；Windows 用 `STARTUPINFOEXW` + `PROC_THREAD_ATTRIBUTE_JOB_LIST` 创建即入 Job，普通停止发 CTRL_BREAK 且超时保留身份，显式 force 只终止精确 Job；绝不按端口、名称或普通 PID 杀进程。
- **任务取消协议**：一次性任务内部的“用户主动取消”以退出码 **130** 通知总控台；0 表示成功，其余表示失败。不要通过日志文字猜测状态
- **配置健康**：`inspect_app_health` 只解析确定无歧义的简单命令并执行 stat/权限/PATH 检查，不执行命令、不展开变量/通配符。Windows 解析保留反斜杠和 cmd 引号；复杂或动态命令返回 unknown
- **运行中编辑**：编辑面板打开时立即显示“停止服务”。点击只调用 stop，面板保持打开且当前草稿不变；停止成功后用户继续编辑并普通保存。名称/图标仍可在运行中直接保存。`stopBeforeUpdate:true` 保留为 API 客户端的原子停止更新能力，但不是默认前端流程。
- **无终端 PATH**：macOS 补入 Homebrew/NVM/fnm 等目录；Windows 补入用户 npm/pnpm/Volta/Bun/WindowsApps 等目录。启动 API 短暂探测立即退出，并把日志末行作为明确错误返回。
- **日志**：单文件超过 10MB 时 copy-truncate，保留 3 份轮转备份；日志 API 从文件尾部分块读取，不将整个日志读入内存。
- **keep-alive 陷阱**：POST start/stop 前端会带 `{}` body，handler 必须 `discard_body()` 读掉——否则残留字节污染同一 keep-alive 连接的下一个请求（method 解析成 `{}GET` → 501，前端显示断连横幅）。新增不读 body 的 POST 路由时同样处理。
- **运行目录**：macOS 默认位于 Application Support/Library Logs；Windows 默认位于 `%LOCALAPPDATA%\LocalOps`/`Logs`。`CONSOLE_DATA_DIR` / `CONSOLE_LOG_DIR` 可显式覆盖；Windows 不迁移项目内旧 `data/`。
- **配置**：读写加线程锁；写入用临时文件 + `os.replace` 防损坏；`schemaVersion` 逐版显式迁移；`.bak` 保留上一份良好版本。主配置与备份均不可读时进入只读保护，不覆盖原文件。
- **项目识别**：仅读取项目根目录下不超过 2MB 的已知配置/入口文件，不安装依赖、不执行配置、不扫描整个目录；显式 CLI 端口优先于框架默认端口。
- **kill 安全**：macOS 任意进程 kill 仍只允许当前用户；Windows 不开放该 API，只允许控制器停止自己创建并验证的精确 Job。

## 配置 schema
```json
{
  "schemaVersion": 2,
  "apps": [{"id": "8位hex", "name": "", "command": "", "cwd": null, "port": null, "emoji": null, "icon": null, "favicon": null, "kind": "service", "lastPid": null, "lastPgid": null, "runToken": null, "windowsControllerId": null, "windowsRunId": null, "attached": false, "lastExit": null, "createdAt": 0}],
  "hidden": ["name:port"], "pinned": ["name:port"], "promoted": ["name:port"],
  "watchedKeywords": [],
  "uiTheme": "ops"
}
```

## 前端要求

- 中文 UI，单页两视图（侧边导航：启动台 / 服务监控），每 2s 轮询 `/api/state`
- 添加服务时选择工作区文件夹后自动调用项目识别并展示候选命令；用户点选候选后再填入命令/端口。原有“选择脚本”与手动填写入口必须保留
- 编辑运行中服务时，表单内立即显示“停止服务”；停止操作不得关闭编辑面板或清除已经填写的内容，停止后恢复普通“保存”
- 批处理运行中显示实时耗时和「中止」入口；结束后明确显示成功/取消/失败/中止、距今时间与耗时。失败时突出日志入口；首次加载已有历史不重复提醒
- 停止状态下配置健康有阻断问题时，卡片显示第一项原因、禁用运行/启动并开放「配置与运行诊断」；运行中的停止/中止入口不得被健康问题禁用
- 服务监控只在当前页面会话连续轮询期间提醒新出现的、未管理的 mine 端口；首次加载、断线/后台/降级/重启恢复时静默建立基线。发现栏提供「加入启动台」「忽略并隐藏」「暂时关闭」
- 从服务监控或新端口发现点击「加入启动台」时，项目识别完成前不得保存；创建请求必须携带 `attachPid`，由后端原子完成卡片创建与来源 PID 认领，失败时不留下“已创建但未认领”的半成品卡片；成功后卡片直接显示运行中
- DOM 按 key 原地更新，禁整列表重绘闪烁；fetch 失败显示断连横幅
- Windows 仅在 `appControl` 自检为 true 时启用 start/stop/restart/安全删除；降级时显示后端 `capabilityReasons`。普通停止失败后才允许单独二次确认 `force:true`，不得自动升级
- Windows 仅在 `nativePicker` 自检为 true 时启用“选择…”与“选择脚本…”；失败时按钮禁用并展示 `capabilityReasons.nativePicker`，手动输入路径/命令保持可用
- Windows 顶栏“停止”仅在 `consoleStop=true` 时启用，只退出当前 `总控台.exe`；确认文案必须明确 Controller 与已经运行的项目继续工作。退出成功后前端应调用标准 `window.close()` 尝试关闭标签页；被浏览器策略拒绝时明确提示 `Ctrl+W`，不得增加浏览器进程或标签页控制接口。页面重启仍按 `consoleControl=false` 禁用
- Windows `processKill` 固定关闭时，服务监控中的通用“结束进程”按钮必须直接隐藏，不保留一个必然返回 501 的危险操作；由总控台启动并验证的服务仍通过启动台卡片的“停止”管理精确 Job
- 用户点击带配置端口的服务“启动”时，在同步点击上下文中预留新标签页；仅在轮询确认该受管服务运行且端口可打开后跳转到本机地址。任务、无端口服务、启动失败或超时不得误开页面；浏览器拦截弹窗时给出明确提示，原有端口点击打开入口继续保留
- 深浅色跟随系统 + 手动切换（localStorage `console-theme`）；**单一 UI 主题 Ops 指挥台**（ops.css：深空蓝黑/雾灰双色 + 柔和圆角细边 + 蓝色强调，配合布局 v2 的导航轨/KPI 图标卡/实时动态侧栏；`#themeCss` 整包加载机制保留）；字体 = macOS 系统字体栈 + Geist Mono（数据/代码）；顶栏品牌图标 = `static/assets/brand-mark.png`；UI 零 emoji
- 动效：卡片入场 stagger（`--d`）、hover 浮起、模态/抽屉缓动、按键下压回弹、`prefers-reduced-motion` 降级
- 危险操作（结束进程/删除应用）必须确认
