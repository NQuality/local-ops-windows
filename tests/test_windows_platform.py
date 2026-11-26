import contextlib
import json
import os
import tempfile
import threading
import unittest
from unittest import mock
from pathlib import Path

import server


WINDOWS = server.PLATFORM["id"] == "windows"


@unittest.skipUnless(WINDOWS, "Windows platform tests")
class WindowsPlatformTests(unittest.TestCase):
    def setUp(self):
        # These tests cover the W2 read-only/fail-closed boundary.  A real
        # portable console from an interactive run may have a controller alive
        # in %LOCALAPPDATA%; do not let that external runtime change this
        # suite's contract.
        self._capabilities = mock.patch.dict(
            server.CAPABILITIES,
            {"appControl": False, "managedProcessIdentity": False},
            clear=False)
        self._capabilities.start()
        self.addCleanup(self._capabilities.stop)
        self._refresh = mock.patch.object(
            server, "refresh_platform_controller",
            return_value=(False, "test controller unavailable"))
        self._refresh.start()
        self.addCleanup(self._refresh.stop)

    def test_default_runtime_root_is_local_appdata(self):
        expected = os.path.abspath(os.path.join(
            os.environ["LOCALAPPDATA"], "LocalOps"))
        self.assertEqual(server.DEFAULT_DATA_DIR, expected)
        self.assertEqual(server.DEFAULT_LOGS_DIR,
                         os.path.join(expected, "Logs"))

    def test_console_listener_does_not_reuse_a_windows_loopback_port(self):
        self.assertFalse(server.ConsoleServer.allow_reuse_address)

    def test_current_and_candidate_process_token_sid_match(self):
        self.assertRegex(server.SELF_UID, r"^S-1-")
        self.assertEqual(server.process_uid(server.SELF_PID), server.SELF_UID)
        with mock.patch.object(
                server, "platform_process_user_id", return_value=None):
            self.assertIsNone(server.process_uid(1234))

    def test_private_acl_and_nonblocking_lock(self):
        with tempfile.TemporaryDirectory() as parent:
            directory = os.path.join(parent, "LocalOps")
            server._ensure_private_dir(directory)
            path = os.path.join(directory, "console.lock")
            first = server.acquire_instance_lock(path)
            self.assertIsNotNone(first)
            try:
                self.assertIsNone(server.acquire_instance_lock(path))
                self.assertEqual(server.platform_storage_health(
                    (("data", directory),), (("config", path),)), [])
            finally:
                server.release_instance_lock(first)
            second = server.acquire_instance_lock(path)
            self.assertIsNotNone(second)
            server.release_instance_lock(second)

    def test_monitor_snapshot_is_current_sid_and_cwd_best_effort(self):
        snapshot = server.ps_snapshot({server.SELF_PID})
        self.assertIn(server.SELF_PID, snapshot)
        self.assertEqual(snapshot[server.SELF_PID]["uid"], server.SELF_UID)
        self.assertIn("ppid", snapshot[server.SELF_PID])
        self.assertIsInstance(server.scan_listeners(), dict)
        with mock.patch(
                "localops_platform.windows.psutil.Process.cwd",
                side_effect=server.sys.modules[
                    "localops_platform.windows"].psutil.AccessDenied()):
            self.assertEqual(server.lsof_cwds({server.SELF_PID}), {})

    def test_listener_dedup_and_snapshot_sid_admission_are_deterministic(self):
        windows = server.sys.modules["localops_platform.windows"]
        listen = windows.psutil.CONN_LISTEN
        connections = [
            mock.Mock(status=listen, pid=4242, laddr=("127.0.0.1", 8080)),
            mock.Mock(status=listen, pid=4242, laddr=("::1", 8080)),
            mock.Mock(status="ESTABLISHED", pid=4242,
                      laddr=("127.0.0.1", 8080)),
        ]
        with mock.patch.object(windows.psutil, "net_connections",
                               return_value=connections):
            self.assertEqual(server.scan_listeners(), {
                (4242, 8080): {"127.0.0.1", "::1"},
            })

        class FakeProcess:
            def __init__(self, pid):
                self.pid = pid

            def name(self):
                return "python.exe"

            def exe(self):
                return r"C:\Python312\python.exe"

            def cmdline(self):
                return [r"C:\Python312\python.exe", "app.py"]

            def create_time(self):
                return 1.0

            def cpu_percent(self, interval=None):
                return 1.5

            def memory_percent(self):
                return 2.5

            def ppid(self):
                return 100

        with mock.patch.object(windows.psutil, "process_iter",
                               return_value=[FakeProcess(4242), FakeProcess(4343)]), \
                mock.patch.object(windows, "process_user_id",
                                  side_effect=[server.SELF_UID, None]):
            snapshot = server.ps_snapshot()
        self.assertEqual(set(snapshot), {4242})
        self.assertEqual(snapshot[4242]["uid"], server.SELF_UID)
        self.assertIn("app.py", snapshot[4242]["args"])

    def test_state_controller_failure_is_local_degradation(self):
        app = {**server.Config.APP_DEFAULT, "id": "deadbeef",
               "windowsControllerId": "controller-id",
               "windowsRunId": "run-id"}
        cfg = {**server.Config.DEFAULT, "apps": [app]}
        w2_capabilities = dict(server.CAPABILITIES)
        w2_capabilities["managedProcessIdentity"] = True
        with mock.patch.dict(server.CAPABILITIES, w2_capabilities, clear=True), \
                mock.patch.object(server, "_windows_controller_groups",
                                  side_effect=RuntimeError("controller failed")), \
                mock.patch.object(server, "build_services", return_value=([], {})), \
                mock.patch.object(server, "build_watched", return_value=[]), \
                mock.patch.object(server, "build_apps", return_value=[]):
            state = server.build_state(cfg, 9600, {})
        self.assertTrue(state["degraded"])
        self.assertEqual(state["degradedReasons"][0]["component"],
                         "managedIdentity")

    def test_health_never_runs_process_scans(self):
        with tempfile.TemporaryDirectory() as parent:
            data = os.path.join(parent, "data")
            icons = os.path.join(data, "icons")
            logs = os.path.join(data, "Logs")
            for path in (data, icons, logs):
                server._ensure_private_dir(path)
            config_path = os.path.join(data, "config.json")
            cfg = server.Config(config_path)
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(server, "DATA_DIR", data))
                stack.enter_context(mock.patch.object(server, "ICONS_DIR", icons))
                stack.enter_context(mock.patch.object(server, "LOGS_DIR", logs))
                stack.enter_context(mock.patch.object(server, "CONFIG_PATH", config_path))
                scan = stack.enter_context(mock.patch.object(server, "scan_listeners"))
                ps = stack.enter_context(mock.patch.object(server, "ps_snapshot"))
                health = server.build_health(cfg)
            self.assertEqual(health["platform"]["id"], "windows")
            self.assertFalse(health["capabilities"]["appControl"])
            scan.assert_not_called()
            ps.assert_not_called()

    def test_direct_control_helpers_are_also_fail_closed(self):
        self.assertFalse(server.stop_pid_tree(123)[0])
        self.assertFalse(server.stop_app_and_wait({"id": "deadbeef"})[0])
        self.assertFalse(server.stop_app_for_update(
            mock.Mock(), {"id": "deadbeef"})[0])
        self.assertFalse(server.attach_app_process(
            mock.Mock(), "deadbeef", {"kind": "service"}, 123)[0])
        self.assertEqual(server.http_get("http://127.0.0.1:9600/", 9600),
                         (None, None))
        self.assertEqual(server.fetch_favicon(9600), (None, None))
        with self.assertRaisesRegex(RuntimeError, "不支持"):
            server.schedule_console_restart(mock.Mock(), 9600)
        class FakeServer:
            def __init__(self):
                self.stopped = threading.Event()

            def shutdown(self):
                self.stopped.set()

        fake_server = FakeServer()
        with mock.patch.object(server.time, "sleep", return_value=None), \
                mock.patch.object(server.subprocess, "Popen") as popen, \
                mock.patch.object(server.os, "kill") as kill:
            server.schedule_console_stop(fake_server)
            self.assertTrue(fake_server.stopped.wait(1))
        popen.assert_not_called()
        kill.assert_not_called()

    def test_native_picker_self_check_failure_downgrades_with_reason(self):
        picker = server.sys.modules["localops_platform.windows_picker"]
        with mock.patch.object(
                picker, "probe_native_picker",
                side_effect=RuntimeError("COM probe failed")):
            ok, reason = server.refresh_platform_native_picker()
        self.assertFalse(ok)
        self.assertFalse(server.CAPABILITIES["nativePicker"])
        self.assertIn("COM probe failed", reason)
        self.assertEqual(
            server.platform_capability_reasons()["nativePicker"], reason)
        # Restore the real capability without displaying a dialog.
        self.assertTrue(server.refresh_platform_native_picker()[0])


