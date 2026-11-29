"""CLI regression tests. Run with python3 scripts/test_validate_knowledge.py."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


VALIDATOR = Path(__file__).with_name("validate-knowledge.py")


def fields(names, values):
    return "\n".join(f"- **{name}**: {values.get(name, '示例')}" for name in names.split())


class KnowledgeValidationTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "docs/testing"
        self.write("environments.md", "## local\n" + fields(
            "产品形态 入口与域名 认证方式 角色 部署版本 源码版本 授权范围 证据", {}
        ))
        self.write("index.md", """# Knowledge

## 环境

[环境](environments.md)

## 功能

| feature_id | 名称 | 检索线索 | 档案 |
| --- | --- | --- | --- |
| sample | 样例 | run | [档案](features/sample-web.md) |

## 操作组件

| 组件 | 用途 | 状态 | 文件 |
| --- | --- | --- | --- |
| prep | 夹具 | observed | [组件](components/prep.md) |
| check | 查询 | static | [组件](components/check.md) |

## 脚本

| 脚本 | 用途 | 状态 |
| --- | --- | --- |
| [smoke.py](scripts/smoke.py) | 只读探测 | observed |

## 报告

| 日期 | 报告 |
| --- | --- |
| 2026-11-27 | [记录](reports/2026-11-27-sample.md) |
""")
        self.write("features/sample-web.md", """## 元信息

- **feature_id**: sample
- **功能名**: 样例
- **验证基线**: local

## 知识条目

