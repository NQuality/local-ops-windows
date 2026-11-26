import contextlib
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import server


WINDOWS = sys.platform == "win32"

if WINDOWS:
    import psutil
    import win32security

    from localops_platform import windows as windows_platform
    from localops_platform import windows_controller as controller


def python_command(code):
    return subprocess.list2cmdline([sys.executable, "-c", code])


def http_server_command(port):
    return (subprocess.list2cmdline([sys.executable])
            + " -m http.server %d --bind 127.0.0.1" % port)


@unittest.skipUnless(WINDOWS, "Windows controller tests")
class WindowsControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="localops-w2-test-")
        self.data_dir = os.path.join(self.tmp.name, "data")
        self.logs_dir = os.path.join(self.tmp.name, "logs")
        os.makedirs(self.data_dir)
        os.makedirs(self.logs_dir)
        available = controller.ensure_available(
            self.data_dir, self.logs_dir,
            str(Path(__file__).resolve().parents[1]))
        self.controller = available["controller"]
        self.controller_pid = self.controller["pid"]
        self.tracked = {}
        self._track(self.controller_pid)

    def tearDown(self):
        try:
            status = controller.request(
                self.data_dir, "status", {}, timeout_ms=1500)
        except Exception:
            status = {"runs": []}
        for run in status.get("runs") or []:
            self._track_many(run.get("pids") or [])
            if not run.get("running"):
                continue
            try:
                controller.request(self.data_dir, "stop", {
                    "appId": run["appId"],
                    "controllerId": self.controller["controllerId"],
                    "runId": run["runId"],
                    "timeoutMs": 3000,
                    "force": True,
                }, timeout_ms=5000)
            except Exception:
                pass
        try:
            controller.request(
                self.data_dir, "shutdown", {}, timeout_ms=1500)
        except Exception:
            pass
        self._wait_gone(self.tracked, timeout=6)
        leaked = [pid for pid in self.tracked if self._same_process_alive(pid)]
        try:
            self.assertEqual(leaked, [], "Windows controller test leaked PIDs")
        finally:
            self.tmp.cleanup()

    def _track(self, pid):
        try:
            pid = int(pid)
            self.tracked.setdefault(pid, psutil.Process(pid).create_time())
        except (TypeError, ValueError, psutil.Error):
            pass

    def _track_many(self, pids):
        for pid in pids:
            self._track(pid)

    def _same_process_alive(self, pid):
        created = self.tracked.get(pid)
        if created is None:
            return False
        try:
            process = psutil.Process(pid)
            return process.is_running() and process.create_time() == created
        except psutil.Error:
            return False

    def _wait_gone(self, pids, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not any(self._same_process_alive(pid) for pid in pids):
                return True
            time.sleep(0.05)
        return not any(self._same_process_alive(pid) for pid in pids)

    def _start(self, app_id, command, kind="service"):
        result = controller.request(self.data_dir, "start", {
            "appId": app_id,
            "command": command,
            "cwd": self.tmp.name,
            "kind": kind,
            "env": dict(os.environ),
        }, timeout_ms=8000)
        self._track(result.get("pid"))
        self._track_many(result.get("pids") or [])
        return result

    def _status(self, run):
        result = controller.request(self.data_dir, "status", {
            "appId": run["appId"],
            "controllerId": run["controllerId"],
            "runId": run["runId"],
        }, timeout_ms=1500)
        self._track_many(result.get("pids") or [])
        return result

    def _all_status_for(self, run):
        result = controller.request(
            self.data_dir, "status", {}, timeout_ms=1500)
        matches = [item for item in result.get("runs") or []
                   if item.get("runId") == run["runId"]]
        self.assertLessEqual(len(matches), 1,
                             "all-runs status duplicated one run")
        if not matches:
            return None
        self._track_many(matches[0].get("pids") or [])
        return matches[0]

    def _wait_all_status(self, run, predicate, timeout=8):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = self._all_status_for(run)
            if last is not None and predicate(last):
                return last
            time.sleep(0.05)
        self.fail("controller all-runs status timeout: %r" % (last,))

    def _wait_status(self, run, predicate, timeout=8):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = self._status(run)
            if predicate(last):
                return last
            time.sleep(0.05)
        self.fail("controller status timeout: %r" % (last,))

    def _stop(self, run, *, force=False, timeout_ms=5000):
        return controller.request(self.data_dir, "stop", {
            "appId": run["appId"],
            "controllerId": run["controllerId"],
            "runId": run["runId"],
            "timeoutMs": timeout_ms,
            "force": force,
        }, timeout_ms=timeout_ms + 2000)

    @staticmethod
    def _free_port():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    @staticmethod
    def _wait_port(port, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), .2):
                    return True
            except OSError:
                time.sleep(.05)
        return False

    def test_authenticated_pipe_acl_replay_and_strict_protocol(self):
        ping = controller.request(self.data_dir, "ping", {})
        self.assertTrue(ping["healthy"])
        self.assertEqual(ping["controller"]["sid"],
                         windows_platform.current_user_id())

        attributes = controller._pipe_security_attributes()
        descriptor = attributes.SECURITY_DESCRIPTOR
        dacl = descriptor.GetSecurityDescriptorDacl()
        ace_sids = {
            win32security.ConvertSidToStringSid(dacl.GetAce(index)[2])
            for index in range(dacl.GetAceCount())
        }
        self.assertEqual(
            ace_sids, {windows_platform.current_user_id(), "S-1-5-18"})

        secret = controller._read_secret(
            controller.controller_paths(self.data_dir)["secret"])
        replay = controller.signed_request(secret, "ping", {})
        with mock.patch.object(controller, "signed_request", return_value=replay):
            self.assertTrue(controller.request(
                self.data_dir, "ping", {})["healthy"])
            with self.assertRaisesRegex(controller.ControllerError, "重放"):
                controller.request(self.data_dir, "ping", {})

        wrong = controller.signed_request(secret, "ping", {})
        wrong["auth"] = "0" * 64
        with mock.patch.object(controller, "signed_request", return_value=wrong), \
                self.assertRaisesRegex(controller.ControllerError, "认证失败"):
            controller.request(self.data_dir, "ping", {})

        ambiguous = controller.signed_request(
            secret, "ping", {"unexpected": True})
        with mock.patch.object(controller, "signed_request",
                               return_value=ambiguous), \
                self.assertRaisesRegex(controller.ControllerError,
                                       "payload 字段无效"):
            controller.request(self.data_dir, "ping", {})
        with self.assertRaisesRegex(controller.ControllerError, "长度"):
            controller._encode_message({"x": "a" * controller.MAX_MESSAGE_BYTES})

    def test_controller_single_instance(self):
        second = subprocess.run(
            [sys.executable, "-m", "localops_platform.windows_controller",
             "--serve", "--data-dir", self.data_dir,
             "--logs-dir", self.logs_dir],
            cwd=str(Path(__file__).resolve().parents[1]),
            stdin=subprocess.DEVNULL, capture_output=True, timeout=8)
        self.assertEqual(second.returncode, 3)
        current = controller.request(self.data_dir, "ping", {})
        self.assertEqual(current["controller"]["controllerId"],
                         self.controller["controllerId"])

    def test_current_sid_required_for_pipe_candidate_and_new_process(self):
        foreign_sid = "S-1-5-21-999-999-999-1001"
        with mock.patch.object(
                controller.win32pipe, "GetNamedPipeClientProcessId",
                return_value=4242), \
                mock.patch.object(controller, "process_user_id",
                                  return_value=foreign_sid):
            self.assertFalse(controller._verify_pipe_client_process_sid(
                mock.sentinel.pipe))
        with mock.patch.object(
                controller.win32pipe, "GetNamedPipeClientProcessId",
                return_value=4242), \
                mock.patch.object(controller, "process_user_id",
                                  return_value=None):
            self.assertFalse(controller._verify_pipe_client_process_sid(
                mock.sentinel.pipe))

        other_data = os.path.join(self.tmp.name, "foreign-data")
        other_logs = os.path.join(self.tmp.name, "foreign-logs")
        local = controller.Controller(other_data, other_logs)
        original_create = controller.create_process_in_job
        created = []

        def capture_create(*args, **kwargs):
            handle, pid = original_create(*args, **kwargs)
            created.append(pid)
            self._track(pid)
            return handle, pid

        with mock.patch.object(controller, "create_process_in_job",
                               side_effect=capture_create), \
                mock.patch.object(controller, "process_user_id",
                                  return_value=foreign_sid), \
                self.assertRaisesRegex(controller.ControllerError,
                                       "Token SID"):
            local.start({
                "appId": "11111111", "command": "ping -t 127.0.0.1 >nul",
                "cwd": self.tmp.name, "kind": "service",
                "env": dict(os.environ),
            })
        self.assertTrue(created)
        self.assertTrue(self._wait_gone(created, timeout=5))
        self.assertEqual(local.runs, {})

    def test_atomic_job_tree_service_log_and_external_process_isolation(self):
        job_source = Path(controller.__file__).with_name(
            "windows_job.py").read_text(encoding="utf-8")
        self.assertIn("PROC_THREAD_ATTRIBUTE_JOB_LIST", job_source)
        self.assertNotIn("AssignProcessToJobObject(", job_source)

        external = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            port = self._free_port()
            run = self._start("22222222", http_server_command(port))
            self.assertIsInstance(run["pid"], int)
            self.assertIn(run["pid"], run["pids"])
            self.assertTrue(self._wait_port(port), "service did not listen")
            status = self._wait_status(
                run, lambda value: len(value.get("pids") or []) >= 3)
            pids = set(status["pids"])
            self.assertNotIn(external.pid, pids)
            for pid in pids:
                self.assertEqual(windows_platform.process_user_id(pid),
                                 windows_platform.current_user_id())
            parents = {}
            for pid in pids:
                try:
                    parents[pid] = psutil.Process(pid).ppid()
                except psutil.Error:
                    pass
            depths = []
            for pid in parents:
                depth, current, seen = 0, pid, set()
                while parents.get(current) in pids and current not in seen:
                    seen.add(current)
                    current = parents[current]
                    depth += 1
                depths.append(depth)
            self.assertGreaterEqual(max(depths, default=0), 2,
                                    "expected child and grandchild in one Job")
            log_path = os.path.join(self.logs_dir, "22222222.log")
            self.assertIn("Windows", Path(log_path).read_text(
                encoding="utf-8", errors="replace"))
            stopped = self._stop(run)
            self.assertTrue(stopped["stopped"])
            terminal = self._wait_status(
                run, lambda value: not value.get("running"))
            self.assertEqual(terminal["outcome"], "stopped")
            self.assertTrue(self._wait_gone(pids))
            self.assertIsNone(external.poll(),
                              "ordinary Job stop affected an external process")
        finally:
            external.terminate()
            try:
                external.wait(timeout=5)
            except subprocess.TimeoutExpired:
                external.kill()
                external.wait(timeout=5)

    def test_stop_timeout_retains_identity_and_force_targets_one_job(self):
        first_port = self._free_port()
        second_port = self._free_port()
        first_command = http_server_command(first_port)
        second_command = http_server_command(second_port)
        first = self._start("33333333", first_command)
        second = self._start("44444444", second_command)
        self.assertTrue(self._wait_port(first_port))
        self.assertTrue(self._wait_port(second_port))
        first_status = self._wait_status(first, lambda value: value["running"])
        second_status = self._wait_status(second, lambda value: value["running"])

        app = {**server.Config.APP_DEFAULT,
               "id": first["appId"], "name": "timeout",
               "command": first_command, "kind": "service",
               "windowsControllerId": first["controllerId"],
               "windowsRunId": first["runId"]}
        cfg = server.Config(os.path.join(self.tmp.name, "timeout-config.json"))
        cfg.update(lambda value: value["apps"].append(dict(app)) or True)
        enabled = dict(server.CAPABILITIES)
        enabled.update({"appControl": True, "managedProcessIdentity": True})
        with mock.patch.object(server, "DATA_DIR", self.data_dir), \
                mock.patch.dict(server.CAPABILITIES, enabled, clear=True):
            ok, error = server.stop_app_and_clear(cfg, app, timeout=0)
            self.assertFalse(ok)
            self.assertIn("保留受控身份", error)
            retained = cfg.snapshot()["apps"][0]
            self.assertEqual(retained["windowsControllerId"],
                             first["controllerId"])
            self.assertEqual(retained["windowsRunId"], first["runId"])
            ok, error = server.stop_app_and_clear(
                cfg, retained, timeout=3, force=True)
            self.assertTrue(ok, error)
        self.assertTrue(self._wait_gone(first_status["pids"]))
        self.assertTrue(self._status(second)["running"],
                        "force stop crossed into another Job")
        self.assertTrue(self._stop(second, force=True, timeout_ms=3000)["stopped"])
        self.assertTrue(self._wait_gone(second_status["pids"]))

    def test_task_terminal_outcomes_include_quick_success(self):
        cases = (
            ("55555550", python_command("raise SystemExit(0)"),
             "succeeded", 0),
            ("55555551", "exit /b 130", "canceled", 130),
            ("55555552", "exit /b 7", "failed", 7),
        )
        for app_id, command, outcome, code in cases:
            with self.subTest(outcome=outcome):
                run = self._start(app_id, command, kind="task")
                self.assertIsInstance(run["pid"], int)
                terminal = self._wait_all_status(
                    run, lambda value: not value.get("running"))
                self.assertEqual(terminal["outcome"], outcome)
                self.assertEqual(terminal["exitCode"], code)
                self.assertIsInstance(terminal["completedAt"], int)
                self.assertIsInstance(terminal["durationSec"], (int, float))
                self.assertGreaterEqual(terminal["durationSec"], 0)

        stopped = self._start(
            "55555553", "ping -t 127.0.0.1 >nul", kind="task")
        self._wait_status(stopped, lambda value: value["running"])
        self.assertTrue(self._stop(
            stopped, force=True, timeout_ms=3000)["stopped"])
        terminal = self._wait_all_status(
            stopped, lambda value: not value.get("running"))
        self.assertEqual(terminal["outcome"], "stopped")
        self.assertIsNone(terminal["exitCode"])
        self.assertIsInstance(terminal["completedAt"], int)
        self.assertIsInstance(terminal["durationSec"], (int, float))
        self.assertGreaterEqual(terminal["durationSec"], 0)

    def test_controller_crash_kills_entire_job_tree(self):
        run = self._start("66666666", "ping -t 127.0.0.1 >nul")
        status = self._wait_status(
            run, lambda value: len(value.get("pids") or []) >= 2)
        pids = list(status["pids"])
        self._track_many(pids)
        psutil.Process(self.controller_pid).kill()
        self.assertTrue(self._wait_gone([self.controller_pid], timeout=5))
        self.assertTrue(self._wait_gone(pids, timeout=8),
                        "KILL_ON_JOB_CLOSE left an orphan")

    def test_http_reconnect_restart_update_delete_and_501_boundaries(self):
        config_path = os.path.join(self.data_dir, "config.json")
        icons_dir = os.path.join(self.data_dir, "icons")
        os.makedirs(icons_dir)
        port = self._free_port()
        app = {**server.Config.APP_DEFAULT,
               "id": "77777777", "name": "HTTP lifecycle",
               "command": http_server_command(port),
               "cwd": self.tmp.name, "port": port, "kind": "service",
               "createdAt": int(time.time())}
        original_caps = dict(server.CAPABILITIES)
        impl_caps = dict(windows_platform.CAPABILITIES)
        original_issue = windows_platform.CONTROLLER_ISSUE
        stack = contextlib.ExitStack()
        httpd = thread = None
        try:
            stack.enter_context(mock.patch.object(server, "DATA_DIR",
                                                  self.data_dir))
            stack.enter_context(mock.patch.object(server, "LOGS_DIR",
                                                  self.logs_dir))
            stack.enter_context(mock.patch.object(server, "ICONS_DIR", icons_dir))
            stack.enter_context(mock.patch.object(server, "CONFIG_PATH",
                                                  config_path))
            ok, issue = server.refresh_platform_controller(start=False)
            self.assertTrue(ok, issue)
            cfg = server.Config(config_path)
            cfg.update(lambda value: value["apps"].append(dict(app)) or True)

            httpd, thread = self._serve_http(cfg)
            # In a real HTTP process restart this watcher dies with the old
            # process; suppress it here so the same-process harness does not
            # leave an impossible old Config writer alive after reconnection.
            with mock.patch.object(server, "watch_app_exit"):
                status, body = self._http_json(
                    httpd, "POST", "/api/apps/77777777/start", {})
            self.assertEqual(status, 200, body)
            first = cfg.snapshot()["apps"][0]
            first_run = {
                "appId": first["id"],
                "controllerId": first["windowsControllerId"],
                "runId": first["windowsRunId"],
            }
            first_status = self._wait_status(
                first_run, lambda value: value["running"])

            self._close_http(httpd, thread)
            httpd = thread = None
            reloaded = server.Config(config_path)
            httpd, thread = self._serve_http(reloaded)
            server.invalidate_state_cache()
            status, state = self._http_json(httpd, "GET", "/api/state")
            self.assertEqual(status, 200, state)
            restored = next(item for item in state["apps"]
                            if item["id"] == "77777777")
            self.assertTrue(restored["running"])
            self.assertTrue(restored["listening"])

            status, body = self._http_json(
                httpd, "POST", "/api/apps/77777777/restart", {})
            self.assertEqual(status, 200, body)
            second = reloaded.snapshot()["apps"][0]
            self.assertNotEqual(second["windowsRunId"], first["windowsRunId"])
            self.assertTrue(self._wait_gone(first_status["pids"]))
            second_run = {
                "appId": second["id"],
                "controllerId": second["windowsControllerId"],
                "runId": second["windowsRunId"],
            }
            second_status = self._wait_status(
                second_run, lambda value: value["running"])

            next_port = self._free_port()
            status, updated = self._http_json(
                httpd, "PUT", "/api/apps/77777777", {
                    "command": http_server_command(next_port),
                    "port": next_port, "stopBeforeUpdate": True,
                })
            self.assertEqual(status, 200, updated)
            self.assertTrue(updated["stoppedForUpdate"])
            self.assertTrue(self._wait_gone(second_status["pids"]))
            persisted = reloaded.snapshot()["apps"][0]
            self.assertIsNone(persisted["windowsControllerId"])
            self.assertIsNone(persisted["windowsRunId"])

            status, body = self._http_json(
                httpd, "POST", "/api/apps/77777777/start", {})
            self.assertEqual(status, 200, body)
            third = reloaded.snapshot()["apps"][0]
            third_run = {
                "appId": third["id"],
                "controllerId": third["windowsControllerId"],
                "runId": third["windowsRunId"],
            }
            third_status = self._wait_status(
                third_run, lambda value: value["running"])
            status, logs = self._http_json(
                httpd, "GET", "/api/apps/77777777/logs?tail=20")
            self.assertEqual(status, 200, logs)
            self.assertIn("Windows", logs["text"])

            unsupported = (
                ("POST", "/api/kill", {"pid": os.getpid()}),
                ("POST", "/api/apps/77777777/attach", {"pid": os.getpid()}),
                ("POST", "/api/apps/77777777/favicon", {}),
                ("POST", "/api/console/restart", {}),
                ("POST", "/api/apps", {
                    "name": "no attach", "command": "echo no",
                    "attachPid": os.getpid(),
                }),
            )
            for method, path, payload in unsupported:
                with self.subTest(path=path):
                    code, result = self._http_json(
                        httpd, method, path, payload)
                    self.assertEqual(code, 501, result)

            status, body = self._http_json(
                httpd, "DELETE", "/api/apps/77777777")
            self.assertEqual(status, 200, body)
            self.assertTrue(body["ok"])
            self.assertEqual(reloaded.snapshot()["apps"], [])
            self.assertTrue(self._wait_gone(third_status["pids"]))
        finally:
            if httpd is not None:
                self._close_http(httpd, thread)
            stack.close()
            windows_platform.CAPABILITIES.clear()
            windows_platform.CAPABILITIES.update(impl_caps)
            windows_platform.CONTROLLER_ISSUE = original_issue
            server.CAPABILITIES.clear()
            server.CAPABILITIES.update(original_caps)
            server.invalidate_state_cache()

    @staticmethod
    def _serve_http(cfg):
        httpd = server.ConsoleServer((server.HOST, 0), server.Handler, cfg, 0)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd, thread

    @staticmethod
    def _close_http(httpd, thread):
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3)

    @staticmethod
    def _http_json(httpd, method, path, payload=None):
        body = None if payload is None else json.dumps(payload)
        headers = ({"Content-Type": "application/json"}
                   if payload is not None else {})
        connection = http.client.HTTPConnection(
            server.HOST, httpd.server_address[1], timeout=12)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read()
            return response.status, json.loads(raw.decode("utf-8"))
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
