# 安全政策

总控台会以当前用户权限执行用户保存的本地命令。macOS 可管理经过 UID、run token
与进程组验证的应用，并保留当前用户进程结束接口；Windows 只允许独立 controller
管理由总控台新创建并加入精确 Job Object 的应用树。请把命令执行、身份校验、写
接口授权、IPC、路径与 ACL、配置完整性和敏感信息泄露问题视为高影响安全问题。

## 支持范围

项目处于 Release Candidate 阶段。安全修复优先面向默认分支和最新候选/发布版本；
旧版本是否继续支持会在对应发行说明中注明。未形成可追溯候选版本的本地修改不承诺
兼容修复。

## 私下报告漏洞

请优先使用 GitHub 仓库 **Security → Report a vulnerability** 提交私密报告。公开仓库建立后，维护者必须先启用 GitHub Private Vulnerability Reporting，再对外发布版本。

如果私密报告入口暂不可用，请不要在公开 Issue、讨论区或 Pull Request 中披露漏洞细节。请通过仓库所有者 GitHub 个人资料中已经验证的联系方式，只发送“不含漏洞细节、请求建立私密通道”的简短消息；在私密通道确认前不要附带复现代码、日志、配置或路径。

一份有用的私密报告应包含：

- 受影响版本或 commit；
- 操作系统版本、CPU 架构和 Python 版本（portable 请注明“无系统 Python”）；
- 使用 macOS 项目目录、Windows W2 源码运行还是 Windows W3 portable；
- Windows controller 自检状态与 `capabilityReasons`（脱敏后）；
- 影响范围和攻击前提；
- 最小化复现步骤；
- 预期行为与实际行为；
- 已完成脱敏的相关日志或请求；
- 你认为安全的修复方向（可选）。

## 必须脱敏的内容

不要提交下列原始数据：

- `~/Library/Application Support/总控台/config.json{,.bak}`；
- `~/Library/Logs/总控台/` 中的日志；
- `%LOCALAPPDATA%\LocalOps\config.json{,.bak}`、`controller.secret`、pipe metadata、
  controller 状态和 `Logs\` 中的日志；
- 完整 shell 命令、个人工作目录、用户名和主目录路径；
- PID、进程启动 token、访问令牌、密钥或环境变量；
- 用户上传图标或其他不具备公开授权的文件。

请使用 `/Users/example/project`、`TOKEN_REDACTED` 等明确占位符，并在提交前复核截图和录屏。

## 项目安全边界

- HTTP 服务只应绑定 `127.0.0.1`，不应直接或间接暴露到局域网或公网。
- 本项目不是多用户权限系统，也不是远程管理面板。
- 只有受信任的本地用户才能添加和执行命令。
- 本地回环绑定不能替代 Host、Origin、控制令牌、当前 UID 和受控进程身份校验。

### macOS

- 受管应用必须同时通过当前 UID、启动时随机 run token 与记录的进程组身份；不得按
  端口、进程名或普通 PID 猜测归属。
- 任意进程结束接口仍只允许当前 UID 的目标；受管应用停止只向验证后的进程组发信号。
- 配置与图标默认位于 `~/Library/Application Support/总控台`，日志默认位于
  `~/Library/Logs/总控台`；目录和文件分别要求 `0700` / `0600`。
- 原生文件选择和总控台自身停止是本地交互能力；Windows 自停止只关闭当前 HTTP/
  `总控台.exe`，不接受目标参数，不关闭 controller 或受管项目。页面重启与 favicon
  抓取仍是 macOS 能力。
  这些能力不得据此放宽 Windows 进程控制或任何远程访问边界。

### Windows W2 / W3

- 外部进程扫描是只读的，候选 PID 必须通过 Token SID 等于当前用户。任意外部进程
  kill、attach/`attachPid`、favicon 抓取和页面内总控台重启固定返回 501；不得用
  端口、名称或普通 PID 补开这些能力。
- `/api/console/stop` 不属于任意进程 kill：调用方不能提供 PID、程序、命令或
  controller 参数；它只让处理该请求的当前 HTTP server 正常退出。Host、Origin、
  回环来源与控制会话令牌校验继续执行。
- Windows 原生选择器只在 `IFileOpenDialog` 自检成功时启用，只接受固定的目录/普通
  文件选择并返回用户主动选中的本机绝对路径。后端拒绝设备、命名管道、UNC、ADS、
  保留设备名、不存在路径和类型不匹配；选择过程不读取、不上传、不执行目标。自检或
  运行异常会 fail closed 到手动填写，并通过 `capabilityReasons.nativePicker` 说明原因。
- controller 只管理具有 controller id、run id、app id、Job membership 与 Token
  SID 完整身份的进程。普通停止超时不会自动升级；只有用户明确确认后才可对该精确
  Job 执行 force stop。
- named pipe 只允许当前用户与 SYSTEM，拒绝远程客户端并校验 peer Token SID；请求
  和响应使用受保护 secret、HMAC-SHA256、时间窗和 request-id 防重放认证。
- controller 持有 `KILL_ON_JOB_CLOSE` Job；HTTP 服务可退出后重连，controller
  退出或崩溃则应结束受管进程树，不能留下孤儿。
- 配置、secret、运行状态和日志默认位于 `%LOCALAPPDATA%\LocalOps`。目录与文件必须
  使用受保护的当前用户 + SYSTEM ACL，且拒绝 reparse point；portable 解压目录不得
  接收运行数据。
- W3 portable 目前是 unsigned 的本地测试 staging。SmartScreen/未知发布者提示属于
  明确的交付边界；不得建议关闭系统安全保护，也不得把未签名 staging 描述为已完成
  正式发行。

修复准备公开前，维护者会尽量与报告者协调披露时间。请勿在修复可用前公开可直接利用的细节。