| 条目 | 状态 | 环境 | 验证基线与适用条件 | 证据 |
| --- | --- | --- | --- | --- |
| sample-order | observed | local | v1 | [初测](../reports/2026-11-27-sample.md#证据) |
""")
        self.component("prep", "无", "observed")
        self.component("check", "prep", "static")
        self.write("scripts/smoke.py", "print('ok')\n")
        self.write("scripts/README.md", "## smoke.py\n" + fields(
            "路径 用途 执行命令 依赖环境 输入 输出 结果判定 超时与重试 副作用 环境 验证基线 状态 证据",
            {"路径": "scripts/smoke.py", "环境": "local", "状态": "observed"}
        ))
        self.write("reports/2026-11-27-sample.md", "## 证据\n\n- **run_id**: sample-run\n")

    def write(self, name, body):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")

    def change(self, name, old, new):
        body = (self.root / name).read_text(encoding="utf-8")
        self.assertIn(old, body)
        self.write(name, body.replace(old, new))

    def component(self, cid, deps, state, filename=None):
        self.write("components/" + (filename or cid) + ".md", fields(
            "标识 目的 适用环境 验证基线 所需权限/角色 依赖组件 输入参数 输出 "
            "前置条件检查方式 前置条件不满足时 执行方式 成功验证方式 幂等性 资源隔离与清理 副作用与安全限制 状态 证据",
            {"标识": cid, "适用环境": "local", "依赖组件": deps, "状态": state}
        ))

    def run_validator(self, code, message="", mode="project", options=()):
        output = subprocess.run(
            [sys.executable, str(VALIDATOR), str(self.root), "--mode", mode, *options],
            capture_output=True,
            text=True,
        )
        self.assertEqual(output.returncode, code, output.stdout + output.stderr)
        self.assertIn(message, output.stderr)
        return output

    def case(self, case_id, feature="sample"):
        self.write(f"cases/{feature}/{case_id}.md", "<!-- mft-case -->\n\n## 用例\n\n" + fields(
            "case_id feature_id 目标 适用条件 角色 前置调用 输入 操作 断言与预期来源 清理 证据",
            {"case_id": case_id, "feature_id": feature,
             "证据": "[复现](../../reports/2026-11-27-sample.md#证据)"}
        ))

    def modern_run(self, run_id):
        self.write(f"reports/{run_id}.md", f"<!-- mft-run-report -->\n\n- **run_id**: {run_id}\n")

    def test_independent_additions_and_repeatable_index_rebuild(self):
        index = self.root / "index.md"
        manual = index.read_bytes()
        self.case("sample-first")
        self.modern_run("run-first")
        self.run_validator(0)
        self.case("sample-second")
        self.modern_run("run-second")
        self.run_validator(0)
        self.assertEqual(manual, index.read_bytes())
        self.run_validator(0, options=("--sync-index",))
        generated = index.read_bytes()
        self.assertTrue(generated.startswith(manual))
        for file in ("sample-first", "sample-second", "run-first", "run-second"):
            self.assertIn(f"{file}.md".encode(), generated)
        self.run_validator(0, options=("--sync-index",))
        self.assertEqual(generated, index.read_bytes())
        (self.root / "reports/run-second.md").unlink()
        self.run_validator(0)
        self.run_validator(0, options=("--sync-index",))
        self.assertNotIn(b"run-second.md", index.read_bytes())

    def test_managed_index_preserves_handwritten_suffix(self):
        self.case("sample-first")
        self.run_validator(0, options=("--sync-index",))
        index = self.root / "index.md"
        with index.open("ab") as handle:
            handle.write(b"\n## Maintainer notes\n\nKeep this section.\n")
        self.case("sample-second")
        self.run_validator(0, options=("--sync-index",))
        self.assertTrue(index.read_bytes().endswith(b"\n## Maintainer notes\n\nKeep this section.\n"))

    def test_sync_preserves_crlf_and_handwritten_marker_prefix(self):
        index = self.root / "index.md"
        manual = index.read_bytes() + (
            b"\n## Notes\n\n<!-- mft-catalog:start --> quoted example\n"
            b"\nExample heading\n=======\n"
        )
        manual = manual.replace(b"\n", b"\r\n")
        index.write_bytes(manual)
        self.case("sample-first")
        self.run_validator(0, options=("--sync-index",))
        self.case("sample-second")
        self.run_validator(0, options=("--sync-index",))
        self.assertTrue(index.read_bytes().startswith(manual))
        self.assertNotIn(b"\n", index.read_bytes().replace(b"\r\n", b""))

    def test_sync_ignores_markers_in_handwritten_code_fences(self):
        index = self.root / "index.md"
        manual = index.read_bytes()
        for fence in (b"```", b"~~~~"):
            manual += (
                b"\n" + fence + b"markdown\n<!-- mft-catalog:start -->\n"
                b"Keep this example.\n<!-- mft-catalog:end -->\n" + fence + b"\n"
            )
        index.write_bytes(manual)
        self.case("sample-first")
        self.run_validator(0, options=("--sync-index",))
        self.assertTrue(index.read_bytes().startswith(manual))
        self.case("sample-second")
        self.run_validator(0, options=("--sync-index",))
        self.assertTrue(index.read_bytes().startswith(manual))

    def test_sync_ignores_markers_in_handwritten_html_example(self):
        index = self.root / "index.md"
        manual = index.read_bytes() + (
            b"\n## Note\n\n<pre>\n<!-- mft-catalog:start -->\n"
            b"Keep this example.\n<!-- mft-catalog:end -->\n</pre>\n"
        )
        index.write_bytes(manual)
        self.case("sample-first")
        self.run_validator(0, options=("--sync-index",))
        self.assertTrue(index.read_bytes().startswith(manual))

    def test_sync_rejects_appending_the_catalog_inside_an_unclosed_fence(self):
        index = self.root / "index.md"
        before = index.read_bytes() + b"\n## Note\n\n```markdown\nstill fenced\n"
        index.write_bytes(before)
        self.run_validator(0)
        self.run_validator(1, "close the fenced code block", options=("--sync-index",))
        self.assertEqual(before, index.read_bytes())

    def test_marked_report_outside_reports_root_is_rejected(self):
        self.modern_run("run-first")
        nested = self.root / "reports/nested"
        nested.mkdir()
        (self.root / "reports/run-first.md").rename(nested / "run-first.md")
        self.run_validator(1, "run report must be directly under reports/")

    def test_broken_markers_prevent_index_write(self):
        index = self.root / "index.md"
        with index.open("ab") as handle:
            handle.write(b"\n<!-- mft-catalog:start -->\n")
        before = index.read_bytes()
        self.run_validator(1, "invalid managed catalog markers", options=("--sync-index",))
        self.assertEqual(before, index.read_bytes())

    def test_platform_neutral_feature_filename(self):
        (self.root / "features/sample-web.md").rename(self.root / "features/sample.md")
        self.change("index.md", "features/sample-web.md", "features/sample.md")
        self.case("sample-first")
        self.run_validator(0)

    def test_legacy_case_locations_remain_available(self):
        self.write("cases/README.md", "# Existing case instructions\n")
        self.write("cases/sample/sample-old.md", "# Legacy format\n")
        self.case("sample-first")
        self.run_validator(0, options=("--sync-index",))
        index = (self.root / "index.md").read_text(encoding="utf-8")
        self.assertIn("sample-first.md", index)
        self.assertNotIn("sample-old.md", index)

    def test_case_ownership_and_duplicate_ids(self):
        self.case("sample-first")
        self.case("sample-first", feature="missing")
        self.change("cases/sample/sample-first.md", "**feature_id**: sample", "**feature_id**: missing")
        output = self.run_validator(1, "unknown feature_id")
        self.assertIn("duplicate ID: sample-first", output.stderr)
        self.assertIn("case path disagrees with feature_id and case_id", output.stderr)

    def test_case_evidence_link_checked(self):
        self.case("sample-first")
        self.change("cases/sample/sample-first.md", "#证据", "#missing")
        self.run_validator(1, "missing Markdown heading anchor")

    def test_modern_report_needs_matching_filename(self):
        self.modern_run("run-first")
        self.change("reports/run-first.md", "**run_id**: run-first", "**run_id**: run-other")
        self.run_validator(1, "report filename disagrees with run_id")

    def test_clean_and_read_only(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.run_validator(0)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_missing_link(self):
        self.change("features/sample-web.md", "2026-11-27-sample.md#证据", "missing.md")
        self.run_validator(1, "missing local link target")

    def test_missing_anchor(self):
        self.change("features/sample-web.md", "#证据", "#missing")
        self.run_validator(1, "missing Markdown heading anchor")

    def test_duplicate_component_id(self):
        self.component("prep", "无", "observed", filename="duplicate")
        self.run_validator(1, "duplicate ID: prep")

    def test_duplicate_item_id(self):
        path = self.root / "features/sample-web.md"
        with path.open("a", encoding="utf-8") as handle:
            handle.write("| sample-order | observed | local | v1 | 运行记录 |\n")
        self.run_validator(1, "duplicate ID: sample-order")

    def test_invalid_state(self):
        self.change("features/sample-web.md", "| observed |", "| approved |")
        self.run_validator(1, "unknown or missing knowledge state")

    def test_cycle(self):
        self.component("prep", "check", "observed")
        self.run_validator(1, "dependency cycle")

    def test_missing_dependency(self):
        self.component("check", "unknown", "static")
        self.run_validator(1, "missing component dependency: unknown")

    def test_missing_field(self):
        self.change("components/prep.md", "- **输出**: 示例", "- **输出**:")
        self.run_validator(1, "required field is missing or empty: 输出")

    def test_unknown_environment(self):
        self.change("components/prep.md", "**适用环境**: local", "**适用环境**: elsewhere")
        self.run_validator(1, "unknown or missing environment ID")

    def test_index_state_drift(self):
        self.change("index.md", "夹具 | observed", "夹具 | verified")
        self.run_validator(1, "index state disagrees with document state")

    def test_credential_value_is_not_printed(self):
        dummy = "offline-test-value"
        self.write("scripts/smoke.py", f'password = "{dummy}"\n')
        result = self.run_validator(1, "possible literal credential")
        self.assertNotIn(dummy, result.stderr + result.stdout)

    def test_duplicate_run(self):
        self.write("reports/2026-11-27-other.md", "- **run_id**: sample-run\n")
        self.run_validator(1, "duplicate ID: sample-run")

    def test_unreadable_input(self):
        self.root = self.root / "not-found"
        self.run_validator(2, "Could not read")

    def test_bold_status_in_knowledge_table(self):
        self.change("features/sample-web.md", "| observed |", "| **observed** |")
        self.run_validator(0)

    def test_bold_status_fields_and_index(self):
        self.change("components/prep.md", "**状态**: observed", "**状态**: **observed**")
        self.change("scripts/README.md", "**状态**: observed", "**状态**: **`observed`**")
        self.change("index.md", "只读探测 | observed", "只读探测 | __observed__")
        self.run_validator(0)

    def test_bold_unknown_status_still_fails(self):
        self.change("features/sample-web.md", "| observed |", "| **approved** |")
        self.run_validator(1, "unknown or missing knowledge state")

    def test_unregistered_script(self):
        self.write("scripts/extra.mjs", "console.log('ok');\n")
        self.run_validator(1, "scripts/extra.mjs: unregistered script")

    def test_extensionless_script_with_shebang_is_unregistered(self):
        self.write("scripts/probe", "#!/bin/sh\necho ok\n")
        self.run_validator(1, "scripts/probe: unregistered script")

    def test_unregistered_script_is_still_scanned_for_literal_credentials(self):
        dummy = "offline-script-secret"
        self.write("scripts/extra.mjs", f'const password = "{dummy}";\n')
        result = self.run_validator(1, "unregistered script")
        self.assertIn("scripts/extra.mjs:1: possible literal credential", result.stderr)
        self.assertNotIn(dummy, result.stderr + result.stdout)

    def test_marked_report_requires_run_id(self):
        self.write("reports/2026-11-27-sample.md", "<!-- wft-run-report -->\n\n## 证据\n")
        self.run_validator(1, "run report is missing run_id")

    def test_unmarked_modern_report_requires_run_id(self):
        self.write(
            "reports/2026-11-27-sample.md",
            "## 环境与范围\n\n## 用例与逐项断言\n\n## 资源台账与清理\n\n## 证据\n",
        )
        self.run_validator(1, "run report is missing run_id")

    def test_legacy_report_without_run_id_is_allowed(self):
        self.write("reports/2026-11-27-sample.md", "## 环境与范围\n\n## 用例与逐项断言\n\n## 证据\n")
        self.run_validator(0)

    def test_verified_item_placeholder_evidence(self):
        self.change(
            "features/sample-web.md",
            "| observed | local | v1 | [初测](../reports/2026-11-27-sample.md#证据) |",
            "| verified | local | v1 | **待补充** |",
        )
        self.run_validator(1, "verified state requires non-placeholder evidence")

    def test_empty_knowledge_table(self):
        self.change(
            "features/sample-web.md",
            "| sample-order | observed | local | v1 | [初测](../reports/2026-11-27-sample.md#证据) |",
            "",
        )
        self.run_validator(1, "knowledge item table must contain at least one item")

    def test_same_id_across_versions_or_environments(self):
        with (self.root / "environments.md").open("a", encoding="utf-8") as handle:
            handle.write("\n## staging\n" + fields(
                "产品形态 入口与域名 认证方式 角色 部署版本 源码版本 授权范围 证据", {},
            ))
        with (self.root / "features/sample-web.md").open("a", encoding="utf-8") as handle:
            handle.write("| sample-order | observed | local | v2 | 运行记录 2 |\n")
            handle.write("| sample-order | observed | staging | v1 | 运行记录 3 |\n")
        self.run_validator(0)

    def test_same_id_cannot_be_owned_by_another_document(self):
        with (self.root / "components/prep.md").open("a", encoding="utf-8") as handle:
            handle.write(
                "\n## 知识条目\n\n| 条目 | 状态 | 环境 | 验证基线与适用条件 | 证据 |\n"
                "| --- | --- | --- | --- | --- |\n"
                "| sample-order | observed | local | v2 | 运行记录 2 |\n"
            )
        self.run_validator(1, "duplicate ID: sample-order (another owning document)")

    def test_package_mode_reports_external_authority_unverified(self):
        self.change("features/sample-web.md", "- **功能名**: 样例", "- **功能名**: [需求](../../design.md)")
        self.run_validator(1, "missing local link target")
        result = self.run_validator(0, "external project reference pending: ../../design.md", "package")
        self.assertIn("Full project validation not performed", result.stdout)
        (self.root.parent / "design.md").write_text("# 需求", encoding="utf-8")
        self.run_validator(0)
        self.run_validator(0, "external project reference pending: ../../design.md", "package")

    def test_package_mode_does_not_ignore_internal_link_errors(self):
        self.change("features/sample-web.md", "#证据", "#missing")
        self.run_validator(1, "missing Markdown heading anchor", "package")


if __name__ == "__main__":
    unittest.main()
