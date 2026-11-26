"""Bounded, shell-free Compose identity and published-endpoint inspection.

Docker owns containers outside the launcher's process tree. Never turn its
backend PID into a managed process: validate Compose labels and exact IDs.
"""

from datetime import datetime
import ipaddress
import json
import ntpath
import os
import re
import subprocess
import threading
import time

QUERY_TIMEOUT = 6.0
REFRESH_SECONDS = 2.0
STALE_SECONDS = 8.0
LABEL = "com.docker.compose."
ACTIVE = {"running", "restarting", "paused"}


class ComposeError(RuntimeError):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


def result(status, detail, **values):
    return {"status": status, "detail": detail, "verified": False,
            "running": False, "listening": False, "ports": [],
            "openHosts": {}, **values}


def command_spec(command, tokens, cwd):
    """Accept only an unambiguous local `compose up` invocation."""
    error = {"error": "无法可靠识别 Compose 命令；请使用直接的 docker compose … up 命令"}
    looks_like_compose = re.search(r"\bdocker(?:\.exe)?\s+.*\bcompose\b|\bdocker-compose(?:\.exe)?\b",
                                  command or "", re.I)
    exe = ntpath.basename(tokens[0]).lower() if tokens else None
    if tokens and exe not in {"docker", "docker.exe", "docker-compose", "docker-compose.exe"}:
        return error if looks_like_compose and exe not in {"wsl", "wsl.exe"} else None
    if not tokens and not looks_like_compose:
        return None
    if tokens and exe in {"docker", "docker.exe"} and "compose" not in tokens[1:]:
        return None
    if not tokens or not cwd or not os.path.isabs(cwd):
        return error
    tokens = list(tokens)
    if exe in {"docker-compose", "docker-compose.exe"}:
        docker, prefix, index = ["docker"], [tokens[0]], 1
    elif exe in {"docker", "docker.exe"}:
        docker, index = [tokens[0]], 1
        while index < len(tokens) and tokens[index] != "compose":
            if not tokens[index].startswith("-"):
                return None
            flag, sep, value = tokens[index].partition("=")
            if flag not in {"--context", "-c", "--host", "-H", "--config"}:
                return error
            if not sep:
                index += 1
                if index >= len(tokens):
                    return error
                value = tokens[index]
            docker.extend([flag, value])
            index += 1
        if index >= len(tokens):
            return error
        prefix, index = docker + ["compose"], index + 1
    else:
        return error
    files, project_dir = [], None
    while index < len(tokens) and tokens[index] != "up":
        token = tokens[index]
        flag, sep, value = token.partition("=")
        if flag not in {"-f", "--file", "-p", "--project-name", "--project-directory",
                        "--env-file", "--profile", "--ansi", "--progress", "--parallel"}:
            return error
        if not sep:
            index += 1
            if index >= len(tokens):
                return error
            value = tokens[index]
        if flag in {"-f", "--file"}:
            files.append(value)
        if flag == "--project-directory":
            project_dir = value
        prefix.extend([flag, value])
        index += 1
    if index >= len(tokens):
        return error
    selected = []
    index += 1
    switches = {"-d", "--detach", "--no-build", "--build", "--force-recreate",
                "--no-recreate", "--no-deps", "--wait", "--quiet-pull",
                "--remove-orphans", "--renew-anon-volumes", "-V", "--no-color",
                "--timestamps", "--abort-on-container-exit", "--abort-on-container-failure",
                "--always-recreate-deps", "--no-log-prefix", "--attach-dependencies"}
    valued = {"--wait-timeout", "--timeout", "-t", "--pull", "--scale", "--attach",
              "--no-attach", "--exit-code-from"}
    while index < len(tokens):
        token = tokens[index]
        flag, sep, _ = token.partition("=")
        if flag in valued:
            index += 1 if sep else 2
            continue
        if token in switches:
            index += 1
            continue
        if token.startswith("-") or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", token):
            return error
        selected.append(token)
        index += 1
    return {"docker": docker, "prefix": prefix, "cwd": cwd, "files": files,
            "projectDir": project_dir, "selected": selected,
            "noDeps": "--no-deps" in tokens}