@unittest.skipUnless(WINDOWS, "Windows native picker API tests")
class WindowsNativePickerApiTests(unittest.TestCase):
    def setUp(self):
        from tests.test_hardening import HttpHarness
        self._capabilities = mock.patch.dict(
            server.CAPABILITIES, {"nativePicker": True}, clear=False)
        self._capabilities.start()
        self.addCleanup(self._capabilities.stop)
        self.h = HttpHarness()
        self.headers = {"Content-Type": "application/json"}

    def tearDown(self):
        self.h.close()

    def request(self, payload):
        return self.h.request(
            "POST", "/api/pick", json.dumps(payload), self.headers)

    def test_directory_selection_success_with_unicode_and_spaces(self):
        with tempfile.TemporaryDirectory() as parent:
            selected = os.path.join(parent, "工作 区 café")
            os.mkdir(selected)
            with mock.patch.object(
                    server, "pick_path", return_value=(selected, False)):
                status, result, _ = self.request({"what": "dir"})
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        self.assertEqual(result["path"], os.path.abspath(selected))

    def test_script_selection_success_quotes_windows_path(self):
        with tempfile.TemporaryDirectory() as parent:
            folder = os.path.join(parent, "脚本 空间 café")
            os.mkdir(folder)
            selected = os.path.join(folder, "启动 任务.py")
            Path(selected).write_text("raise SystemExit('must not run')\n",
                                      encoding="utf-8")
            marker = selected + ".executed"
            with mock.patch.object(
                    server, "pick_path", return_value=(selected, False)), \
                    mock.patch.object(server.subprocess, "run") as run, \
                    mock.patch.object(server.subprocess, "Popen") as popen:
                status, result, _ = self.request({"what": "script"})
            self.assertFalse(os.path.exists(marker))
            run.assert_not_called()
            popen.assert_not_called()
        self.assertEqual(status, 200)
        self.assertEqual(result["path"], os.path.abspath(selected))
        self.assertEqual(
            result["command"], 'python -- "%s"' % os.path.abspath(selected))

    def test_cancel_is_not_an_error_and_preserves_frontend_contract(self):
        with mock.patch.object(
                server, "pick_path", return_value=(None, True)):
            status, result, _ = self.request({"what": "dir"})
        self.assertEqual(status, 200)
        self.assertEqual(result, {"ok": False, "canceled": True})

    def test_invalid_what_and_extra_fields_are_rejected_before_picker(self):
        with mock.patch.object(server, "pick_path") as picker:
            status, result, _ = self.request({"what": "file"})
            self.assertEqual(status, 400)
            self.assertIn("dir/script", result["error"])
            status, result, _ = self.request({
                "what": "dir", "command": "calc.exe",
            })
            self.assertEqual(status, 400)
            self.assertIn("只允许 what", result["error"])
        picker.assert_not_called()

    def test_missing_and_mismatched_result_types_fail(self):
        with tempfile.TemporaryDirectory() as parent:
            directory = os.path.join(parent, "workspace")
            os.mkdir(directory)
            file_path = os.path.join(parent, "job.cmd")
            Path(file_path).write_text("exit /b 0\n", encoding="utf-8")
            cases = (
                (os.path.join(parent, "missing"), "dir", "不存在"),
                (file_path, "dir", "必须是目录"),
                (directory, "script", "必须是普通文件"),
            )
            for selected, what, message in cases:
                with self.subTest(what=what, selected=selected), \
                        mock.patch.object(
                            server, "pick_path", return_value=(selected, False)):
                    status, result, _ = self.request({"what": what})
                    self.assertEqual(status, 422)
                    self.assertIn(message, result["error"])

    def test_device_pipe_network_and_reserved_paths_are_rejected(self):
        paths = (
            r"\\.\PIPE\LocalOps-test",
            r"\\?\C:\Windows\notepad.exe",
            r"\Device\HarddiskVolume1\Windows",
            r"\\server\share\job.cmd",
            r"C:\NUL.txt",
            r"C:\folder\file.txt:stream",
        )
        for selected in paths:
            with self.subTest(selected=selected), mock.patch.object(
                    server, "pick_path", return_value=(selected, False)):
                status, result, _ = self.request({"what": "script"})
                self.assertEqual(status, 422)
                self.assertFalse(result["ok"])

    def test_unavailable_picker_uses_real_capability_reason(self):
        reason = "Windows 原生选择器不可用: COM 自检失败"
        with mock.patch.dict(
                server.CAPABILITIES, {"nativePicker": False}, clear=False), \
                mock.patch.object(
                    server, "platform_native_picker_issue", return_value=reason):
            status, result, _ = self.request({"what": "dir"})
        self.assertEqual(status, 501)
        self.assertEqual(result["capability"], "nativePicker")
        self.assertEqual(result["error"], reason)


