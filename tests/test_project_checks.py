import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import check_project


class JavaScriptBindingCheckTests(unittest.TestCase):
    def test_missing_shared_callable_import_is_reported(self):
        source = """
            import { post } from './core.js';
            function removeApp() {
              post('/prepare');
              return del('/api/apps/one');
            }
        """
        self.assertEqual(
            check_project.find_unbound_shared_calls(
                source, {"post", "del"}),
            ["del"],
        )

    def test_import_alias_local_declaration_comments_and_strings_are_allowed(self):
        source = """
            import { del as remove, post } from './core.js';
            function del() { return remove('/local'); }
            // missing('/comment-only')
            const example = "missing('/string-only')";
            post('/prepare');
            del();
        """
        self.assertEqual(
            check_project.find_unbound_shared_calls(
                source, {"post", "del", "missing"}),
            [],
        )

    def test_core_callable_exports_include_functions_and_arrow_functions(self):
        source = """
            export function regular() {}
            export async function later() {}
            export const arrow = value => value;
            export const grouped = (value, other) => value + other;
            export const data = {};
        """
        self.assertEqual(
            check_project.javascript_exported_callables(source),
            {"regular", "later", "arrow", "grouped"},
        )

    def test_project_modules_have_no_unbound_core_calls(self):
        detail = check_project.check_javascript_bindings()
        self.assertIn("公共可调用导出", detail)


class JavaScriptTestCheckTests(unittest.TestCase):
    NODE_24_TAP_SEVEN_PASSES = """TAP version 13
# Subtest: one
ok 1 - one
# Subtest: two
ok 2 - two
# Subtest: three
ok 3 - three
# Subtest: four
ok 4 - four
# Subtest: five
ok 5 - five
# Subtest: six
ok 6 - six
# Subtest: seven
ok 7 - seven
1..7
# tests 7
# suites 0
# pass 7
# fail 0
# cancelled 0
# skipped 0
# todo 0
# duration_ms 79.7741
"""

    def test_node_24_tap_summary_with_seven_passes_is_accepted(self):
        self.assertEqual(
            check_project.parse_node_tap_summary(
                self.NODE_24_TAP_SEVEN_PASSES),
            (7, 7),
        )

    def test_javascript_check_requests_stable_tap_reporter(self):
        with mock.patch.object(check_project.shutil, "which", return_value="node"), \
                mock.patch.object(
                    check_project, "command_output",
                    return_value=self.NODE_24_TAP_SEVEN_PASSES,
                ) as command:
            self.assertEqual(check_project.check_javascript_tests(), "7 个测试")
        args = command.call_args.args[0]
        self.assertEqual(args[1:3], ["--test", "--test-reporter=tap"])


class VersionCheckTests(unittest.TestCase):
    def run_check(self, version, short, build="101"):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "VERSION").write_text(version + "\n", encoding="utf-8")
            info_path = root / "Info.plist"
            with info_path.open("wb") as handle:
                plistlib.dump({
                    "CFBundleShortVersionString": short,
                    "CFBundleVersion": build,
                    "CFBundleExecutable": "launcher",
                }, handle)
            with mock.patch.object(check_project, "ROOT", root), \
                    mock.patch.object(check_project, "INFO_PLIST", info_path):
                return check_project.check_version()

    def test_release_candidate_maps_to_three_part_bundle_version(self):
        detail = self.run_check("1.1.0-rc.1", "1.1.0")
        self.assertIn("预发布版本映射有效", detail)

    def test_patch_version_mismatch_always_fails(self):
        with self.assertRaisesRegex(
                check_project.CheckError, "三个数字部分.*不一致"):
            self.run_check("1.1.1-rc.1", "1.1.0")

    def test_prerelease_suffix_is_rejected_in_bundle_short_version(self):
        with self.assertRaisesRegex(
                check_project.CheckError, "不能包含预发布后缀"):
            self.run_check("1.1.0-rc.1", "1.1.0-rc.1")


if __name__ == "__main__":
    unittest.main()