def _run(args, cwd, env, deadline, json_output=False):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ComposeError("unavailable", "Docker 查询超时；尚未确认容器归属")
    try:
        completed = subprocess.run(
            args, cwd=cwd, env=env, capture_output=True, encoding="utf-8",
            errors="replace", timeout=remaining, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ComposeError("unavailable", "Docker 查询超时；请检查 Docker 引擎") from None
    except OSError:
        raise ComposeError("unavailable", "Docker 不可用；请检查 Docker 安装及引擎") from None
    if completed.returncode:
        # Config/inspect output can contain credentials. Do not echo it to UI/logs.
        if "config" in args and "compose" in args:
            raise ComposeError("unverified", "Compose 配置解析失败；请检查启动命令、配置文件及环境变量")
        raise ComposeError("unavailable", "Docker/Compose 查询失败；请检查 Docker 引擎")
    if len(completed.stdout) > 8 * 1024 * 1024:
        raise ComposeError("unverified", "Docker 返回数据过大，未确认归属")
    try:
        return json.loads(completed.stdout) if json_output else completed.stdout
    except ValueError:
        raise ComposeError("unverified", "Docker 返回的结构化数据无效，未确认归属") from None


def _path(path, cwd):
    if ntpath.splitdrive(path)[0]:
        return ntpath.normcase(ntpath.normpath(path))
    return os.path.normcase(os.path.realpath(os.path.join(cwd, path)))


def _files(spec, environment):
    files = spec["files"]
    if not files and environment.get("COMPOSE_FILE"):
        files = environment["COMPOSE_FILE"].split(environment.get("COMPOSE_PATH_SEPARATOR", os.pathsep))
    if not files:
        directory = os.path.abspath(os.path.join(spec["cwd"], spec["projectDir"] or "."))
        while True:
            primary = next((os.path.join(directory, name) for name in
                            ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")
                            if os.path.isfile(os.path.join(directory, name))), None)
            if primary:
                files = [primary]
                override = next((os.path.join(directory, name) for name in
                                 ("compose.override.yml", "compose.override.yaml",
                                  "docker-compose.override.yml", "docker-compose.override.yaml")
                                 if os.path.isfile(os.path.join(directory, name))), None)
                if override:
                    files.append(override)
                break
            parent = os.path.dirname(directory)
            if parent == directory:
                break
            directory = parent
    if not files or any(path == "-" or "://" in path or "," in path for path in files):
        raise ComposeError("unverified", "无法核实 Compose 文件；请使用本地文件及明确的 -f 参数")
    files = [_path(path, spec["cwd"]) for path in files]
    project_dir = (_path(spec["projectDir"], spec["cwd"]) if spec["projectDir"]
                   else _path(os.path.dirname(files[0]), spec["cwd"]))
    return files, project_dir


def _local_engine(spec, env, deadline):
    args = spec["docker"]
    explicit_context = any(flag in args for flag in ("--context", "-c"))
    host = next((args[i + 1] for i, flag in enumerate(args[:-1])
                 if flag in {"--host", "-H"}), None)
    if not host and not explicit_context and not env.get("DOCKER_CONTEXT"):
        host = env.get("DOCKER_HOST")
    if not host:
        contexts = _run(args + ["context", "inspect"], spec["cwd"], env, deadline, True)
        host = contexts[0]["Endpoints"]["docker"]["Host"]
    if not (host.startswith("unix:///") or re.fullmatch(r"npipe:/{4}\./pipe/[^/\\]+", host, re.I)):
        raise ComposeError("unverified", "Docker 使用非本机引擎；不能将发布端口当作本机端口")


def _configured_binding(service, target, number, address):
    for binding in service.get("ports", []):
        if (binding.get("protocol", "tcp") != "tcp" or
                int(binding["target"]) != int(target.split("/")[0])):
            continue
        published = str(binding.get("published") or "")
        if published:
            ends = published.split("-", 1)
            if not int(ends[0]) <= number <= int(ends[-1]):
                continue
        host = binding.get("host_ip")
        if not host or ipaddress.ip_address(host) == address:
            return True
    return False


def _finished_time(state):
    try:
        return datetime.fromisoformat(state["FinishedAt"].replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError, TypeError, OSError):
        return None


def probe(spec, port, env):
    if "error" in spec:
        return result("unverified", spec["error"])
    deadline = time.monotonic() + QUERY_TIMEOUT
    try:
        _local_engine(spec, env, deadline)
        config = _run(spec["prefix"] + ["config", "--format", "json"], spec["cwd"], env, deadline, True)
        environment = dict(line.split("=", 1) for line in _run(
            spec["prefix"] + ["config", "--environment"], spec["cwd"], env, deadline).splitlines() if "=" in line)
        files, directory = _files(spec, environment)
        project, services = config["name"], config["services"]
        selected = set(spec["selected"] or services)
        if not selected.issubset(services):
            raise ComposeError("unverified", "Compose 命令中的服务不在解析后的配置中")
        if not spec["noDeps"]:
            pending = list(selected)
            while pending:
                for dependency in services[pending.pop()].get("depends_on", {}):
                    if dependency not in selected:
                        selected.add(dependency)
                        pending.append(dependency)
        ids = _run(spec["docker"] + ["ps", "--all", "--quiet", "--no-trunc"], spec["cwd"], env, deadline).split()
        if len(ids) > 256 or any(not re.fullmatch(r"[0-9a-f]{12,64}", cid) for cid in ids):
            raise ComposeError("unverified", "Docker 容器清单过大或无效，未确认归属")
        containers = _run(spec["docker"] + ["inspect", *ids], spec["cwd"], env, deadline, True) if ids else []
        own, foreign_ports, mismatched, published_port = [], set(), False, False
        for container in containers:
            if container["Id"] not in ids:
                raise ComposeError("unverified", "Docker 容器 ID 与查询结果不一致，未确认归属")
            labels = container["Config"].get("Labels") or {}
            service = labels.get(LABEL + "service")
            same_project = labels.get(LABEL + "project") == project
            oneoff = str(labels.get(LABEL + "oneoff", "false")).lower() == "true"
            identity = (same_project and service in selected and not oneoff
                        and _path(labels.get(LABEL + "project.working_dir", ""), spec["cwd"]) == directory
                        and [_path(path, spec["cwd"]) for path in labels.get(
                            LABEL + "project.config_files", "").split(",")] == files)
            state = container["State"]
            active = state["Status"] in ACTIVE
            bindings = []
            if state.get("Running") and state["Status"] == "running":
                for target, published in (container.get("NetworkSettings", {}).get("Ports") or {}).items():
                    if not target.endswith("/tcp"):
                        continue
                    for binding in published or []:
                        number = int(binding["HostPort"])
                        address = ipaddress.ip_address(binding["HostIp"])
                        if identity:
                            published_port |= number == port
                            if not _configured_binding(services[service], target, number, address):
                                continue
                            # Only explicit local bindings can produce a browser endpoint.
                            host = ("127.0.0.1" if address.version == 4 and address.is_unspecified else
                                    "[::1]" if address.version == 6 and
                                    address.is_unspecified else
                                    "[" + str(address) + "]" if address.version == 6 else str(address))
                            if host:
                                bindings.append((number, host))
                        else:
                            foreign_ports.add(number)
            if same_project and service in selected and not oneoff and not identity and active:
                mismatched = True
            if identity:
                own.append({"id": container["Id"], "service": service,
                            "state": state["Status"], "active": active,
                            "finishedAt": _finished_time(state),
                            "exitCode": state.get("ExitCode"), "error": bool(state.get("Error")),
                            "health": (state.get("Health") or {}).get("Status"),
                            "bindings": bindings})
        if mismatched:
            raise ComposeError("unverified", "同名 Compose 项目的容器目录或配置文件不匹配；未认领，请检查旧目录容器")
        active = any(item["active"] for item in own)
        completed = {name for name in selected if services[name].get("restart", "no") == "no"
                     and any(dependency == name and options.get("condition") == "service_completed_successfully"
                             for service in services.values()
                             for dependency, options in service.get("depends_on", {}).items())}
        failed = [item for item in own if item["error"] or item["active"] and item["health"] == "unhealthy"
                  or item["state"] == "dead" or item["state"] == "exited" and item["exitCode"] != 0]
        starting = active and (any(item["state"] in {"created", "restarting", "paused"}
                        or item["health"] == "starting" for item in own)
                    or any(not any(item["service"] == name and
                           (item["state"] == "running" or name in completed and
                            item["state"] == "exited" and item["exitCode"] == 0)
                           for item in own) for name in selected))
        hosts = {}
        for item in own:
            if item["health"] not in {"starting", "unhealthy"}:
                for number, host in item["bindings"]:
                    hosts.setdefault(str(number), host)
        ready = bool(active and not failed and not starting and (not port or str(port) in hosts))
        status = ("failed" if failed else "starting" if starting else "ready" if ready
                  else "running" if active else "stopped")
        detail = {"failed": "Compose 容器启动失败或健康检查失败；请查看容器日志",
                  "starting": "Compose 容器正在启动，等待依赖及健康检查",
                  "ready": "Compose 运行中，已核实本项目容器的宿主机发布端口",
                  "running": "Compose 运行中，但未确认配置端口的本机发布绑定",
                  "stopped": "Compose 服务已停止"}[status]
        return result(status, detail, verified=True, project=project, running=active,
                      listening=ready and bool(port), ports=sorted(map(int, hosts)) if ready else [],
                      openHosts=hosts if ready else {}, containers=own,
                      publishedPort=published_port,
                      foreignPort=bool(port and port in foreign_ports))
    except ComposeError as exc:
        return result(exc.status, str(exc))
    except (KeyError, TypeError, ValueError, IndexError, OSError, AttributeError):
        return result("unverified", "Docker/Compose 信息不完整，无法可靠核实项目及端口归属")


def stop_containers(spec, status, env, timeout):
    """Stop immutable, verified IDs; never remove containers, networks or volumes."""
    if not status.get("verified"):
        return False, status["detail"]
    ids = [item["id"] for item in status["containers"] if item["active"]]
    if ids:
        try:
            _run(spec["docker"] + ["container", "stop", *ids], spec["cwd"], env,
                 time.monotonic() + max(10.0, timeout))
        except ComposeError as exc:
            return False, "停止 Compose 容器未完成；保留管理状态，请稍后重试。" + str(exc)
    return True, None


_lock = threading.Lock()
_cache = {}


def status(app, tokens, env, fresh=False):
    if (app.get("kind") or "service") != "service":
        return None
    spec = command_spec(app.get("command"), tokens, app.get("cwd"))
    if spec is None:
        return None
    if "error" in spec:
        return result("unverified", spec["error"])
    if fresh:
        value = probe(spec, app.get("port"), env)
        last_exit = app.get("lastExit") or {}
        if (value.get("verified") and not value["running"] and
                last_exit.get("status") == "stopped" and
                all(item["finishedAt"] is not None and item["finishedAt"] <= last_exit.get("at", 0) + 1
                    for item in value["containers"])):
            value.update(status="stopped", detail="Compose 服务已停止")
        return value
    key = (app.get("command"), app.get("cwd"), app.get("port"),
           (app.get("lastExit") or {}).get("status"))
    now = time.monotonic()
    with _lock:
        entry = _cache.setdefault(key, {"at": 0, "value": None, "busy": False})
        if not entry["busy"] and now - entry["at"] >= REFRESH_SECONDS:
            entry["busy"] = True

            def refresh():
                value = status(app, tokens, env, fresh=True)
                with _lock:
                    entry.update(at=time.monotonic(), value=value, busy=False)
            threading.Thread(target=refresh, daemon=True).start()
        if entry["value"] is not None and now - entry["at"] < STALE_SECONDS:
            return entry["value"]
    return result("checking", "正在核实 Docker Compose 项目及发布端口")


def invalidate():
    with _lock:
        _cache.clear()