@unittest.skipUnless(WINDOWS, "Windows fail-closed API tests")
class WindowsFailClosedApiTests(unittest.TestCase):
    def setUp(self):
        # The harness must remain independent from a controller left running
        # by a real local portable session.
        self._capabilities = mock.patch.dict(
            server.CAPABILITIES,
            {"appControl": False, "managedProcessIdentity": False},
            clear=False)
        self._capabilities.start()
        self.addCleanup(self._capabilities.stop)
        self._refresh = mock.patch.object(
            server, "refresh_platform_controller",
            return_value=(False, "test controller unavailable"))
        self._refresh.start()
        self.addCleanup(self._refresh.stop)
        from tests.test_hardening import HttpHarness
        self.h = HttpHarness()
        app = {**server.Config.APP_DEFAULT, "id": "deadbeef",
               "name": "Preview", "command": "echo no", "kind": "service"}
        self.h.cfg.update(lambda data: data["apps"].append(app))
        self.headers = {"Content-Type": "application/json"}

    def tearDown(self):
        self.h.close()

    def assert_unsupported(self, method, path, payload=None, capability=None):
        body = None if payload is None else json.dumps(payload)
        status, result, _ = self.h.request(
            method, path, body, self.headers if body is not None else None)
        self.assertEqual(status, 501, (method, path, result))
        self.assertEqual(result["code"], "PLATFORM_CAPABILITY_UNSUPPORTED")
        if capability:
            self.assertEqual(result["capability"], capability)

    def test_all_control_and_network_entrypoints_fail_closed(self):
        cases = [
            ("POST", "/api/kill", {"pid": 1}, "processKill"),
            ("POST", "/api/apps/deadbeef/start", {}, "appControl"),
            ("POST", "/api/apps/deadbeef/stop", {}, "appControl"),
            ("POST", "/api/apps/deadbeef/restart", {}, "appControl"),
            ("POST", "/api/apps/deadbeef/attach", {"pid": 1}, "appAttach"),
            ("POST", "/api/apps/deadbeef/favicon", {}, "faviconFetch"),
            ("POST", "/api/console/restart", {}, "consoleControl"),
        ]
        for method, path, payload, capability in cases:
            with self.subTest(path=path):
                self.assert_unsupported(method, path, payload, capability)

    def test_console_self_stop_is_available_without_enabling_restart_or_kill(self):
        with mock.patch.object(server, "schedule_console_stop") as schedule:
            status, result, _ = self.h.request(
                "POST", "/api/console/stop", json.dumps({}), self.headers)
        self.assertEqual(status, 200, result)
        self.assertTrue(result["ok"])
        self.assertEqual(result["pid"], server.SELF_PID)
        schedule.assert_called_once_with(self.h.httpd)
        self.assertFalse(server.CAPABILITIES["consoleControl"])
        self.assertFalse(server.CAPABILITIES["processKill"])

    def test_console_self_stop_rejects_all_caller_selected_targets(self):
        for payload in (
                {"pid": server.SELF_PID},
                {"program": "taskkill.exe"},
                {"command": "shutdown controller"}):
            with self.subTest(payload=payload), mock.patch.object(
                    server, "schedule_console_stop") as schedule:
                status, result, _ = self.h.request(
                    "POST", "/api/console/stop", json.dumps(payload),
                    self.headers)
                self.assertEqual(status, 400, result)
                self.assertIn("不接受", result["error"])
                schedule.assert_not_called()

    def test_attach_pid_stop_before_update_and_identity_delete_fail_closed(self):
        self.assert_unsupported(
            "POST", "/api/apps",
            {"name": "x", "command": "echo x", "attachPid": 1},
            "appAttach")
        self.assert_unsupported(
            "PUT", "/api/apps/deadbeef",
            {"name": "renamed", "stopBeforeUpdate": True}, "appControl")
        self.h.cfg.update(lambda data: data["apps"][0].update({
            "lastPid": 99, "lastPgid": 99, "runToken": "old-token"}))
        self.assert_unsupported(
            "DELETE", "/api/apps/deadbeef", None, "appControl")

    def test_safe_crud_remains_available(self):
        status, result, _ = self.h.request(
            "PUT", "/api/apps/deadbeef",
            json.dumps({"name": "Renamed"}), self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(result["name"], "Renamed")
        status, result, _ = self.h.request(
            "POST", "/api/apps/reorder", json.dumps({"ids": ["deadbeef"]}),
            self.headers)
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        status, created, _ = self.h.request(
            "POST", "/api/apps",
            json.dumps({"name": "Safe", "command": "echo safe"}),
            self.headers)
        self.assertEqual(status, 200)
        self.assertRegex(created["id"], r"^[0-9a-f]{8}$")
        status, result, _ = self.h.request(
            "DELETE", "/api/apps/%s" % created["id"])
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])


