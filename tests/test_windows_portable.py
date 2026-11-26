import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from tools import build_windows_portable as portable


WINDOWS = os.name == "nt"
STAGE_ENV = "LOCALOPS_PORTABLE_STAGE"
UAT_ENV = "LOCALOPS_PORTABLE_UAT"


class PortableBuildContractTests(unittest.TestCase):
    def test_build_requirements_are_complete_and_exact(self):
        self.assertEqual(portable.build_requirement_pins(), {
            "psutil": "7.2.2", "pywin32": "312", "altgraph": "0.17.5",
            "packaging": "25.0", "pefile": "2024.8.26", "pyinstaller": "6.22.2",
            "pyinstaller-hooks-contrib": "2026.6", "pywin32-ctypes": "0.2.3",
            "setuptools": "80.9.0",
        })

    def test_staging_refuses_an_existing_or_source_path(self):
        with tempfile.TemporaryDirectory() as root:
            existing = Path(root, "build")
            existing.mkdir()
            with self.assertRaisesRegex(portable.PortableBuildError, "尚不存在"):
                portable.is_safe_staging_dir(existing)
        with self.assertRaisesRegex(portable.PortableBuildError, "源码"):
            portable.is_safe_staging_dir(portable.ROOT)

    def test_manifest_and_normalized_zip_are_repeatable(self):
        with tempfile.TemporaryDirectory() as root:
            package = Path(root, portable.PACKAGE_NAME)
            package.mkdir()
            Path(package, "alpha.txt").write_text("alpha\n", encoding="utf-8")
            Path(package, "nested").mkdir()
            Path(package, "nested", "中文.txt").write_text("beta\n", encoding="utf-8")
            portable.write_manifest(package)
            portable.verify_manifest(package)
            archive = Path(root, "portable-test.zip")
            portable.write_archive(package, archive)
            portable.verify_archive(package, archive)
            portable.verify_repeatable_archive(package, archive)

    def test_pyinstaller_build_environment_is_deterministic(self):
        completed = mock.Mock(returncode=0, stdout="")
        with mock.patch.dict(os.environ, {
                "PYTHONHASHSEED": "random",
                "SOURCE_DATE_EPOCH": "999999999",
                "LOCALOPS_TEST_SENTINEL": "preserved",
        }), mock.patch.object(
                portable.subprocess, "run", return_value=completed) as run:
            portable.run_checked(["python", "-m", "PyInstaller"], portable.ROOT)
        environment = run.call_args.kwargs["env"]
        self.assertEqual(environment["PYTHONHASHSEED"], "0")
        self.assertEqual(
            environment["SOURCE_DATE_EPOCH"], str(portable.SOURCE_DATE_EPOCH))
        self.assertEqual(environment["LOCALOPS_TEST_SENTINEL"], "preserved")


@unittest.skipUnless(WINDOWS, "Windows portable controller command tests")
class FrozenControllerCommandTests(unittest.TestCase):
    def test_frozen_controller_uses_a_sibling_executable_not_python_m(self):
        from localops_platform import windows_controller as controller
        with tempfile.TemporaryDirectory() as root:
            console = Path(root, "总控台.exe")
            companion = Path(root, controller.PORTABLE_CONTROLLER_NAME)
            console.touch()
            companion.touch()
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "executable", str(console)):
                command = controller.controller_command(root, root)
        self.assertEqual(command[0], str(companion))
        self.assertNotIn("-m", command)
        self.assertIn("--serve", command)


@unittest.skipUnless(WINDOWS and bool(os.environ.get(STAGE_ENV)),
                     "requires a real Windows portable staging package")
