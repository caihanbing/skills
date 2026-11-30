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
            "case_id feature_id 目标 适用条件 角色 前置调用 输入 操作 断言与预期来源 清理 证据 用例状态 组件",
            {"case_id": case_id, "feature_id": feature, "目标": "验证连接查询",
             "适用条件": "Web v1", "角色": "reader", "前置调用": "探测连接",
             "输入": "授权夹具", "操作": "打开结果", "断言与预期来源": "见下表",
             "清理": "无", "证据": "[复现](../../reports/2026-11-27-sample.md#证据)",
             "用例状态": "ready", "组件": "prep"}
        ) + (
            "\n\n## 断言\n\n| assertion_id | 断言 | 预期来源 |\n"
            "| --- | --- | --- |\n| shows-result | 显示连接 | 已确认验收契约 |\n"
        ))

    def modern_run(self, run_id, case_id="sample-first", status="通过", finalized=True):
        reason = "无 | 无" if status == "通过" else "授权会话过期 | 恢复授权会话"
        actual = "[本轮](#attempt-1)" if status in {"通过", "失败"} else "未执行"
        preflight = (
            "- **预校验命令**: python3 validate-knowledge.py docs/testing --preflight " + run_id
            + "\n- **预校验模式**: project\n- **预校验退出码**: 0\n- **预校验摘要**: 项目预校验通过。\n"
        ) if finalized else ""
        lifecycle = "finalized" if finalized else "in-progress"
        self.write(f"reports/{run_id}.md", f"""<!-- mft-run-report -->

# 功能测试报告

## 环境与范围

- **run_id**: {run_id}
- **报告状态**: {lifecycle}
- **环境**: local
- **日期**: 2026-11-30
- **执行者**: 测试执行者
- **范围**: 连接查询
- **产品形态**: Web
- **版本与映射**: Web v1，源码映射已核对
- **角色与授权**: reader，获授权只读

## 用例与逐项断言

| case_id | 总体状态 | assertion_id | 预期及来源 | 本轮实际及证据 | 断言状态 | 原因 | 恢复条件 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| {case_id} | {status} | shows-result | 显示连接，已确认验收契约 | {actual} | {status} | {reason} |

## 证据

### attempt-1

观察记录。

## 交互与 UI 验收

本轮检查结果视图。

## 确定缺陷

本轮未发现。

## 疑似缺陷

本轮未发现。

## 建议优化

本轮未发现。

## 资源台账与清理

无副作用。

## 执行效率

未计量。

## 知识更新与待验

已登记用例与报告。

{preflight}""")

    def draft(self, run_id):
        self.write(
            f"reports/{run_id}.md",
            f"<!-- mft-run-report -->\n\n## 环境与范围\n\n"
            f"- **run_id**: {run_id}\n- **报告状态**: in-progress\n"
        )

    def test_independent_additions_and_repeatable_index_rebuild(self):
        index = self.root / "index.md"
        manual = index.read_bytes()
        self.case("sample-first")
        self.modern_run("run-first")
        self.run_validator(0)
        self.case("sample-second")
        self.modern_run("run-second", "sample-second")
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
        self.draft("run-first")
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

    def test_marked_v1_case_keeps_legacy_free_text(self):
        self.case("sample-first")
        rel = "cases/sample/sample-first.md"
        self.change(rel, "- **用例状态**: ready\n- **组件**: prep", "")
        body = (self.root / rel).read_text()
        self.write(rel, body.partition("## 断言")[0])
        self.change(rel, "[复现](../../reports/2026-11-27-sample.md#证据)", "待补")
        self.run_validator(0)

    def test_modern_run_suffix_and_safe_encoded_filename(self):
        self.draft("run-first")
        path = self.root / "reports/run-first.md"
        path.rename(path.with_suffix(".MD"))
        self.run_validator(1, "report filename disagrees with run_id")
        path.with_suffix(".MD").unlink()
        self.write("notes.md", "[环境](environments%2Emd#local)\n")
        self.run_validator(0)
        self.run_validator(0, mode="package")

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
        self.draft("run-first")
        self.change("reports/run-first.md", "**run_id**: run-first", "**run_id**: run-other")
        self.run_validator(1, "report filename disagrees with run_id")

    def test_shared_publication_recovers_from_cross_draft_evidence(self):
        self.case("sample-first")
        for run in ("run-a", "run-b"):
            self.modern_run(run, finalized=False)
        feature = "features/sample-web.md"
        self.change(feature, "## 元信息", "<!-- mft-evidence -->\n\n## 元信息")
        baseline = (self.root / feature).read_text()
        rows = {
            run: f"| observed-{run} | observed | local | v2 | [记录](../reports/{run}.md#attempt-1) |\n"
            for run in ("run-a", "run-b")
        }
        self.write(feature, baseline + rows["run-a"] + rows["run-b"])
        for run, other in (("run-a", "run-b"), ("run-b", "run-a")):
            with self.subTest(run=run):
                result = self.run_validator(1, f"unpublished evidence from in-progress run {other}",
                                            options=("--preflight", run))
                self.assertIn("keep the pending changes in its run report or a separate worktree", result.stderr)
        # Withdraw only the unpublished knowledge of B. Its report stays in the shared workspace.
        self.write(feature, baseline + rows["run-a"])
        self.run_validator(0, options=("--preflight", "run-a"))
        self.modern_run("run-a")
        self.run_validator(0, options=("--finalize-check", "run-a"))
        self.write(feature, baseline + rows["run-a"] + rows["run-b"])
        self.run_validator(0, options=("--preflight", "run-b"))
        self.modern_run("run-b")
        self.run_validator(0, options=("--finalize-check", "run-b"))

    def test_verified_knowledge_cannot_keep_an_extra_unpublished_reference(self):
        self.modern_run("run-draft", finalized=False)
        self.case("sample-first")
        self.modern_run("run-first")
        rel = "features/sample-web.md"
        self.change(rel, "## 元信息", "<!-- mft-evidence -->\n\n## 元信息")
        self.change(rel, "| observed |", "| verified |")
        self.change(rel, "#证据) |", "#证据) [复验](../reports/run-first.md#attempt-1) "
                    "[草稿](../reports/run-draft.md#attempt-1) |")
        self.run_validator(1, "unpublished evidence from in-progress run run-draft",
                           options=("--finalize-check", "run-first"))

    def test_draft_allowed_but_never_counts_as_archived(self):
        self.draft("unfinished")
        result = self.run_validator(0, options=("--sync-index",))
        self.assertIn("1 in-progress", result.stdout)
        self.assertNotIn("unfinished", (self.root / "index.md").read_text())
        self.run_validator(1, "report is not finalized", options=("--finalize-check", "unfinished"))
        self.run_validator(1, "missing required report section", options=("--preflight", "unfinished"))

    def test_preflight_then_final_check_preserves_report_bytes(self):
        self.case("sample-first")
        self.modern_run("run-first", finalized=False)
        self.run_validator(0, options=("--preflight", "run-first"))
        self.modern_run("run-first")
        path = self.root / "reports/run-first.md"
        before = path.read_bytes()
        result = self.run_validator(0, options=("--finalize-check", "run-first"))
        self.assertIn("Archive structural validation passed", result.stdout)
        self.assertEqual(before, path.read_bytes())
        self.run_validator(2, "requires project mode", mode="package",
                           options=("--finalize-check", "run-first"))

    def test_finalized_shell_and_missing_lifecycle_are_rejected(self):
        rel = "reports/run-first.md"
        self.write(rel, "<!-- mft-run-report -->\n\n- **run_id**: run-first\n")
        self.run_validator(1, "报告状态")
        self.write(rel, "<!-- mft-run-report -->\n\n## 环境与范围\n\n"
                   "- **run_id**: run-first\n- **报告状态**: finalized\n")
        before = (self.root / "index.md").read_bytes()
        self.run_validator(1, "missing required report section", options=("--sync-index",))
        self.assertEqual(before, (self.root / "index.md").read_bytes())

    def test_partial_report_counts_assertions_and_keeps_old_scope(self):
        self.case("sample-first")
        rel = "cases/sample/sample-first.md"
        with (self.root / rel).open("a", encoding="utf-8") as handle:
            handle.write("| exports-result | 导出结果 | 验收契约 |\n")
        self.modern_run("run-first")
        target = "reports/run-first.md"
        self.change(target, "| sample-first | 通过 |", "| sample-first | 部分通过 |")
        self.change(target, "| 通过 | 无 | 无 |\n",
                    "| 通过 | 无 | 无 |\n"
                    "| sample-first | 部分通过 | exports-result | 按契约导出 | 未执行 | 受阻 | 缺权限 | 恢复角色 |\n")
        self.run_validator(0)
        self.change(target, "| sample-first | 部分通过 |", "| sample-first | 通过 |")
        self.run_validator(1, "case result disagrees")
        self.change(target, "| sample-first | 通过 |", "| sample-first | 部分通过 |")
        with (self.root / rel).open("a", encoding="utf-8") as handle:
            handle.write("| shows-count | 显示总数 | 新版验收契约 |\n")
        self.run_validator(0)

    def test_existing_full_mft_v1_report_is_legacy_only(self):
        self.case("sample-first")
        self.modern_run("run-first")
        rel = "reports/run-first.md"
        self.change(rel, "- **报告状态**: finalized\n", "")
        self.change(rel, "| assertion_id | 预期及来源 | 本轮实际及证据 | 断言状态 | 原因 | 恢复条件 |",
                    "| assertion_id 与断言 | 预期及来源 | 本轮实际及证据 ID | 断言状态 |")
        self.change(rel, "| --- | --- | --- | --- | --- | --- | --- | --- |",
                    "| --- | --- | --- | --- | --- | --- |")
        self.change(rel, "| 通过 | 无 | 无 |\n", "| 通过 |\n")
        self.run_validator(0, options=("--sync-index",))
        self.run_validator(1, "report is not finalized", options=("--finalize-check", "run-first"))

    def test_draft_cannot_supply_runtime_evidence_to_a_final_report(self):
        self.case("sample-first")
        self.draft("unfinished")
        self.modern_run("run-first")
        target = "reports/run-first.md"
        self.change(target, "[本轮](#attempt-1)", "[草稿](unfinished.md#环境与范围)")
        self.run_validator(1, "executed assertion requires a traceable evidence link")

    def test_historical_reports_only_count_as_comparison_for_executed_assertions(self):
        self.case("sample-first")
        rel = "reports/run-first.md"
        local = "[本轮](#attempt-1)"
        historical = "[历史](2026-11-27-sample.md#证据)"
        for status in ("通过", "失败"):
            with self.subTest(status=status):
                self.modern_run("run-first", status=status)
                self.change(rel, local, historical)
                self.run_validator(1, "requires a traceable evidence link from this run",
                                   options=("--finalize-check", "run-first"))
                self.change(rel, historical, f"{historical} {local}")
                self.run_validator(0, options=("--finalize-check", "run-first"))

    def test_local_evidence_anchor_cannot_wrap_only_a_historical_report(self):
        self.case("sample-first")
        self.modern_run("run-first")
        rel = "reports/run-first.md"
        self.change(rel, "观察记录。", "- [历史记录](2026-11-27-sample.md#证据)")
        self.run_validator(1, "requires a traceable evidence link from this run",
                           options=("--finalize-check", "run-first"))
        self.write("reports/artifacts/run-first.txt", "当前运行输出")
        self.change(rel, "- [历史记录]", "- [本轮附件](artifacts/run-first.txt)\n- [历史记录]")
        self.run_validator(0, options=("--finalize-check", "run-first"))

    def test_ready_case_evidence_cannot_publish_another_draft(self):
        self.case("sample-first")
        self.modern_run("run-first")
        self.draft("run-draft")
        self.change("cases/sample/sample-first.md", "2026-11-27-sample.md#证据", "run-draft.md#环境与范围")
        for command in (("--finalize-check", "run-first"), ("--sync-index",)):
            self.run_validator(1, "unpublished evidence from in-progress run run-draft", options=command)

    def test_finalized_report_accepts_current_attachment_and_equivalent_project_record(self):
        self.case("sample-first")
        self.modern_run("run-first")
        self.write("reports/artifacts/run-first.txt", "当前运行输出")
        self.write("../run-notes.md", "## Run first\n\n当前运行观察。\n")
        rel = "reports/run-first.md"
        self.change(rel, "[本轮](#attempt-1)", "[附件](artifacts/run-first.txt)")
        self.run_validator(0, options=("--finalize-check", "run-first"))
        self.change(rel, "[附件](artifacts/run-first.txt)", "[项目记录](../../run-notes.md#run-first)")
        self.run_validator(0, options=("--finalize-check", "run-first"))

    def test_final_report_needs_evidence_content(self):
        self.case("sample-first")
        self.modern_run("run-first")
        target = "reports/run-first.md"
        self.change(target, "观察记录。", "")
        self.run_validator(1, "executed assertion requires a traceable evidence link")
        self.modern_run("run-first")
        self.change(target, "[本轮](#attempt-1)", "[本轮](../index.md#环境)")
        self.run_validator(1, "executed assertion requires a traceable evidence link")

    def test_fake_heading_inside_example_is_not_an_anchor(self):
        self.case("sample-first")
        self.modern_run("run-first")
        self.change("reports/run-first.md", "### attempt-1\n\n观察记录。",
                    "```markdown\n### attempt-1\n观察示例。\n```")
        self.run_validator(1, "missing Markdown heading anchor")

    def test_registered_historical_cases_can_share_a_document(self):
        with (self.root / "index.md").open("a", encoding="utf-8") as handle:
            handle.write("\n## 历史用例\n\n| case_id | 用例 |\n| --- | --- |\n"
                         "| sample-first | [第一个](cases/existing.md#first) |\n"
                         "| sample-second | [第二个](cases/existing.md#second) |\n")
        self.write("cases/existing.md", "# 历史测试资料\n\n## First\n\n## Second\n")
        self.modern_run("run-first")
        self.run_validator(0)

    def test_finalized_missing_field_and_invalid_results(self):
        self.case("sample-first")
        self.modern_run("run-first")
        self.change("reports/run-first.md", "- **环境**: local\n", "")
        self.run_validator(1, "required field is missing or empty: 环境")
        self.modern_run("run-first", status="错误")
        self.run_validator(1, "invalid report result")

    def test_blocked_failed_and_unexecuted_are_archivable(self):
        self.case("sample-first")
        for status in ("受阻", "失败", "未执行"):
            with self.subTest(status=status):
                self.modern_run("run-first", status=status)
                output = self.run_validator(0, options=("--finalize-check", "run-first"))
                self.assertIn("Archive structural validation passed", output.stdout)
        self.change("reports/run-first.md", "恢复授权会话", "无")
        self.run_validator(1, "reason and recovery")

    def test_report_blocked_before_selecting_an_environment(self):
        self.case("sample-first")
        self.modern_run("run-first", status="受阻")
        self.change("reports/run-first.md", "**环境**: local", "**环境**: 未确定")
        self.run_validator(0, options=("--finalize-check", "run-first"))
        self.modern_run("run-first")
        self.change("reports/run-first.md", "**环境**: local", "**环境**: 未确定")
        self.run_validator(1, "executed assertion requires an identified environment")

    def test_sync_preserves_bom_before_a_managed_catalog_at_start(self):
        index = self.root / "index.md"
        original = index.read_bytes()
        index.write_bytes(b"\xef\xbb\xbf<!-- mft-catalog:start -->\n<!-- mft-catalog:end -->\n" + original)
        self.case("sample-first")
        self.run_validator(0, options=("--sync-index",))
        self.assertTrue(index.read_bytes().startswith(b"\xef\xbb\xbf<!-- mft-catalog:start -->"))
        self.assertTrue(index.read_bytes().endswith(original))

    def test_sync_preserves_bom_and_handwriting_before_catalog(self):
        index = self.root / "index.md"
        manual = b"\xef\xbb\xbf" + index.read_bytes() + b"\nHandwritten before the catalog.\n"
        index.write_bytes(manual + b"<!-- mft-catalog:start -->\n<!-- mft-catalog:end -->\n")
        self.case("sample-first")
        self.run_validator(0, options=("--sync-index",))
        self.assertTrue(index.read_bytes().startswith(manual))

    def test_report_checks_case_and_assertion_owner(self):
        self.case("sample-first")
        self.modern_run("run-first", "missing")
        self.run_validator(1, "unknown case_id")
        self.modern_run("run-first")
        self.change("reports/run-first.md", "| shows-result |", "| unrelated |")
        self.run_validator(1, "assertion_id does not belong")

    def test_registered_legacy_case_is_allowed(self):
        with (self.root / "index.md").open("a", encoding="utf-8") as handle:
            handle.write("\n## 历史用例\n\n| case_id | 用例 |\n| --- | --- |\n"
                         "| sample-first | [现有用例](cases/existing.md) |\n")
        self.write("cases/existing.md", "# 测试资料\n")
        self.modern_run("run-first")
        self.run_validator(0)

    def test_unmarked_full_v1_case_works_at_historical_location_and_can_be_registered(self):
        self.case("sample-first")
        path = self.root / "cases/sample/sample-first.md"
        body = path.read_text().partition("## 断言")[0].replace("<!-- mft-case -->\n", "")
        body = body.replace("- **用例状态**: ready\n- **组件**: prep", "")
        path.unlink()
        self.write("cases/existing.md", "# 历史用例\n" + body.replace("../../reports/", "../reports/"))
        self.run_validator(0)
        with (self.root / "index.md").open("a", encoding="utf-8") as stream:
            stream.write("\n## 历史用例\n\n| case_id | 用例 |\n| --- | --- |\n"
                         "| sample-first | [已有用例](cases/existing.md#用例) |\n")
        self.modern_run("run-first")
        self.run_validator(0, options=("--finalize-check", "run-first"))
        self.change("cases/existing.md", "## 用例", "## 用例\n\n- **用例状态**: ready")
        self.run_validator(1, "missing mft-case marker")

    def test_unmarked_case_with_new_assertions_cannot_use_historical_path(self):
        self.case("sample-first")
        rel = "cases/sample/sample-first.md"
        self.change(rel, "<!-- mft-case -->\n", "")
        self.change(rel, "- **用例状态**: ready\n- **组件**: prep", "")
        path = self.root / rel
        self.write("cases/existing.md", path.read_text().replace("../../reports/", "../reports/"))
        path.unlink()
        self.run_validator(1, "missing mft-case marker")

    def test_unmarked_v1_shape_at_standard_path_requires_marker_or_registration(self):
        self.case("sample-first")
        rel = "cases/sample/sample-first.md"
        path = self.root / rel
        old = path.read_text().partition("## 断言")[0].replace("<!-- mft-case -->\n", "")
        self.write(rel, old.replace("- **用例状态**: ready\n- **组件**: prep", ""))
        self.run_validator(1, "missing mft-case marker")
        with (self.root / "index.md").open("a", encoding="utf-8") as stream:
            stream.write("\n## 历史用例\n\n| case_id | 用例 |\n| --- | --- |\n"
                         f"| sample-first | [已有用例]({rel}#用例) |\n")
        self.run_validator(0)

    def test_historical_case_can_be_registered_inside_its_feature_archive(self):
        rel = "features/sample-web.md"
        with (self.root / rel).open("a", encoding="utf-8") as stream:
            stream.write("\n## 用例\n\n- **case_id**: existing-case\n")
        with (self.root / "index.md").open("a", encoding="utf-8") as stream:
            stream.write("\n## 历史用例\n\n| case_id | 用例 |\n| --- | --- |\n"
                         f"| existing-case | [旧用例]({rel}#用例) |\n")
        self.modern_run("run-first", case_id="existing-case")
        self.run_validator(0, options=("--finalize-check", "run-first"))

    def test_registered_historical_case_respects_declared_id(self):
        self.write("cases/existing.md", "## 用例\n\n- **case_id**: existing-case\n")
        with (self.root / "index.md").open("a", encoding="utf-8") as stream:
            stream.write("\n## 历史用例\n\n| case_id | 用例 |\n| --- | --- |\n"
                         "| sample-first | [旧用例](cases/existing.md#用例) |\n")
        self.run_validator(1, "legacy case registration disagrees with the declared case_id")
        self.change("index.md", "| sample-first | [旧用例]", "| existing-case | [旧用例]")
        self.run_validator(0)

    def test_marked_component_and_script_require_structured_evidence(self):
        for file, header in (("components/prep.md", ""), ("scripts/README.md", "## smoke.py\n")):
            with self.subTest(file=file):
                path = self.root / file
                before = path.read_text()
                self.write(file, before.replace(header, header + "<!-- mft-evidence -->\n", 1))
                self.run_validator(1, "observed state requires a traceable evidence link")
                self.write(file, before)

    def test_git_conflicts_in_managed_documents_block_final_check_and_sync(self):
        self.case("sample-first")
        self.modern_run("run-first")
        index = self.root / "index.md"
        before = index.read_bytes()
        conflict = "<<<<<<< HEAD\n左侧\n=======\n右侧\n>>>>>>> branch\n"
        for rel in ("reports/run-first.md", "cases/sample/sample-first.md",
                    "components/prep.md", "features/sample-web.md", "scripts/README.md"):
            with self.subTest(rel=rel):
                original = (self.root / rel).read_text()
                self.write(rel, original + "\n" + conflict)
                self.run_validator(1, "unresolved merge conflict", options=("--finalize-check", "run-first"))
                self.run_validator(1, "unresolved merge conflict", options=("--sync-index",))
                self.assertEqual(before, index.read_bytes())
                self.write(rel, original + "\nSetext heading\n=======\n\n```text\n" + conflict + "```\n")
                self.run_validator(0, options=("--finalize-check", "run-first"))
                self.write(rel, original)

    def test_derived_catalog_conflict_can_still_be_rebuilt(self):
        index = self.root / "index.md"
        before = index.read_bytes()
        with index.open("ab") as stream:
            stream.write(b"\n<!-- mft-catalog:start -->\n<<<<<<< HEAD\nleft\n=======\n"
                         b"right\n>>>>>>> branch\n<!-- mft-catalog:end -->\n")
        self.run_validator(0, options=("--sync-index",))
        self.assertTrue(index.read_bytes().startswith(before))
        self.assertNotIn(b"<<<<<<<", index.read_bytes())

    def test_modern_report_cannot_downgrade_to_wft_by_removing_lifecycle(self):
        self.case("sample-first")
        self.modern_run("run-first")
        rel = "reports/run-first.md"
        self.change(rel, "<!-- mft-run-report -->", "<!-- wft-run-report -->")
        self.change(rel, "- **报告状态**: finalized\n", "")
        self.change("index.md", "[记录](reports/2026-11-27-sample.md) |",
                    "[记录](reports/2026-11-27-sample.md) |\n"
                    "| 2026-11-30 | [改标记的报告](reports/run-first.md) |")
        self.run_validator(1, "modern report structure requires the mft-run-report marker")

    def test_new_report_requires_its_marker_and_one_environment(self):
        self.case("sample-first")
        self.modern_run("run-first")
        original_env = (self.root / "environments.md").read_text()
        self.write("environments.md", original_env + "\n\n" + original_env.replace("## local", "## another"))
        rel = "reports/run-first.md"
        self.change(rel, "**环境**: local", "**环境**: local,another")
        self.change("components/prep.md", "**适用环境**: local", "**适用环境**: local,another")
        self.run_validator(1, "report environment must be one registered environment ID")
        self.change(rel, "**环境**: local,another", "**环境**: local")
        self.run_validator(0)
        self.change(rel, "<!-- mft-run-report -->", "<!-- wft-run-report -->")
        self.run_validator(1, "report lifecycle requires the mft-run-report marker")
        self.write("reports/2026-11-27-sample.md",
                   "<!-- wft-run-report -->\n\n## 证据\n\n- **run_id**: sample-run\n")
        self.modern_run("run-first")
        self.run_validator(0)

    def test_new_case_without_marker_and_invalid_placeholders(self):
        self.case("sample-first")
        rel = "cases/sample/sample-first.md"
        self.change(rel, "<!-- mft-case -->\n", "")
        self.run_validator(1, "missing mft-case marker")
        self.case("sample-first")
        self.change(rel, "**操作**: 打开结果", "**操作**: 占位")
        self.run_validator(1, "invalid placeholder")

    def test_unknown_component_duplicate_assertion_and_pending_case(self):
        self.case("sample-first")
        rel = "cases/sample/sample-first.md"
        self.change(rel, "**组件**: prep", "**组件**: missing")
        self.run_validator(1, "unknown component ID")
        self.case("sample-first")
        with (self.root / rel).open("a", encoding="utf-8") as handle:
            handle.write("| shows-result | 显示连接 | 验收契约 |\n")
        self.run_validator(1, "duplicate ID: shows-result")
        self.case("sample-first")
        self.change(rel, "**用例状态**: ready", "**用例状态**: blocked")
        self.change(rel, "**断言与预期来源**: 见下表", "**断言与预期来源**: 待确认")
        self.run_validator(1, "reason and recovery")
        self.change(rel, "**用例状态**: blocked", "**用例状态**: blocked\n"
                    "- **原因**: 缺少业务预期\n- **恢复条件**: 用户确认结果")
        self.run_validator(0)

    def test_structured_verification_needs_distinct_evidence(self):
        rel = "features/sample-web.md"
        self.change(rel, "## 元信息", "<!-- mft-evidence -->\n\n## 元信息")
        original = "[初测](../reports/2026-11-27-sample.md#证据)"
        self.change(rel, f"| observed | local | v1 | {original}", "| verified | local | v1 | 任意说明")
        self.run_validator(1, "two distinct evidence")
        self.change(rel, "任意说明", f"{original} {original}")
        self.run_validator(1, "two distinct evidence")
        self.write("reports/second-run.md", "## 证据\n\n独立复验记录。\n")
        self.change("index.md", "2026-11-27-sample.md) |",
                    "2026-11-27-sample.md) |\n| 2026-11-30 | [复验](reports/second-run.md) |")
        self.change(rel, f"{original} {original}", f"{original} [复验](../reports/second-run.md#证据)")
        self.run_validator(0)

    def test_bom_blank_lines_and_wrong_report_directory(self):
        self.draft("run-first")
        path = self.root / "reports/run-first.md"
        body = "\ufeff\n" + path.read_text()
        path.unlink()
        self.write("staging/run-first.md", body)
        self.run_validator(1, "run report must be directly under reports/")
        self.write("reports/run-first.md", body)
        (self.root / "staging/run-first.md").unlink()
        self.run_validator(1, "report marker must be on the first line")

    def test_nested_feature_and_unmarked_report_signature(self):
        self.write("features/sub/hidden.md", "## 元信息\n\n- **feature_id**: hidden\n")
        self.run_validator(1, "feature document must be directly under features/")
        (self.root / "features/sub/hidden.md").unlink()
        self.draft("run-first")
        self.change("reports/run-first.md", "<!-- mft-run-report -->\n", "")
        self.run_validator(1, "missing mft-run-report marker")

    def test_markdown_examples_do_not_define_records_fields_or_anchors(self):
        sample = (
            "\n## 示例\n\n```markdown\n## 功能\n## 元信息\n"
            "<!-- mft-run-report -->\n- **run_id**: invalid-example\n"
            "- **feature_id**: invalid-example\n[坏链接](missing.md)\n```\n"
            "\n    <!-- mft-run-report -->\n    - **run_id**: invalid-indent\n"
        )
        with (self.root / "index.md").open("a", encoding="utf-8") as handle:
            handle.write(sample)
        self.write("notes.md", sample)
        self.run_validator(0)

    def test_multiline_html_comment_cannot_define_records_or_anchors(self):
        self.write("notes.md", "<!--\n## Hidden\n<!-- mft-run-report -->\n")
        self.run_validator(0)
        self.write("notes.md", "<!--\n## Hidden\n-->\n[broken](#hidden)\n")
        self.run_validator(1, "missing Markdown heading anchor")

    def test_mounted_script_directory_is_rejected_without_reading_contents(self):
        external = self.root.parent / "external"
        external.mkdir()
        (external / "secret.sh").write_bytes(b"\xff")
        (self.root / "scripts/vendor").symlink_to(external, target_is_directory=True)
        self.run_validator(1, "managed symlink is not allowed")
        self.run_validator(1, "managed symlink is not allowed", "package")

    def test_nested_symlink_cannot_use_project_links_to_access_outside_file(self):
        external = self.root.parent.parent.parent / "outside.md"
        external.write_bytes(b"\xff")
        project_documents = self.root.parent.parent / "docs"
        (project_documents / "outside.md").symlink_to(external)
        rel = "features/sample-web.md"
        self.change(rel, "**功能名**: 样例", "**功能名**: [权威](../../outside.md#secret)")
        self.run_validator(1, "local link escapes project")
        self.run_validator(0, "external project reference pending", "package")

    def test_credential_scan_includes_fenced_examples(self):
        dummy = "not-a-real-secret-value"
        self.write("notes.md", f"~~~bash\nexport PASSWORD={dummy}\n~~~\n")
        output = self.run_validator(1, "notes.md:2: possible literal credential")
        self.assertNotIn(dummy, output.stderr + output.stdout)

    def test_package_rejects_outside_project_traversal_and_absolute_paths(self):
        file = "features/sample-web.md"
        self.change(file, "**功能名**: 样例", "**功能名**: [外部](../../../../outside.md)")
        self.run_validator(1, "local link escapes project", "package")
        self.change(file, "../../../../outside.md", "%2e%2e/%2e%2e/outside.md")
        self.run_validator(1, "unsafe local link path", "package")
        self.change(file, "%2e%2e/%2e%2e/outside.md", "/tmp/outside.md")
        self.run_validator(1, "absolute local link cannot be deferred in package mode", "package")

    def test_standalone_package_resolves_aliases_against_virtual_project(self):
        relocated = self.root.parent.parent / "unpacked"
        self.root.rename(relocated)
        self.root = relocated
        self.write("notes.md", "[内部](../testing/missing.md)\n")
        self.run_validator(1, "missing local link target", "package")
        self.write("missing.md", "# 成员\n")
        result = self.run_validator(0, mode="package")
        self.assertIn("Pending external project references: 0", result.stdout)

    def test_inline_cookies_and_secrets_after_safe_cookie_references(self):
        dummy = "fake-session-value"
        for line in (f"curl -H 'Cookie: sessionid={dummy}'",
                     f"Cookie: csrf=${{CSRF}}; sessionid={dummy}"):
            with self.subTest(line=line):
                self.write("scripts/smoke.py", line + "\n")
                result = self.run_validator(1, "possible literal credential")
                self.assertNotIn(dummy, result.stderr + result.stdout)
        self.write("scripts/smoke.py", "curl -H 'Cookie: csrf=${CSRF}; sid=[REDACTED]'\n")
        self.run_validator(0)

    def test_literal_credentials_and_reference_exemptions(self):
        examples = ("PASSWORD={value}", "tool --password {value}", '{{"token": "{value}"}}',
                    "client_secret: {value}", "jdbc:postgresql://user:{value}@localhost/db",
                    "Authorization: Bearer {value}")
        for example in examples:
            with self.subTest(example=example):
                self.write("scripts/smoke.py", example.format(value="fake-secret-value") + "\n")
                output = self.run_validator(1, "possible literal credential")
                self.assertNotIn("fake-secret-value", output.stderr + output.stdout)
        self.write("scripts/smoke.py", 'PASSWORD=${DMS_PASSWORD}\n'
                   'tool --password "$DMS_PASSWORD"\n'
                   'token: "[REDACTED]"\n'
                   'password: env:DMS_PASSWORD\n'
                   'Authorization: Bearer <redacted>\n')
        self.run_validator(0)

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