class FrontendCapabilityContractTests(unittest.TestCase):
    def test_windows_w2_capability_reason_and_force_confirmation_exist(self):
        root = os.path.dirname(os.path.dirname(__file__))
        app = Path(root, "static", "app.js").read_text(encoding="utf-8")
        index = Path(root, "static", "index.html").read_text(encoding="utf-8")
        core = Path(root, "static", "js", "core.js").read_text(encoding="utf-8")
        launch = Path(root, "static", "js", "launchpad.js").read_text(encoding="utf-8")
        services = Path(root, "static", "js", "services.js").read_text(encoding="utf-8")
        console_control = Path(
            root, "static", "js", "console_control.js").read_text(encoding="utf-8")
        self.assertIn("platformBadge", app)
        self.assertIn("shortcutModifier", app)
        self.assertIn("pasteShortcutHint", app)
        self.assertIn('id="pasteShortcutHint"', index)
        self.assertIn("hasCapability", core)
        self.assertIn("capabilityReasons", core)
        self.assertIn("hasCapability('appControl')", launch)
        self.assertIn("强制终止受控 Job", launch)
        self.assertIn("{ force: true }", launch)
        self.assertIn("TerminateJobObject", launch)
        self.assertIn("hasCapability('processKill')", services)
        self.assertIn("button.hidden = !available", services)
        self.assertIn("syncProcessKillControl(r.kill)", services)
        self.assertIn("consoleControlState", app)
        self.assertIn("consoleStop", console_control)
        self.assertIn("总控台.exe", console_control)


if __name__ == "__main__":
    unittest.main()