class PortableIntegrationTests(unittest.TestCase):
    """Run only after tools/build_windows_portable.py made an explicit stage."""

    def setUp(self):
        self.stage = Path(os.environ[STAGE_ENV]).resolve()
        self.archive = self.stage / "portable-test.zip"
        self.source_package = self.stage / portable.PACKAGE_NAME
        portable.validate_installation_tree(self.source_package)
        portable.verify_manifest(self.source_package)
        portable.verify_archive(self.source_package, self.archive)
        self.tmp = tempfile.TemporaryDirectory(prefix="总控台 W3 portable 测试 ")
        self.root = Path(self.tmp.name, "中文 空格 解压")
        with portable.zipfile.ZipFile(self.archive) as zip_file:
            zip_file.extractall(self.root)
        self.package = self.root / portable.PACKAGE_NAME
        self.console = self.package / portable.CONSOLE_NAME
        self.controller_exe = self.package / portable.CONTROLLER_NAME
        self.local_appdata = Path(self.tmp.name, "Local AppData")
        self.data_dir = self.local_appdata / "LocalOps"
        self.processes = []
        self.controller_data_dirs = []
        self.controller_processes = []

    def tearDown(self):
        try:
            for data_dir in [self.data_dir, *self.controller_data_dirs]:
                self._stop_running_controller(data_dir)
            self._wait_controller_processes()
        finally:
            for process in self.processes:
                if process.poll() is None:
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=8)
            self.tmp.cleanup()

    def _environment(self):
        system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        self.assertTrue(system_root)
        # No Python directory is inherited: both EXEs must boot from their own
        # one-dir runtime.  Only Windows system paths needed by cmd/PowerShell
        # test commands remain.
        result = {
            "SystemRoot": system_root,
            "WINDIR": system_root,
            "PATH": os.path.join(system_root, "System32"),
            "TEMP": str(Path(self.tmp.name, "Temp")),
            "TMP": str(Path(self.tmp.name, "Temp")),
            "LOCALAPPDATA": str(self.local_appdata),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        Path(result["TEMP"]).mkdir(parents=True, exist_ok=True)
        return result

    @staticmethod
    def _free_console_port():
        for port in range(9600, 9610):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                try:
                    probe.bind(("127.0.0.1", port))
                    return port
                except OSError:
                    continue
        raise AssertionError("no free console port")

    @staticmethod
    def _free_port():
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            return probe.getsockname()[1]

    def _start_console(self, port):
        process = subprocess.Popen(
            [str(self.console), "--no-browser", "--preferred-port", str(port)],
            cwd=str(self.package), env=self._environment(), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.processes.append(process)
        self._wait_health(port)
        return process

    def _wait_health(self, port, timeout=15):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            try:
                code, body = self._request(port, "GET", "/api/health")
                if code == 200 and body.get("status") in {"ok", "degraded"}:
                    return body
                last = (code, body)
            except (ConnectionError, OSError, http.client.HTTPException):
                pass
            time.sleep(.1)
        self.fail("packaged HTTP server did not become healthy: %r" % (last,))

    def _wait_default_health(self, timeout=15):
        """Find the normal no-argument GUI entry's selected loopback port."""
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            for port in range(9600, 9610):
                try:
                    # A user's already-running (and possibly unhealthy) local
                    # console must not consume most of this test's bounded
                    # startup window before we reach the new instance's port.
                    code, body = self._request(port, "GET", "/api/health",
                                               timeout=.5)
                    if code == 200 and body.get("status") in {"ok", "degraded"}:
                        return port, body
                    last = (port, code, body)
                except (ConnectionError, OSError, http.client.HTTPException):
                    continue
            time.sleep(.1)
        self.fail("default packaged GUI entry did not become healthy: %r" % (last,))

    @staticmethod
    def _request(port, method, path, payload=None, timeout=8):
        body = None if payload is None else json.dumps(payload)
        headers = {} if payload is None else {"Content-Type": "application/json"}
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read()
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
            return response.status, parsed
        finally:
            connection.close()

    def _wait_state(self, port, app_id=None, predicate=lambda value: True, timeout=12):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            code, state = self._request(port, "GET", "/api/state")
            self.assertEqual(code, 200, state)
            value = state if app_id is None else next(
                (item for item in state["apps"] if item["id"] == app_id), None)
            last = value
            if value is not None and predicate(value):
                return value
            time.sleep(.1)
        self.fail("expected packaged state was not observed: %r" % (last,))

    def _controller_request(self, message, payload=None, data_dir=None):
        from localops_platform import windows_controller as controller
        return controller.request(str(data_dir or self.data_dir), message, payload or {},
                                  timeout_ms=8000)

    def _stop_running_controller(self, data_dir=None):
        try:
            before = self._controller_request("ping", data_dir=data_dir)
            import psutil
            process = psutil.Process(before["controller"]["pid"])
            self.controller_processes.append((process.pid, process.create_time()))
            self._controller_request("shutdown", data_dir=data_dir)
        except Exception:
            pass

    def _wait_controller_processes(self):
        import psutil
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            live = []
            for pid, created in self.controller_processes:
                try:
                    process = psutil.Process(pid)
                    if process.is_running() and process.create_time() == created:
                        live.append(pid)
                except psutil.Error:
                    pass
            if not live:
                return
            time.sleep(.1)
        self.fail("packaged controller did not close its log handle: %r" % live)

    @staticmethod
    def _wait_gone(pids, timeout=10):
        import psutil
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not any(psutil.pid_exists(int(pid)) for pid in pids):
                return True
            time.sleep(.1)
        return False

    def test_packaged_server_single_instance_reconnect_resources_and_boundaries(self):
        port = self._free_console_port()
        first = self._start_console(port)
        state = self._wait_state(port)
        self.assertTrue(state["capabilities"]["appControl"], state)
        self.assertTrue(state["capabilities"]["managedProcessIdentity"], state)
        self.assertTrue(state["capabilities"]["nativePicker"], state)
        self.assertTrue(state["capabilities"]["consoleStop"], state)
        self.assertFalse(state["capabilities"]["consoleControl"], state)
        self.assertNotIn("nativePicker", state.get("capabilityReasons", {}))
        self.assertFalse(state["capabilities"]["processKill"])
        self.assertFalse(state["capabilities"]["appAttach"])

        for route in ("/", "/themes/ops.css", "/themes/ops.json",
                      "/fonts/GeistMono-Variable.woff2", "/assets/brand-mark.png",
                      "/favicon.ico"):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
            connection.request("GET", route)
            response = connection.getresponse()
            self.assertEqual(response.status, 200, route)
            self.assertTrue(response.read(), route)
            connection.close()

        ping = self._controller_request("ping")
        controller_pid = ping["controller"]["pid"]
        import psutil
        self.assertEqual(Path(psutil.Process(first.pid).exe()).resolve(), self.console.resolve())
        self.assertEqual(Path(psutil.Process(controller_pid).exe()).resolve(),
                         self.controller_exe.resolve())

        second = subprocess.Popen(
            [str(self.console), "--no-browser", "--preferred-port", str(port)],
            cwd=str(self.package), env=self._environment(), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.processes.append(second)
        self.assertEqual(second.wait(timeout=10), 0)
        self.assertEqual(self._controller_request("ping")["controller"]["pid"], controller_pid)

        service_port = self._free_port()
        powershell = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell",
                                  "v1.0", "powershell.exe")
        listener_command = (f'"{powershell}" -NoProfile -Command '
                            f'"$l=New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback,{service_port});'
                            '$l.Start();while($true){Start-Sleep -Milliseconds 200}"')
        code, created = self._request(port, "POST", "/api/apps", {
            "name": "portable listener", "command": listener_command, "cwd": str(self.tmp.name),
            "port": service_port, "kind": "service",
        })
        self.assertEqual(code, 200, created)
        listener_id = created["id"]
        code, started = self._request(port, "POST", f"/api/apps/{listener_id}/start", {})
        self.assertEqual(code, 200, started)
        self._wait_state(port, listener_id, lambda item: item["running"] and item["listening"])
        code, stopped = self._request(port, "POST", f"/api/apps/{listener_id}/stop", {"force": True})
        self.assertEqual(code, 200, stopped)
        self._wait_state(port, listener_id, lambda item: not item["running"])

        restart_port = self._free_port()
        code, created = self._request(port, "POST", "/api/apps", {
            "name": "portable restart service",
            "command": subprocess.list2cmdline([
                sys.executable, "-m", "http.server", str(restart_port),
                "--bind", "127.0.0.1",
            ]),
            "cwd": str(self.tmp.name), "port": restart_port, "kind": "service",
        })
        self.assertEqual(code, 200, created)
        app_id = created["id"]
        code, started = self._request(port, "POST", f"/api/apps/{app_id}/start", {})
        self.assertEqual(code, 200, started)
        self._wait_state(port, app_id, lambda item: item["running"] and item["listening"])
        run_id = next(item["runId"] for item in self._controller_request("status")["runs"]
                      if item["appId"] == app_id and item["running"])

        # The page self-stop closes only the packaged HTTP process.  The
        # controller and its exact Job must survive and be recognized by a
        # fresh packaged HTTP process.
        code, stopped_console = self._request(
            port, "POST", "/api/console/stop", {})
        self.assertEqual(code, 200, stopped_console)
        self.assertTrue(stopped_console["ok"])
        self.assertEqual(first.wait(timeout=10), 0)
        self._wait_health(port, timeout=.2) if False else None
        self.assertTrue(psutil.pid_exists(controller_pid))
        self.assertEqual(self._controller_request("status")["controller"]["pid"], controller_pid)
        resumed = self._start_console(port)
        self._wait_state(port, app_id, lambda item: item["running"] and item["listening"])
        self.assertEqual(next(item["runId"] for item in self._controller_request("status")["runs"]
                              if item["appId"] == app_id and item["running"]), run_id)
        code, restarted = self._request(port, "POST", f"/api/apps/{app_id}/restart", {})
        self.assertEqual(code, 200, restarted)
        self._wait_state(port, app_id, lambda item: item["running"])
        restarted_run_id = next(item["runId"] for item in self._controller_request("status")["runs"]
                                if item["appId"] == app_id and item["running"])
        self.assertNotEqual(restarted_run_id, run_id)
        code, stopped = self._request(port, "POST", f"/api/apps/{app_id}/stop", {})
        self.assertEqual(code, 200, stopped)
        self._wait_state(port, app_id, lambda item: not item["running"])

        for suffix, command, expected in (
            ("0", "exit /b 0", "succeeded"),
            ("1", "exit /b 130", "canceled"),
            ("2", "exit /b 7", "failed"),
        ):
            code, task = self._request(port, "POST", "/api/apps", {
                "name": "portable task " + suffix, "command": command,
                "cwd": str(self.tmp.name), "kind": "task",
            })
            self.assertEqual(code, 200, task)
            code, result = self._request(port, "POST", f"/api/apps/{task['id']}/start", {})
            self.assertEqual(code, 200, result)
            terminal = self._wait_state(
                port, task["id"], lambda item: not item["running"]
                and (item.get("lastExit") or {}).get("status") == expected)
            self.assertEqual(terminal["lastExit"]["status"], expected)

        code, task = self._request(port, "POST", "/api/apps", {
            "name": "portable stopped task", "command": "ping -t 127.0.0.1 >nul",
            "cwd": str(self.tmp.name), "kind": "task",
        })
        self.assertEqual(code, 200, task)
        code, result = self._request(port, "POST", f"/api/apps/{task['id']}/start", {})
        self.assertEqual(code, 200, result)
        self._wait_state(port, task["id"], lambda item: item["running"])
        code, result = self._request(port, "POST", f"/api/apps/{task['id']}/stop", {"force": True})
        self.assertEqual(code, 200, result)
        terminal = self._wait_state(
            port, task["id"], lambda item: not item["running"]
            and (item.get("lastExit") or {}).get("status") == "stopped")
        self.assertEqual(terminal["lastExit"]["status"], "stopped")

        for status, path, payload in (
            (501, "/api/kill", {"pid": os.getpid()}),
            (501, f"/api/apps/{app_id}/attach", {"pid": os.getpid()}),
            (501, f"/api/apps/{app_id}/favicon", {}),
            (501, "/api/console/restart", {}),
        ):
            actual, result = self._request(port, "POST", path, payload)
            self.assertEqual(actual, status, result)

        self.assertTrue(self.data_dir.is_dir())
        self.assertTrue((self.data_dir / "controller.secret").is_file())
        self.assertTrue((self.data_dir / "Logs" / "controller.log").is_file())
        banned = {"config.json", "controller.secret", "controller.json", "controller-state.json"}
        self.assertFalse(any(path.name in banned for path in self.package.rglob("*")))
        code, stopped_console = self._request(
            port, "POST", "/api/console/stop", {})
        self.assertEqual(code, 200, stopped_console)
        self.assertEqual(resumed.wait(timeout=10), 0)

    @unittest.skipUnless(os.environ.get(UAT_ENV) == "1",
                         "requires explicit interactive portable UAT")
    def test_default_gui_entry_opens_loopback_browser_without_system_python(self):
        """The no-argument double-click path is windowed and opens its URL."""
        import pefile

        # IMAGE_SUBSYSTEM_WINDOWS_GUI means the normal user-facing entry does
        # not retain a console window.  The controller intentionally remains
        # a console binary because it also contains the bounded CTRL_BREAK
        # helper used for a verified Job only.
        console_pe = pefile.PE(str(self.console), fast_load=True)
        try:
            self.assertEqual(console_pe.OPTIONAL_HEADER.Subsystem, 2)
            self.assertEqual(console_pe.OPTIONAL_HEADER.DATA_DIRECTORY[4].Size, 0,
                             "the local portable console must remain unsigned")
        finally:
            console_pe.close()
        controller_pe = pefile.PE(str(self.controller_exe), fast_load=True)
        try:
            self.assertEqual(controller_pe.OPTIONAL_HEADER.DATA_DIRECTORY[4].Size, 0,
                             "the local portable controller must remain unsigned")
        finally:
            controller_pe.close()

        process = subprocess.Popen(
            [str(self.console)], cwd=str(self.package),
            env=self._environment(), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.processes.append(process)
        try:
            port, _health = self._wait_default_health()
        except AssertionError as exc:
            log_path = self.data_dir / "Logs" / "console.log"
            log = (log_path.read_text(encoding="utf-8", errors="replace")
                   if log_path.is_file() else "<missing>")
            data_entries = ([item.name for item in self.data_dir.iterdir()]
                            if self.data_dir.is_dir() else [])
            self.fail("%s; process_exit=%r, data_entries=%r, console_log=%s" % (
                exc, process.poll(), data_entries, log[-2000:]))
        expected_url = "http://127.0.0.1:%d/" % port
        console_log = self.data_dir / "Logs" / "console.log"
        deadline = time.monotonic() + 10
        observed = ""
        while time.monotonic() < deadline:
            if console_log.is_file():
                observed = console_log.read_text(
                    encoding="utf-8", errors="replace")
                if "已请求默认浏览器打开: %s" % expected_url in observed:
                    break
            time.sleep(.1)
        self.assertIn("已请求默认浏览器打开: %s" % expected_url, observed)
        self.assertNotIn("python", self._environment()["PATH"].casefold())
        process.terminate()
        process.wait(timeout=10)

    def test_packaged_controller_force_and_crash_leave_no_orphans(self):
        import psutil
        isolated_data = Path(self.tmp.name, "controller data")
        isolated_logs = Path(self.tmp.name, "controller logs")
        isolated_data.mkdir()
        isolated_logs.mkdir()
        self.controller_data_dirs.append(isolated_data)
        process = subprocess.Popen(
            [str(self.controller_exe), "--serve", "--data-dir", str(isolated_data),
             "--logs-dir", str(isolated_logs)], cwd=str(self.package), env=self._environment(),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.processes.append(process)
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            try:
                ping = self._controller_request("ping", data_dir=isolated_data)
                break
            except Exception:
                time.sleep(.1)
        else:
            self.fail("packaged controller did not start")
        ignore_code = (
            "import signal,subprocess,sys,time; "
            "signal.signal(signal.SIGBREAK, lambda *_: None); "
            "subprocess.Popen([sys.executable, '-c', "
            "'import signal,time; signal.signal(signal.SIGBREAK, lambda *_: None); time.sleep(60)']); "
            "time.sleep(60)"
        )
        ignore_break = subprocess.list2cmdline([sys.executable, "-c", ignore_code])
        run = self._controller_request("start", {
            "appId": "abababab", "command": ignore_break, "cwd": str(self.tmp.name),
            "kind": "service", "env": self._environment(),
        }, data_dir=isolated_data)
        deadline = time.monotonic() + 6
        pids = []
        while time.monotonic() < deadline:
            status = self._controller_request("status", data_dir=isolated_data)
            record = next(item for item in status["runs"] if item["runId"] == run["runId"])
            pids = record["pids"]
            if len(pids) >= 3:
                break
            time.sleep(.1)
        self.assertGreaterEqual(len(pids), 3, "packaged controller lost the Job process tree")
        timed_out = self._controller_request("stop", {
            "appId": run["appId"], "controllerId": run["controllerId"],
            "runId": run["runId"], "timeoutMs": 0, "force": False,
        }, data_dir=isolated_data)
        self.assertFalse(timed_out["stopped"])
        forced = self._controller_request("stop", {
            "appId": run["appId"], "controllerId": run["controllerId"],
            "runId": run["runId"], "timeoutMs": 3000, "force": True,
        }, data_dir=isolated_data)
        self.assertTrue(forced["stopped"])
        self.assertTrue(self._wait_gone(pids))

        crash_run = self._controller_request("start", {
            "appId": "cdcdcdcd", "command": "ping -t 127.0.0.1 >nul", "cwd": str(self.tmp.name),
            "kind": "service", "env": self._environment(),
        }, data_dir=isolated_data)
        status = self._controller_request("status", data_dir=isolated_data)
        crash_pids = next(item["pids"] for item in status["runs"]
                          if item["runId"] == crash_run["runId"])
        psutil.Process(process.pid).kill()
        self.assertTrue(self._wait_gone([process.pid, *crash_pids], timeout=12))


if __name__ == "__main__":
    unittest.main()
