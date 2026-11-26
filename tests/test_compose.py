import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

import server
from localops_platform import compose


class ComposeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="Compose 中文 空格 ")
        self.addCleanup(self.tmp.cleanup)
        self.cwd = self.tmp.name
        Path(self.cwd, "compose.yaml").write_text("name: example\nservices: {}\n", encoding="utf-8")
        self.app = {**server.Config.APP_DEFAULT, "id": "a1b2c3d4", "name": "示例",
                    "command": "docker compose up --no-build", "cwd": self.cwd, "port": 3000}
        self.spec = self.parse()
        self.config = {"name": "example", "services": {
            "setup": {"restart": "no"}, "web": {"ports": [{"target": 8080, "published": "3000"}], "depends_on": {
                "setup": {"condition": "service_completed_successfully"}}}}}
        self.environment = "COMPOSE_PROJECT_NAME=example\n"
        self.containers = [self.container("web"), self.container("setup", state="exited", ports={})]
        self.calls = []
        compose.invalidate()
        self.addCleanup(compose.invalidate)

    def parse(self, command=None):
        command = command or self.app["command"]
        return compose.command_spec(command, server._simple_command_tokens(command), self.cwd)

    def container(self, service, state="running", ports=None, project="example", cwd=None,
                  code=0, health=None):
        return {"Id": ("a" if service == "web" else "b") * 64,
                "Config": {"Labels": {
                    compose.LABEL + "project": project,
                    compose.LABEL + "service": service,
                    compose.LABEL + "project.working_dir": cwd or self.cwd,
                    compose.LABEL + "project.config_files": str(Path(cwd or self.cwd, "compose.yaml")),
                    compose.LABEL + "oneoff": "False"}},
                "State": {"Status": state, "Running": state == "running", "ExitCode": code,
                          "Error": "", "Health": {"Status": health} if health else {}},
                "NetworkSettings": {"Ports": ports if ports is not None else {
                    "8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": "3000"}]}}}

    def run_docker(self, args, **kwargs):
        self.calls.append((args, kwargs))
        self.assertEqual(kwargs["cwd"], self.cwd)
        self.assertGreater(kwargs["timeout"], 0)
        self.assertLessEqual(kwargs["timeout"], 10)
        self.assertNotIn("shell", kwargs)
        if args[-2:] == ["context", "inspect"]:
            data = [{"Endpoints": {"docker": {"Host": "npipe:////./pipe/dockerDesktopLinuxEngine"}}}]
        elif "config" in args and "--environment" in args:
            return subprocess.CompletedProcess(args, 0, self.environment, "")
        elif "config" in args:
            data = self.config
        elif "ps" in args:
            return subprocess.CompletedProcess(args, 0, "\n".join(item["Id"] for item in self.containers), "")
        elif "inspect" in args:
            data = self.containers
        elif "stop" in args:
            for item in self.containers:
                if item["Id"] in args:
                    item["State"].update(Status="exited", Running=False, ExitCode=0)
                    item["NetworkSettings"]["Ports"] = {}
            return subprocess.CompletedProcess(args, 0, "", "")
        else:
            self.fail("unexpected Docker command: " + repr(args))
        return subprocess.CompletedProcess(args, 0, json.dumps(data), "")

    def probe(self):
        with mock.patch.object(compose.subprocess, "run", side_effect=self.run_docker):
            return compose.probe(self.spec, self.app["port"], {})

    def test_current_project_published_port_and_successful_setup_are_ready(self):
        status = self.probe()
        self.assertEqual(status["status"], "ready")
        self.assertTrue(status["running"])
        self.assertTrue(status["listening"])
        self.assertEqual(status["ports"], [3000])
        self.assertEqual(status["openHosts"], {"3000": "127.0.0.1"})

    def test_other_project_and_moved_directory_are_never_adopted(self):
        self.containers = [self.container("web", project="other")]
        status = self.probe()
        self.assertFalse(status["running"])
        self.assertFalse(status["listening"])
        self.assertTrue(status["foreignPort"])
        self.containers = [self.container("web", cwd=os.path.dirname(self.cwd))]
        status = self.probe()
        self.assertEqual(status["status"], "unverified")
        self.assertFalse(status["running"])

    def test_matching_name_and_directory_with_wrong_compose_file_is_rejected(self):
        self.containers[0]["Config"]["Labels"][compose.LABEL + "project.config_files"] += ".old"
        self.assertEqual(self.probe()["status"], "unverified")

    def test_running_state_and_actual_bindings_are_required(self):
        for state in ("created", "restarting", "paused", "exited", "dead"):
            with self.subTest(state=state):
                self.containers[0]["State"].update(Status=state, Running=state != "exited")
                self.assertFalse(self.probe()["listening"])
        self.containers[0]["State"].update(Status="running", Running=True)
        self.containers[0]["NetworkSettings"]["Ports"] = {}
        self.assertEqual(self.probe()["status"], "running")

    def test_starting_unhealthy_failed_and_stopped_are_distinct(self):
        for updates, expected in [
            ({"Health": {"Status": "starting"}}, "starting"),
            ({"Health": {"Status": "unhealthy"}}, "failed"),
            ({"Status": "exited", "Running": False, "ExitCode": 1}, "failed"),
            ({"Status": "exited", "Running": False, "ExitCode": 0}, "stopped"),
        ]:
            with self.subTest(expected=expected):
                self.containers[0] = self.container("web")
                self.containers[0]["State"].update(updates)
                status = self.probe()
                self.assertEqual(status["status"], expected)
                self.assertFalse(status["listening"])

    def test_failed_setup_blocks_readiness_but_successful_setup_does_not(self):
        self.containers[1]["State"]["ExitCode"] = 2
        self.assertEqual(self.probe()["status"], "failed")

    def test_missing_dependency_waits_instead_of_reporting_ready(self):
        self.containers.pop()
        self.assertEqual(self.probe()["status"], "starting")

    def test_created_but_never_started_project_is_stopped_and_can_be_started(self):
        for item in self.containers:
            item["State"].update(Status="created", Running=False)
        status = self.probe()
        self.assertEqual(status["status"], "stopped")
        self.assertFalse(status["running"])

    def test_stopped_container_does_not_fail_due_to_old_health_result(self):
        self.containers[0]["State"].update(Status="exited", Running=False,
                                         Health={"Status": "unhealthy"})
        self.assertEqual(self.probe()["status"], "stopped")

    def test_windows_poll_does_not_clear_identity_during_manual_stop(self):
        cfg = server.Config(str(Path(self.cwd, "config.json")))
        app = {**self.app, "windowsControllerId": "controller", "windowsRunId": "run"}
        cfg.update(lambda data: data["apps"].append(app))
        groups = {"__windowsController": {"controllerId": "controller"}, "__windowsRuns": {
            "run": {"appId": app["id"], "runId": "run", "running": False, "exitCode": 0}}}
        marker = (app["id"], "run")
        with mock.patch.dict(server.PLATFORM, {"id": "windows"}), \
                mock.patch.dict(server.CAPABILITIES, {"managedProcessIdentity": True}):
            with server.MANUAL_STOP_LOCK:
                server.MANUAL_STOP_TOKENS.add(marker)
            try:
                server.reconcile_windows_runtime(cfg, groups)
            finally:
                with server.MANUAL_STOP_LOCK:
                    server.MANUAL_STOP_TOKENS.discard(marker)
        self.assertEqual(cfg.snapshot()["apps"][0]["windowsRunId"], "run")

    def test_udp_and_unpublished_port_are_not_ready(self):
        self.containers[0]["NetworkSettings"]["Ports"] = {
            "8080/udp": [{"HostIp": "127.0.0.1", "HostPort": "3000"}],
            "8080/tcp": None}
        self.assertFalse(self.probe()["listening"])

    def test_host_bindings_produce_correct_browser_hosts(self):
        for address, host in [("0.0.0.0", "127.0.0.1"), ("::", "[::1]"),
                              ("::1", "[::1]"), ("127.0.0.2", "127.0.0.2"),
                              ("192.168.1.2", "192.168.1.2")]:
            with self.subTest(address=address):
                self.containers[0]["NetworkSettings"]["Ports"]["8080/tcp"][0]["HostIp"] = address
                self.assertEqual(self.probe()["openHosts"], {"3000": host})

    def test_published_binding_must_match_current_compose_configuration(self):
        for binding in [{"target": 8081, "published": "3000"},
                        {"target": 8080, "published": "3001"},
                        {"target": 8080, "published": "3000", "host_ip": "::1"}]:
            with self.subTest(binding=binding):
                self.config["services"]["web"]["ports"] = [binding]
                self.assertFalse(self.probe()["listening"])

    def test_engine_unavailable_timeout_and_bad_json_fail_closed(self):
        for outcome in [OSError("missing"), subprocess.TimeoutExpired("docker", 1),
                        subprocess.CompletedProcess([], 1, "", "secret"),
                        subprocess.CompletedProcess([], 0, "invalid", "")]:
            with self.subTest(outcome=outcome), mock.patch.object(
                    compose.subprocess, "run", side_effect=outcome if isinstance(outcome, Exception) else None,
                    return_value=outcome):
                status = compose.probe(self.spec, 3000, {})
                self.assertIn(status["status"], {"unavailable", "unverified"})
                self.assertFalse(status["listening"])
                self.assertNotIn("secret", status["detail"])

    def test_remote_engine_is_not_a_local_endpoint(self):
        for host in ("tcp://remote:2375", "npipe:////remote/pipe/docker_engine", "unix://remote/path"):
            with self.subTest(host=host), mock.patch.object(compose.subprocess, "run") as run:
                status = compose.probe(self.spec, 3000, {"DOCKER_HOST": host})
            self.assertEqual(status["status"], "unverified")
            run.assert_not_called()

    def test_explicit_files_project_name_profiles_and_chinese_paths_are_preserved(self):
        command = 'docker --context desktop-linux compose -f "配置 文件.yml" --env-file "本机 环境.env" -p custom --profile local up --no-build web'
        self.spec = self.parse(command)
        self.config["name"] = "custom"
        for item in self.containers:
            item["Config"]["Labels"].update({compose.LABEL + "project": "custom",
                compose.LABEL + "project.config_files": str(Path(self.cwd, "配置 文件.yml"))})
        status = self.probe()
        self.assertEqual(status["status"], "ready")
        config_call = next(args for args, _ in self.calls if "--format" in args)
        self.assertEqual(config_call, self.spec["prefix"] + ["config", "--format", "json"])

    def test_compose_file_from_environment_is_used(self):
        self.environment += "COMPOSE_FILE=custom.yaml\n"
        for item in self.containers:
            item["Config"]["Labels"][compose.LABEL + "project.config_files"] = str(Path(self.cwd, "custom.yaml"))
        self.assertTrue(self.probe()["listening"])

    def test_multiple_files_and_project_directory_must_match(self):
        command = 'docker compose --project-directory "项目 目录" -f base.yml -f override.yml -p example up'
        self.spec = self.parse(command)
        for item in self.containers:
            item["Config"]["Labels"].update({
                compose.LABEL + "project.working_dir": str(Path(self.cwd, "项目 目录")),
                compose.LABEL + "project.config_files": ",".join(str(Path(self.cwd, p)) for p in ["base.yml", "override.yml"])})
        self.assertEqual(self.probe()["status"], "ready")

    def test_ambiguous_shell_commands_are_not_guessed_and_wsl_is_unchanged(self):
        for command in ['docker compose up && echo ok', 'docker compose -f "$FILE" up',
                        'docker compose --unknown foo up', 'COMPOSE_PROJECT_NAME=other docker compose up']:
            self.assertIn("error", self.parse(command))
        self.assertIsNone(self.parse("python app.py"))
        self.assertIsNone(self.parse("wsl docker compose up"))
        self.assertIsNone(self.parse("docker run compose"))
        self.assertNotIn("error", self.parse('"C:\\Program Files\\Docker\\docker.exe" compose up'))

    def test_old_manual_stop_history_does_not_hide_a_later_container_failure(self):
        self.app["lastExit"] = {"status": "stopped", "at": 100}
        self.containers[0]["State"].update(Status="exited", Running=False, ExitCode=1,
                                         FinishedAt="2026-11-11T00:00:00Z")
        with mock.patch.object(compose.subprocess, "run", side_effect=self.run_docker):
            status = compose.status(self.app, server._simple_command_tokens(self.app["command"]), {}, fresh=True)
        self.assertEqual(status["status"], "failed")

    def test_oneoff_container_cannot_claim_a_service_endpoint(self):
        self.containers[0]["Config"]["Labels"][compose.LABEL + "oneoff"] = "True"
        self.assertFalse(self.probe()["listening"])

    def test_stop_only_verified_ids_and_preserve_other_projects(self):
        foreign = self.container("web", project="other")
        foreign["Id"] = "c" * 64
        self.containers.append(foreign)
        with mock.patch.object(compose.subprocess, "run", side_effect=self.run_docker):
            status = compose.probe(self.spec, 3000, {})
            self.assertEqual(compose.stop_containers(self.spec, status, {}, 5), (True, None))
            after = compose.probe(self.spec, 3000, {})
        self.assertFalse(after["running"])
        self.assertFalse(after["listening"])
        self.assertTrue(foreign["State"]["Running"])
        stop = next(args for args, _ in self.calls if "stop" in args)
        self.assertEqual(stop, ["docker", "container", "stop", "a" * 64])

    def test_stop_refuses_unverified_identity(self):
        with mock.patch.object(compose.subprocess, "run") as run:
            ok, _ = compose.stop_containers(self.spec, compose.result("unverified", "unknown"), {}, 5)
        self.assertFalse(ok)
        run.assert_not_called()

    def test_polling_does_not_wait_on_docker_and_coalesces_queries(self):
        entered, release = threading.Event(), threading.Event()

        def slow(*args):
            entered.set()
            release.wait(2)
            return compose.result("unavailable", "timeout")

        with mock.patch.object(compose, "probe", side_effect=slow) as query:
            started = time.monotonic()
            first = compose.status(self.app, server._simple_command_tokens(self.app["command"]), {})
            self.assertLess(time.monotonic() - started, 0.2)
            self.assertEqual(first["status"], "checking")
            self.assertTrue(entered.wait(1))
            compose.status(self.app, server._simple_command_tokens(self.app["command"]), {})
            self.assertEqual(query.call_count, 1)
            release.set()

    def test_stale_ready_result_cannot_open_a_page(self):
        key = (self.app["command"], self.cwd, 3000, None)
        with compose._lock:
            compose._cache[key] = {"at": time.monotonic() - 20,
                                   "value": compose.result("ready", "old", listening=True), "busy": True}
        status = compose.status(self.app, server._simple_command_tokens(self.app["command"]), {})
        self.assertEqual(status["status"], "checking")
        self.assertFalse(status["listening"])

    def build_app(self, docker, listeners):
        with mock.patch.object(server, "compose_status", return_value=docker), \
                mock.patch.object(server, "managed_process_index", return_value=({}, {}, {})), \
                mock.patch.object(server, "legacy_managed_pid", return_value=None), \
                mock.patch.object(server, "ps_snapshot", return_value={90: {"comm": "ordinary.exe"}}), \
                mock.patch.object(server, "lsof_cwds", return_value={}):
            return server.build_apps({"apps": [self.app]}, listeners)[0]

    def test_server_accepts_docker_binding_outside_launcher_job(self):
        row = self.build_app(self.probe(), {(90, 3000)})
        self.assertTrue(row["running"])
        self.assertTrue(row["listening"])
        self.assertFalse(row["portOccupied"])
        self.assertIsNone(row["pid"])

    def test_ordinary_process_port_is_still_a_conflict(self):
        self.containers = []
        row = self.build_app(self.probe(), {(90, 3000)})
        self.assertFalse(row["running"])
        self.assertTrue(row["portOccupied"])
        self.assertEqual(row["portOccupiedPid"], 90)

    def test_starting_container_binding_is_not_a_port_conflict(self):
        self.containers[0]["State"]["Health"] = {"Status": "starting"}
        row = self.build_app(self.probe(), {(90, 3000)})
        self.assertFalse(row["listening"])
        self.assertFalse(row["portOccupied"])
        self.assertEqual(row["compose"]["status"], "starting")

    def test_server_stop_checks_identity_before_signalling_launcher(self):
        with mock.patch.object(server, "compose_status", return_value=compose.result("unverified", "wrong path")), \
                mock.patch.dict(server.CAPABILITIES, {"appControl": True}), \
                mock.patch.object(server, "_stop_app_process_and_wait") as stop:
            self.assertEqual(server.stop_app_and_wait(self.app), (False, "wrong path"))
        stop.assert_not_called()

    def test_server_stop_handles_detached_compose_without_native_pid(self):
        with mock.patch.object(compose.subprocess, "run", side_effect=self.run_docker), \
                mock.patch.dict(server.CAPABILITIES, {"appControl": True}), \
                mock.patch.object(server, "managed_pids", return_value=[]):
            self.assertEqual(server.stop_app_and_wait(self.app), (True, None))
        self.assertFalse(self.containers[0]["State"]["Running"])
