# Docker Compose 端口与停止验收（2026-11-11）

根因：总控台原先只承认 CLI 所在进程树的监听 PID。Docker Desktop 通过引擎发布宿主机端口，容器不在该 Job/进程组内，因此网站可访问时仍被误报为未就绪或占用；结束 CLI 也不能作为容器已停止的证明。

实现：标准库 Compose 适配层使用 `config --format json`、插值环境、引擎 context 和容器 inspect 结果，核对实际项目名、目录、Compose 文件、服务及 TCP 发布绑定。轮询后台查询总预算 6 秒，不在 HTTP 轮询线程等待 Docker；2 秒刷新，8 秒以上的旧结果不能用于打开页面。远程引擎、复杂命令和不匹配的项目明确报告无法确认。普通进程和 WSL 逻辑保持原有归属判断。

停止先结束经过既有平台身份验证的启动器，再重新检查容器，停止仍存活的精确容器 ID，并复查项目已停止。没有删除业务容器、网络或卷，没有调用 `down -v`、`prune` 或结束 Docker 后端。Windows 停止事务期间的状态轮询不会抢先清除运行身份。

## 自动化

`tests/test_compose.py` 覆盖本项目/其他项目、普通进程占用、目录及文件不匹配、中文与空格路径、显式文件/项目名/环境文件/profile、Docker 不可用/超时/无效输出、远程引擎、实际绑定与当前配置不符、启动中/健康失败/退出失败/停止、尚未启动的 created 状态、成功退出的 setup、历史健康及停止结果、分离运行停止、精确 ID 隔离、异步轮询和过期就绪缓存。

前端测试覆盖 Compose 未确认/未就绪时禁止打开、正确 IPv4/IPv6 地址与 URL 注入拒绝，并保留原有 WSL 和启动后导航测试。

验证结果：30 项 Compose 回归测试通过；`python -X utf8 tools/check_project.py` 全部 14 项通过，后端 236 项测试（其中 51 项按平台条件跳过），前端 25 项测试通过。

## Windows 实机

- 使用现有卖家雷达配置：`D:\AI\项目\AI Hot亚马逊`，`docker compose up --no-build`，端口 3000；未修改保存的启动命令、目录或端口。
- 搬迁前目录标签仍存在于部分旧容器。确认项目停止后，以 `docker compose create --no-build --force-recreate` 重建停止容器、更新标签，保留全部原有卷。
- 从总控台页面启动，显示“运行中 · 端口已就绪”，自动导航至 `http://127.0.0.1:3000/`。首页 HTTP 200；`/api/health` HTTP 200，`ok=true`、`db=ok`；setup 退出 0 不造成失败。
- 停止接口 HTTP 200、`ok=true`。另以分离方式启动，确认无受管 CLI PID 时仍正确识别，并通过总控台停止全部本项目容器。
- 普通进程实际占用 3000 时，卡片报告冲突，启动接口返回 HTTP 409。
- 另建无网络、无卷的独立 Compose 对照项目；停止卖家雷达后该项目继续运行。原有“毕方跨境 Demo”继续运行，原有卷清单全部保留。对照容器随后按精确 ID 停止并删除。
- API/worker 实际容器环境中 `COLLECT_ENABLED`、`MODEL_CALLS_ENABLED`、两项飞书开关、`INDEXNOW_SUBMIT_ENABLED` 均为 false，`SELLER_IMPACT_FEISHU_MODE=off`。验收未开启采集、真实模型调用或消息推送。
- 最终卖家雷达全部容器已停止，卡片 `running=false/listening=false/portOccupied=false`，3000 连接被拒绝且可重新绑定。总控台已重启加载修复；原服务配置无需修改。

Docker 引擎故障、启动失败等破坏性条件使用模拟输出验证；未关闭或破坏用户的 Docker Desktop。macOS 与重新构建的 portable 二进制未做实机验收。
