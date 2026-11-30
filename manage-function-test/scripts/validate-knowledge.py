#!/usr/bin/env python3
"""Validate docs/testing and optionally rebuild its generated catalog."""

import argparse
from collections import defaultdict, deque
from datetime import date
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit

from knowledge_markdown import (
    CASE_MARKER, CATALOG_END, CATALOG_START, EVIDENCE_MARKER, LEGACY_RUN_MARKER,
    RUN_MARKER, credential_offsets, structure,
)


STATES = set("static inferred observed verified stale deprecated".split())
IDENTIFIER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
FIELD = re.compile(r"^- \*\*([^*\n]+)\*\*:[ \t]*(.*)$", re.M)
LINK = re.compile(r"\]\((<[^>\n]+>|[^)\n]+)\)")
ENV_FIELDS = "产品形态 入口与域名 认证方式 角色 部署版本 源码版本 授权范围 证据".split()
COMPONENT_FIELDS = (
    "标识 目的 适用环境 验证基线 所需权限/角色 依赖组件 输入参数 输出 "
    "前置条件检查方式 前置条件不满足时 执行方式 成功验证方式 幂等性 资源隔离与清理 副作用与安全限制 状态 证据"
).split()
SCRIPT_FIELDS = "路径 用途 执行命令 依赖环境 输入 输出 结果判定 超时与重试 副作用 环境 验证基线 状态 证据".split()
ITEM_COLUMNS = ["条目", "状态", "环境", "验证基线与适用条件", "证据"]
CASE_FIELDS = "case_id feature_id 目标 适用条件 角色 前置调用 输入 操作 断言与预期来源 清理 证据".split()
LEGACY_RUN_SECTIONS = {"环境与范围", "用例与逐项断言", "资源台账与清理"}
RUN_SECTIONS = (
    "环境与范围", "用例与逐项断言", "交互与 UI 验收", "确定缺陷", "疑似缺陷",
    "建议优化", "资源台账与清理", "执行效率", "知识更新与待验",
)
RUN_FIELDS = "run_id 报告状态 环境 日期 执行者 范围 产品形态 版本与映射 角色与授权".split()
PREFLIGHT_FIELDS = "预校验命令 预校验模式 预校验退出码 预校验摘要".split()
RUN_COLUMNS = "case_id 总体状态 assertion_id 预期及来源 本轮实际及证据 断言状态 原因 恢复条件".split()
V1_RUN_COLUMNS = "case_id|总体状态|assertion_id 与断言|预期及来源|本轮实际及证据 ID|断言状态".split("|")
ASSERTION_RESULTS = {"通过", "失败", "待验", "受阻", "未执行"}
CASE_EXTENSIONS = {"用例状态", "组件"}
CASE_ASSERTION_COLUMNS = ["assertion_id", "断言", "预期来源"]
INLINE_LINK = re.compile(r"!?\[[^\]\n]*" + LINK.pattern)
GIT_CONFLICT = re.compile(r"^(?:<{7,}|>{7,}|\|{7,})(?:[ \t]+|$)", re.M)
PLACEHOLDER_EVIDENCE = {
    "todo", "tbd", "n/a", "example", "placeholder", "待补", "待补充", "待确认",
    "待验证", "未记录", "示例", "占位", "无", "同上", "见上", "-", "—",
}
SCRIPT_SUFFIXES = {
    ".bash", ".bat", ".cjs", ".cmd", ".fish", ".js", ".jsx", ".lua", ".mjs",
    ".php", ".pl", ".ps1", ".py", ".rb", ".sh", ".sql", ".ts", ".tsx", ".zsh",
}


def sections(body):
    headings = list(re.finditer(r"^## (.+)$", body, re.M))
    for i, match in enumerate(headings):
        stop = headings[i + 1].start() if i + 1 < len(headings) else len(body)
        yield match[1].strip(), body[match.end():stop]


def plain(value):
    return value.strip().strip("`")


def state_token(value):
    value = value.strip()
    if len(value) > 4 and value[:2] in ("**", "__") and value.endswith(value[:2]):
        value = value[2:-2]
    return plain(value)


def table_line(line):
    return [part.strip().replace(r"\|", "|") for part in re.split(r"(?<!\\)\|", line.strip()[1:-1])]


def slug(heading):
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


class Validator:
    def __init__(self, root, mode, preflight=None, finalize=None):
        self.root = root
        self.mode = mode
        self.preflight = preflight
        self.finalize = finalize
        self.project = root
        if (root.parent.name, root.name) == ("docs", "testing"):
            self.project = root.parent.parent
        self.errors = []
        self.documents = {}
        self.structures = {}
        self.files = []
        self.warnings = []
        self.report_states = {}
        self.assertions_by_case = {}
        self.pending_links = []
        self.cases = {}
        self.runs_by_path = {}
        self.catalog_span = None
        self.index_ends_in_example = False

    def error(self, where, message):
        self.errors.append(f"{where}: {message}")

    def read(self, path):
        resolved = path.resolve()
        if path.is_symlink() or self.root not in resolved.parents:
            self.error(path.name, "knowledge files must be inside the knowledge directory")
            return ""
        return path.read_text(encoding="utf-8")

    def fields(self, body, required, where):
        result = {}
        for match in FIELD.finditer(body):
            name, value = match.groups()
            if name in result and name in required:
                self.error(where, f"duplicate field: {name}")
            if not value.strip():
                continuation = re.match(r"\n(?:\n)*[ \t]+(\S[^\n]*)", body[match.end():])
                if continuation:
                    value = continuation[1]
            result[name] = plain(value)
        for name in required:
            if not result.get(name):
                self.error(where, f"required field is missing or empty: {name}")
        return result

    def keyed_sections(self, body, where):
        result = {}
        for name, content in sections(body):
            if name in result:
                self.error(where, "duplicate level-two heading")
            result[name] = content
        return result

    def rows(self, body, header, where):
        lines = [line.strip() for line in body.splitlines() if line.strip().startswith("|")]
        if not lines or not lines[0].endswith("|") or table_line(lines[0]) != header:
            self.error(where, "expected table header: " + " / ".join(header))
            return
        if len(lines) < 2 or len(table_line(lines[1])) != len(header) or not all(
            re.fullmatch(r":?-{3,}:?", cell) for cell in table_line(lines[1])
        ):
            self.error(where, "invalid Markdown table separator")
            return
        for line in lines[2:]:
            cells = table_line(line)
            if len(cells) != len(header) or not all(cells) or not line.endswith("|"):
                self.error(where, "incomplete table row")
                continue
            yield [plain(cell) for cell in cells]

    def unique_id(self, value, known, where):
        if not IDENTIFIER.fullmatch(value):
            self.error(where, "invalid or missing lowercase kebab-case ID")
            return False
        if value in known:
            self.error(where, f"duplicate ID: {value}")
            return False
        return True

    def state(self, value, where):
        status = state_token(value)
        if status not in STATES:
            self.error(where, "unknown or missing knowledge state")
        return status

    def evidence(self, status, value, where, path, structured):
        evidence = state_token(value).lower().rstrip("。.!！")
        if status == "verified" and (not evidence or evidence in PLACEHOLDER_EVIDENCE):
            self.error(where, "verified state requires non-placeholder evidence")
        if status in {"observed", "verified"}:
            sources = self.evidence_links(path, value, run_only=True, where=where)
            if structured and status == "observed" and not sources:
                self.error(where, "observed state requires a traceable evidence link")
            if structured and status == "verified" and len(sources) < 2:
                self.error(where, "verified state requires two distinct evidence records")

    def environment(self, value, known, where):
        refs = [plain(part) for part in value.split(",")]
        if any(ref not in known for ref in refs):
            self.error(where, "unknown or missing environment ID")

    def target(self, cell, where):
        match = LINK.search(cell)
        if not match:
            self.error(where, "index target must be a Markdown link")
            return ""
        return unquote(match[1].strip("<>")).partition("#")[0]

    def index(self, catalog, title, header, folder, ids, status_column=None, optional=()):
        where = f"index.md / {title}"
        seen = set()
        expected = {entry[0]: key for key, entry in ids.items()}
        for row in self.rows(catalog.get(title, ""), header, where):
            target = self.target(row[-1] if title != "脚本" else row[0], where)
            if target in seen:
                self.error(where, "duplicate index target")
            seen.add(target)
            key = expected.get(target)
            if key is None:
                self.error(where, f"index target is absent from {folder} or is in the wrong section")
                continue
            if title in ("功能", "操作组件") and row[0] != key:
                self.error(where, "index ID disagrees with document ID")
            if status_column is not None:
                status = self.state(row[status_column], where)
                if status != ids[key][1]:
                    self.error(where, "index state disagrees with document state")
        for missing in sorted(expected.keys() - seen - set(optional)):
            self.error(where, f"missing index entry: {missing}")

    def scan_credentials(self, path, raw):
        relative = path.relative_to(self.root)
        for offset in sorted(set(credential_offsets(raw))):
            line = raw.count("\n", 0, offset) + 1
            self.error(f"{relative}:{line}", "possible literal credential")

    def check_links(self, path, body):
        rel = path.relative_to(self.root)
        for match in LINK.finditer(body):
            line = body.count("\n", 0, match.start()) + 1
            self.resolve_link(path, match[1], f"{rel}:{line}")

    def resolve_link(self, path, link, where=None):
        # External URLs are reference metadata. The validator never fetches them.
        def reject(message):
            if where is not None:
                self.error(where, message)
            return None

        try:
            parsed = urlsplit(link.strip("<>"))
        except ValueError:
            return reject("invalid Markdown link")
        if parsed.scheme and parsed.scheme != "file" or parsed.netloc and not parsed.scheme:
            return None
        link_path = unquote(parsed.path)
        encoded_traversal = any("%" in part and unquote(part) in {".", ".."}
                                for part in parsed.path.split("/"))
        if parsed.netloc or encoded_traversal or re.search(r"%2f|%5c", parsed.path, re.I) or re.search(r"[\x00-\x1f\\]", link_path):
            return reject("unsafe local link path")
        absolute = Path(link_path).is_absolute()
        if self.mode == "package" and (absolute or parsed.scheme == "file"):
            return reject("absolute local link cannot be deferred in package mode")

        source = path.parent / link_path if link_path else path
        local = Path(os.path.normpath(source))
        project = self.project
        if self.mode == "package":
            # Extracted packages retain the virtual docs/testing depth.
            depth = len(path.parent.relative_to(self.root).parts) + 2
            for part in Path(link_path).parts:
                depth += -1 if part == ".." else 1
                if depth < 0:
                    return reject("local link escapes project")
            virtual_root = Path("/docs/testing")
            virtual = Path(os.path.normpath(virtual_root / path.parent.relative_to(self.root) / link_path))
            if not link_path:
                virtual = virtual_root / path.relative_to(self.root)
            if virtual != virtual_root and virtual_root not in virtual.parents:
                if where is not None:
                    hint = "(redacted path)" if any(credential_offsets(link_path)) else link_path
                    self.pending_links.append((where, hint))
                return virtual, unquote(parsed.fragment), True
            source = local = self.root / virtual.relative_to(virtual_root)
            project = self.root
        if local != project and project not in local.parents:
            return reject("local link escapes project")
        target = source.resolve()
        if target != project and project not in target.parents:
            return reject("knowledge link escapes package via symlink" if self.mode == "package"
                          else "local link escapes project")
        if not target.exists():
            return reject("missing local link target")
        fragment = unquote(parsed.fragment)
        if fragment and target.suffix.lower() == ".md" and target.is_file():
            visible = self.structures.get(target)
            if visible is None:
                visible = structure(target.read_text(encoding="utf-8"))[0]
            anchors = set()
            for heading in re.findall(r"^ {0,3}#{1,6}[ \t]+(.+)$", visible, re.M):
                anchor = slug(heading.strip())
                candidate = anchor
                suffix = 1
                while candidate in anchors:
                    candidate = f"{anchor}-{suffix}"
                    suffix += 1
                anchors.add(candidate)
            if fragment not in anchors:
                return reject("missing Markdown heading anchor")
        return target, fragment, False

    def validate_graph(self, graph):
        pending = {node: len(deps & graph.keys()) for node, deps in graph.items()}
        consumers = {node: [] for node in graph}
        for node, deps in graph.items():
            for dep in deps:
                if dep not in graph:
                    self.error(f"components/{node}.md", f"missing component dependency: {dep}")
                else:
                    consumers[dep].append(node)
        ready = deque(node for node in graph if not pending[node])
        while ready:
            for consumer in consumers[ready.popleft()]:
                pending[consumer] -= 1
                if pending[consumer] == 0:
                    ready.append(consumer)
        if any(pending.values()):
            blocked = ", ".join(sorted(node for node in pending if pending[node]))
            self.error("components", f"dependency cycle or blocked by one: {blocked}")

    def items(self, document, path, environments, owners, required, structured):
        where = path.relative_to(self.root).as_posix()
        if "知识条目" not in document and not required:
            return
        rows = list(self.rows(document.get("知识条目", ""), ITEM_COLUMNS, where))
        if not rows:
            self.error(where, "knowledge item table must contain at least one item")
        scopes = defaultdict(set)
        for item, status, env, baseline, evidence in rows:
            if self.unique_id(item, (), where):
                if owners.setdefault(item, where) != where:
                    self.error(where, f"duplicate ID: {item} (another owning document)")
                scope = {(plain(ref), " ".join(baseline.split())) for ref in env.split(",")}
                if scope & scopes[item]:
                    self.error(where, f"duplicate ID: {item} (same environment and baseline)")
                scopes[item].update(scope)
            status = self.state(status, where)
            self.evidence(status, evidence, f"{where} / {item}", path, structured)
            self.environment(env, environments, where)

    def discover_files(self):
        def walk_error(error):
            raise error

        for directory, dirs, files in os.walk(self.root, onerror=walk_error):
            directories = []
            for name in sorted(dirs) + sorted(files):
                if name == "__MACOSX" or name == ".DS_Store" or name.startswith("._"):
                    continue
                path = Path(directory) / name
                if path.is_symlink():
                    self.error(path.relative_to(self.root), "managed symlink is not allowed")
                elif name in dirs:
                    directories.append(name)
                elif path.is_file():
                    self.files.append(path)
            dirs[:] = directories

    def scan_scripts(self, registered):
        directory = self.root / "scripts"
        for path in self.files:
            if directory not in path.parents:
                continue
            relative = path.relative_to(self.root).as_posix()
            script = relative in registered or path.suffix.lower() in SCRIPT_SUFFIXES
            if not script and not path.suffix:
                with path.open("rb") as stream:
                    script = stream.read(2) == b"#!"
            if script:
                if relative not in registered:
                    self.error(relative, "unregistered script (missing scripts/README.md entry)")
                self.scan_credentials(path, self.read(path))

    def catalog_source(self, body):
        scan, self.index_ends_in_example = structure(body)
        conflict_markers = list(GIT_CONFLICT.finditer(scan))
        starts = list(re.finditer(rf"^{re.escape(CATALOG_START)}[ \t]*$", scan, re.M))
        ends = list(re.finditer(rf"^{re.escape(CATALOG_END)}[ \t]*$", scan, re.M))
        if starts or ends:
            if len(starts) != 1 or len(ends) != 1 or starts[0].end() >= ends[0].start():
                self.error("index.md", "invalid managed catalog markers")
            else:
                start, end = starts[0].start(), ends[0].end()
                self.catalog_span = start, end
                # Keep line offsets while skipping links from the derived catalog.
                scan = scan[:start] + "\n" * scan[start:end].count("\n") + scan[end:]
        start, end = self.catalog_span or (0, 0)
        if any(not start <= marker.start() < end for marker in conflict_markers):
            self.error("index.md", "unresolved merge conflict outside the managed catalog")
        return scan

    def sync_index(self):
        path = self.root / "index.md"
        lines = [CATALOG_START, "## 用例与运行记录", "", "### 用例", ""]
        for case_id, rel in sorted(self.cases.items(), key=lambda entry: entry[1]):
            lines.append(f"- [{case_id}]({rel})")
        lines.extend(["", "### 运行记录", ""])
        for rel, run_id in sorted(self.runs_by_path.items(), reverse=True):
            legacy = self.report_states[self.root / rel][1] == "legacy-mft"
            label = f"{run_id}（旧版）" if legacy else run_id
            lines.append(f"- [{label}]({rel})")
        block = "\n".join([*lines, CATALOG_END])
        original = self.documents[path]
        before = path.read_bytes()
        if before.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n") != original:
            raise OSError("index changed during rebuild")
        newline = b"\r\n" if b"\r\n" in before else b"\n"
        encoded = block.encode("utf-8").replace(b"\n", newline)
        if self.catalog_span:
            start, end = self.catalog_span
            source_lines = before.splitlines(keepends=True)
            scan_source = original.lstrip("\ufeff")
            first = scan_source.count("\n", 0, start)
            last = scan_source.count("\n", 0, end)
            old_end = source_lines[last]
            line_ending = old_end[len(old_end.rstrip(b"\r\n")):]
            prefix = source_lines[:first]
            if first == 0 and before.startswith(b"\xef\xbb\xbf"):
                prefix = [b"\xef\xbb\xbf"]
            content = b"".join([*prefix, encoded, line_ending, *source_lines[last + 1:]])
        else:
            separator = newline if original.endswith("\n") else newline * 2
            content = before + separator + encoded + newline
        if content == before:
            return
        mode = path.stat().st_mode & 0o777
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            temporary.chmod(mode)
            if path.is_symlink() or path.read_bytes() != before:
                raise OSError("index changed during rebuild")
            temporary.replace(path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    def classify(self, path, body, indexed_reports, historical_paths):
        rel = path.relative_to(self.root)
        folder = rel.parts[0]
        chapter = dict(sections(body))
        headers = chapter.keys()
        keys = {key for key, _ in FIELD.findall(body)}
        markers = [line.strip() for line in body.splitlines()
                   if line.strip() in {CASE_MARKER, RUN_MARKER, LEGACY_RUN_MARKER}]
        marker = markers[0] if markers else None
        if len(markers) > 1:
            self.error(rel, "multiple knowledge record markers")
        if marker in {CASE_MARKER, RUN_MARKER} and body.split("\n", 1)[0].rstrip() != marker:
            kind = "report" if marker == RUN_MARKER else "case"
            self.error(rel, f"{kind} marker must be on the first line")
        modern_report = "报告状态" in keys or (
            "run_id" in keys and (
                bool(set(PREFLIGHT_FIELDS) & keys)
                or any(table_line(line) == RUN_COLUMNS for line in body.splitlines() if line.startswith("|"))
            )
        )
        if marker in {RUN_MARKER, LEGACY_RUN_MARKER} or modern_report:
            if path.parent != self.root / "reports":
                self.error(rel, "run report must be directly under reports/")
            if marker is None:
                self.error(rel, "missing mft-run-report marker")
            elif marker == LEGACY_RUN_MARKER and modern_report:
                usage = "report lifecycle" if "报告状态" in keys else "modern report structure"
                self.error(rel, f"{usage} requires the mft-run-report marker")
            return "report"
        assertion_table = any(
            table_line(line)[0] == CASE_ASSERTION_COLUMNS[0]
            for line in chapter.get("断言", "").splitlines() if line.startswith("|")
        )
        case_context = folder == "cases" or "case_id" in keys or "用例" in headers
        modern_case = case_context and (bool(CASE_EXTENSIONS & keys) or assertion_table)
        case_identity = {"case_id", "feature_id"} <= keys
        standard_case = folder == "cases" and len(rel.parts) == 3 and case_identity
        feature_metadata = any(key == "feature_id" for key, _ in FIELD.findall(chapter.get("元信息", "")))
        if marker == CASE_MARKER or (modern_case and not feature_metadata) or (
            standard_case and path not in historical_paths
        ):
            if marker != CASE_MARKER:
                self.error(rel, "missing mft-case marker")
            return "case"
        if ("feature_id" in keys and (
            folder == "features" or "元信息" in headers or "知识条目" in headers
        )) or (folder == "features" and path.name.endswith("-web.md")):
            if path.parent != self.root / "features":
                self.error(rel, "feature document must be directly under features/")
            return "feature"
        if case_identity and ("用例" in headers or set(CASE_FIELDS) <= keys):
            return None
        if folder == "components" and (
            "标识" in keys or {"依赖组件", "所需权限/角色"} <= keys
        ):
            if path.parent != self.root / "components":
                self.error(rel, "component document must be directly under components/")
            return "component"
        if folder == "reports":
            report_like = "run_id" in keys or LEGACY_RUN_SECTIONS <= headers
            if path.parent == self.root / "reports" and (
                report_like or rel.as_posix() in indexed_reports
                or re.match(r"^\d{4}-\d{2}-\d{2}-", path.stem)
            ):
                return "report"
            if report_like:
                self.error(rel, "run report must be directly under reports/")
        if folder in {"cases", "features", "components"} and (
            keys & {"case_id", "feature_id", "用例状态", "标识"} or headers & {"用例", "元信息", "知识条目"}
        ):
            self.warnings.append((rel, "possible knowledge record with no recognized type"))
        return None

    def evidence_links(self, path, value, run_only=False, evidence_anchors=None, where=None):
        sources = set()
        for match in LINK.finditer(value):
            found = self.resolve_link(path, match[1])
            if found is None:
                continue
            target, fragment, pending = found
            if not (pending or target.is_file()) or target == path and (not fragment or run_only):
                continue
            if evidence_anchors is not None:
                if target == path and fragment not in evidence_anchors:
                    continue
                if target.suffix.lower() == ".md" and (
                    not fragment or target in {self.root / "index.md", self.root / "environments.md",
                                               self.root / "scripts/README.md"}
                    or any(self.root / folder in target.parents for folder in ("features", "components", "cases"))
                ):
                    continue
            if target in self.report_states:
                run, state = self.report_states[target]
                if evidence_anchors is not None and target != path:
                    continue
                if where is not None and state == "in-progress" and run != self.preflight:
                    self.error(where, f"unpublished evidence from in-progress run {run}; "
                               "keep the pending changes in its run report or a separate worktree, "
                               "then publish that run's knowledge with its archive")
                    continue
            elif run_only and (not fragment or target.suffix.lower() != ".md"):
                # Equivalent evidence must point to a concrete project record section.
                continue
            sources.add(target)
        return sources

    def concrete(self, value, allow_none=False, allow_pending=False):
        value = state_token(value).lower().rstrip("。.!！")
        if not value:
            return False
        if allow_none and value in {"无", "不适用"}:
            return True
        if allow_pending and value.startswith("待确认"):
            return True
        return (value not in PLACEHOLDER_EVIDENCE | {"不适用"}
                and not re.match(r"^(?:待确认|待补充)(?:[：:\s]|$)", value))

    def validate_case(self, path, body, features, components):
        rel = path.relative_to(self.root).as_posix()
        document = self.keyed_sections(body, rel)
        case_body = document.get("用例", "")
        modern = bool(CASE_EXTENSIONS.intersection(key for key, _ in FIELD.findall(case_body))
                      or "断言" in document)
        required = CASE_FIELDS + sorted(CASE_EXTENSIONS) if modern else CASE_FIELDS
        fields = self.fields(case_body, required, rel)
        case_id, feature_id = fields.get("case_id", ""), fields.get("feature_id", "")
        if self.unique_id(case_id, self.cases, rel):
            self.cases[case_id] = rel
        if feature_id not in features:
            self.error(rel, "unknown feature_id")
        if rel != f"cases/{feature_id}/{case_id}.md":
            self.error(rel, "case path disagrees with feature_id and case_id")
        status = fields.get("用例状态", "ready")
        pending = status in {"pending", "blocked"}
        if status != "ready" and not pending:
            self.error(rel, "invalid case lifecycle")
        if modern:
            for name in CASE_FIELDS[2:]:
                value = fields.get(name, "")
                if value and not self.concrete(value, name in {"前置调用", "输入", "清理"},
                                               pending and name in {"断言与预期来源", "证据"}):
                    self.error(rel, f"invalid placeholder in case field: {name}")
        if pending:
            fields.update(self.fields(case_body, ["原因", "恢复条件"], rel))
            if not all(self.concrete(fields.get(key, "")) for key in ("原因", "恢复条件")):
                self.error(rel, "pending or blocked case requires reason and recovery")
        if modern:
            if not self.evidence_links(path, fields.get("证据", ""), where=rel):
                if not (pending and fields.get("证据", "").startswith("待确认")):
                    self.error(rel, "case evidence must link to a project record")
            dependencies = fields.get("组件", "")
            if dependencies != "无":
                seen = set()
                for component in map(plain, dependencies.split(",")):
                    if self.unique_id(component, seen, rel):
                        seen.add(component)
                        if component not in components:
                            self.error(rel, f"unknown component ID: {component}")
            assertions = set()
            self.assertions_by_case[case_id] = assertions
            if "断言" in document:
                for aid, text, source in self.rows(document["断言"], CASE_ASSERTION_COLUMNS, rel):
                    if self.unique_id(aid, assertions, rel):
                        assertions.add(aid)
                    if not self.concrete(text) or not self.concrete(source, allow_pending=pending):
                        self.error(rel, "invalid placeholder in assertion declaration")
            if status == "ready" and not assertions:
                self.error(rel, "ready case requires at least one assertion declaration")

    def legacy_cases(self, registrations):
        cases, entries = set(), set()
        reserved = {self.root / rel for rel in self.cases.values()} | set(self.report_states)
        reserved.update({self.root / "index.md", self.root / "environments.md"})
        for case_id, found in registrations:
            if found is None or not (found[2] or found[0].is_file()):
                self.error("index.md", "legacy case must link to one existing case record")
            elif found[:2] in entries or found[0] in reserved:
                self.error("index.md", "legacy case target is already registered or is not a case record")
            else:
                entries.add(found[:2])
                declared_ids = {plain(value) for key, value in FIELD.findall(self.structures.get(found[0], ""))
                                if key == "case_id"}
                if len(declared_ids) == 1 and case_id not in declared_ids:
                    self.error("index.md", "legacy case registration disagrees with the declared case_id")
            if self.unique_id(case_id, cases | self.cases.keys(), "index.md"):
                cases.add(case_id)
        return cases

    def identify_report(self, path, body, runs):
        rel = path.relative_to(self.root).as_posix()
        fields = FIELD.findall(body)
        ids = [plain(value) for key, value in fields if key == "run_id"]
        markers = {line.strip() for line in body.splitlines()}
        has_lifecycle = any(key == "报告状态" for key, _ in fields)
        modern = RUN_MARKER in markers or has_lifecycle
        if not ids and (modern or LEGACY_RUN_MARKER in markers
                        or LEGACY_RUN_SECTIONS <= {name for name, _ in sections(body)}):
            self.error(rel, "run report is missing run_id")
        for run in ids:
            if self.unique_id(run, runs, rel):
                runs.add(run)
        if len(ids) > 1:
            self.error(rel, "report contains multiple run_id fields")
        run = ids[0] if ids else ""
        if not modern:
            return run, "legacy"
        if run and path.name != f"{run}.md":
            self.error(rel, "report filename disagrees with run_id")
        document = self.keyed_sections(body, rel)
        if not has_lifecycle and self.is_v1_report(document, rel):
            return run, "legacy-mft"
        metadata = document.get("环境与范围", "")
        lifecycle = self.fields(metadata, ["run_id", "报告状态"], rel).get("报告状态", "")
        if lifecycle not in {"in-progress", "finalized"}:
            self.error(rel, "invalid report lifecycle (报告状态 requires in-progress or finalized)")
        if metadata and sum(key == "报告状态" for key, _ in fields) != 1:
            self.error(rel, "report must declare one lifecycle in 环境与范围")
        return run, lifecycle

    def is_v1_report(self, document, where):
        if not all(document.get(section, "").strip() for section in RUN_SECTIONS):
            return False
        table = document["用例与逐项断言"]
        first = next((line for line in table.splitlines() if line.startswith("|")), "")
        return bool(first and table_line(first) == V1_RUN_COLUMNS
                    and list(self.rows(table, V1_RUN_COLUMNS, where)))

    def validate_report(self, path, body, environments, legacy_cases, preflight=False):
        rel = path.relative_to(self.root).as_posix()
        document = dict(sections(body))
        for name in RUN_SECTIONS:
            if name not in document:
                self.error(rel, f"missing required report section: {name}")
            elif not self.concrete(document[name], allow_none=True):
                self.error(rel, f"empty or placeholder report section: {name}")
        metadata = self.fields(document.get("环境与范围", ""), RUN_FIELDS, rel)
        for key in RUN_FIELDS[2:]:
            if metadata.get(key) and not self.concrete(metadata[key]):
                self.error(rel, f"invalid placeholder in report field: {key}")
        environment = metadata.get("环境", "")
        if environment != "未确定" and environment not in environments:
            self.error(rel, "report environment must be one registered environment ID or 未确定")
        report_date = metadata.get("日期", "")
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", report_date):
                raise ValueError()
            date.fromisoformat(report_date)
        except ValueError:
            self.error(rel, "report date must be valid YYYY-MM-DD")
        if metadata.get("产品形态") not in {"Web", "桌面客户端", "双端"}:
            self.error(rel, "invalid report product form")
        if not preflight:
            record = self.fields(document.get("知识更新与待验", ""), PREFLIGHT_FIELDS, rel)
            modes = {"project", "package"} if self.mode == "package" else {"project"}
            if record.get("预校验模式") not in modes or record.get("预校验退出码") != "0":
                self.error(rel, "finalized report requires a successful preflight in the applicable mode")
            for key in ("预校验命令", "预校验摘要"):
                if not self.concrete(record.get(key, "")):
                    self.error(rel, f"invalid report preflight field: {key}")
            run = metadata.get("run_id", "")
            if run and not re.search(rf"(?:^|\s)--preflight\s+{re.escape(run)}(?:\s|$)",
                                     record.get("预校验命令", "")):
                self.error(rel, "preflight command must reference the same run_id")

        assertion_body = document.get("用例与逐项断言", "")
        evidence_anchors = set()
        evidence_ids = set()
        evidence_body = document.get("证据", "")
        headings = list(re.finditer(r"^###[ \t]+(.+)$", evidence_body, re.M))
        for index, heading in enumerate(headings):
            evidence_id = heading[1].strip()
            if self.unique_id(evidence_id, evidence_ids, rel):
                evidence_ids.add(evidence_id)
            end = headings[index + 1].start() if index + 1 < len(headings) else len(evidence_body)
            content = evidence_body[heading.end():end]
            narrative = INLINE_LINK.sub("", content)
            narrative = re.sub(r"(?m)^[ \t]*(?:[-+*]|[0-9]+[.)])(?:[ \t]+|$)", "", narrative)
            if self.concrete(narrative) or self.evidence_links(path, content, evidence_anchors=set()):
                evidence_anchors.add(evidence_id)
        grouped = defaultdict(dict)
        for case_id, overall, assertion, expectation, actual, result, reason, recovery in self.rows(
            assertion_body, RUN_COLUMNS, rel
        ):
            if not IDENTIFIER.fullmatch(case_id):
                self.error(rel, "invalid case_id in report")
                continue
            if case_id not in self.cases and case_id not in legacy_cases:
                self.error(rel, f"unknown case_id: {case_id}")
                continue
            if result not in ASSERTION_RESULTS or overall not in ASSERTION_RESULTS | {"部分通过"}:
                self.error(rel, "invalid report result")
                continue
            scope_only = assertion == "无" and result in {"受阻", "未执行", "待验"}
            if not scope_only:
                if not IDENTIFIER.fullmatch(assertion):
                    self.error(rel, "invalid assertion_id")
                elif case_id in self.assertions_by_case and assertion not in self.assertions_by_case[case_id]:
                    self.error(rel, f"assertion_id does not belong to {case_id}: {assertion}")
            if assertion in grouped[case_id]:
                self.error(rel, f"duplicate report assertion_id for {case_id}: {assertion}")
            grouped[case_id][assertion] = (result, overall)
            if not self.concrete(expectation, allow_pending=result in {"受阻", "未执行", "待验"}):
                self.error(rel, "report assertion requires a concrete expectation or explicit pending state")
            if result in {"通过", "失败"}:
                if environment == "未确定":
                    self.error(rel, "executed assertion requires an identified environment")
                if not self.evidence_links(path, actual, evidence_anchors=evidence_anchors):
                    self.error(rel, "executed assertion requires a traceable evidence link from this run")
            if result != "通过" and not (self.concrete(reason) and self.concrete(recovery)):
                self.error(rel, "non-passing assertion requires reason and recovery")

        if not grouped:
            fields = self.fields(assertion_body, ["原因", "恢复条件"], rel)
            if not all(self.concrete(fields.get(key, "")) for key in ("原因", "恢复条件")):
                self.error(rel, "report without executed cases requires reason and recovery")
        for case_id, assertions in grouped.items():
            results = {result for result, _ in assertions.values()}
            overalls = {overall for _, overall in assertions.values()}
            if "无" in assertions and len(assertions) > 1:
                self.error(rel, f"case-level result cannot be mixed with assertions: {case_id}")
            overall = next(status for status in ("失败", "通过", "受阻", "待验", "未执行") if status in results)
            if overall == "通过" and len(results) > 1:
                overall = "部分通过"
            if overalls != {overall}:
                self.error(rel, f"case result disagrees with assertion results: {case_id}")

    def validate(self):
        self.discover_files()
        for required in ("index.md", "environments.md"):
            if self.root / required not in self.files:
                self.error(required, "required file is missing")
        for path in self.files:
            if path.suffix.lower() == ".md":
                raw = self.read(path)
                self.documents[path] = raw
                self.structures[path] = structure(raw)[0]
        index_path = self.root / "index.md"
        index_body = self.catalog_source(self.documents.get(index_path, ""))
        for path, raw in self.documents.items():
            self.scan_credentials(path, raw)
            body = index_body if path == index_path else self.structures[path]
            if path != index_path:
                conflict = GIT_CONFLICT.search(body)
                if conflict:
                    line = body.count("\n", 0, conflict.start()) + 1
                    self.error(f"{path.relative_to(self.root)}:{line}", "unresolved merge conflict")
            self.check_links(path, body)
        catalog = self.keyed_sections(index_body, "index.md")
        if not re.search(r"\]\((?:\./)?environments\.md\)", catalog.get("环境", "")):
            self.error("index.md", "environment catalog must link environments.md")
        environments = self.keyed_sections(
            self.structures.get(self.root / "environments.md", ""), "environments.md"
        )
        if not environments:
            self.error("environments.md", "at least one environment is required")
        for env, body in environments.items():
            self.unique_id(env, set(), "environments.md")
            self.fields(body, ENV_FIELDS, "environments.md")

        features, components, scripts, reports = {}, {}, {}, {}
        graph, items, runs = {}, {}, set()
        indexed_reports = {unquote(match[1].strip("<>")).partition("#")[0]
                           for match in LINK.finditer(catalog.get("报告", ""))}
        registrations = []
        if "历史用例" in catalog:
            for case_id, cell in self.rows(catalog["历史用例"], ["case_id", "用例"], "index.md"):
                links = list(LINK.finditer(cell))
                found = self.resolve_link(index_path, links[0][1]) if len(links) == 1 else None
                registrations.append((case_id, found))
        historical_paths = {found[0] for _, found in registrations if found is not None}
        records = {}
        for path, body in self.structures.items():
            if path == index_path or path in {self.root / "environments.md", self.root / "scripts/README.md"}:
                continue
            kind = self.classify(path, body, indexed_reports, historical_paths)
            records[path] = kind
            if kind == "report":
                self.report_states[path] = self.identify_report(path, body, runs)

        for path, kind in records.items():
            body = self.structures[path]
            rel = path.relative_to(self.root).as_posix()
            if kind == "feature":
                doc = self.keyed_sections(body, rel)
                fields = self.fields(doc.get("元信息", ""), ["feature_id", "功能名", "验证基线"], rel)
                fid = fields.get("feature_id", "")
                if self.unique_id(fid, features, rel):
                    features[fid] = (rel,)
                    if path.name not in (f"{fid}.md", f"{fid}-web.md"):
                        self.error(rel, "feature filename disagrees with feature_id")
                structured = path.name == f"{fid}.md" or EVIDENCE_MARKER in map(str.strip, body.splitlines())
                self.items(doc, path, environments, items, required=True, structured=structured)
            elif kind == "component":
                fields = self.fields(body, COMPONENT_FIELDS, rel)
                cid = fields.get("标识", "")
                status = self.state(fields.get("状态", ""), rel)
                structured = EVIDENCE_MARKER in map(str.strip, body.splitlines())
                self.evidence(status, fields.get("证据", ""), rel, path, structured)
                if self.unique_id(cid, components, rel):
                    components[cid] = (rel, status)
                    if cid != path.stem:
                        self.error(rel, "component filename disagrees with ID")
                    deps = fields.get("依赖组件", "").split(",")
                    graph[cid] = set()
                    if deps != ["无"]:
                        for dep in map(plain, deps):
                            if IDENTIFIER.fullmatch(dep):
                                graph[cid].add(dep)
                            else:
                                self.error(rel, "invalid dependency ID (use comma-separated IDs or 无)")
                self.environment(fields.get("适用环境", ""), environments, rel)
                self.items(self.keyed_sections(body, rel), path, environments, items, required=False,
                           structured=structured)
            elif kind == "report":
                reports[rel] = (rel,)
                run, state = self.report_states[path]
                if state in {"finalized", "legacy-mft"}:
                    self.runs_by_path[rel] = run

        for path, kind in records.items():
            if kind == "case":
                self.validate_case(path, self.structures[path], features, components)
        legacy_cases = self.legacy_cases(registrations)
        for path, (run, state) in self.report_states.items():
            target_preflight = self.preflight is not None and run == self.preflight
            if state == "finalized" or (state == "in-progress" and target_preflight):
                self.validate_report(path, self.structures[path], environments, legacy_cases,
                                     preflight=target_preflight and state == "in-progress")

        for run, expected in ((self.preflight, "in-progress"), (self.finalize, "finalized")):
            if run is not None and self.report_states.get(self.root / "reports" / f"{run}.md") != (run, expected):
                self.error("reports", f"requested run report is not {expected}: {run}")

        where = "scripts/README.md"
        for name, body in self.keyed_sections(self.structures.get(self.root / where, ""), where).items():
            fields = self.fields(body, SCRIPT_FIELDS, where)
            rel = fields.get("路径", "")
            status = self.state(fields.get("状态", ""), where)
            structured = EVIDENCE_MARKER in map(str.strip, body.splitlines())
            self.evidence(status, fields.get("证据", ""), f"{where} / {name}", self.root / where, structured)
            self.environment(fields.get("环境", ""), environments, where)
            path = self.root / rel
            if path.parent != self.root / "scripts" or path.name != name or path not in self.files:
                self.error(where, "script contract must reference its named script in scripts/")
                continue
            scripts[name] = (path.relative_to(self.root).as_posix(), status)

        self.scan_scripts({entry[0] for entry in scripts.values()})
        self.validate_graph(graph)
        self.index(catalog, "功能", ["feature_id", "名称", "检索线索", "档案"], "features", features)
        self.index(catalog, "操作组件", ["组件", "用途", "状态", "文件"], "components", components, 2)
        self.index(catalog, "脚本", ["脚本", "用途", "状态"], "script contracts", scripts, 2)
        draft_paths = {path.relative_to(self.root).as_posix()
                       for path, (_, state) in self.report_states.items() if state == "in-progress"}
        self.index(catalog, "报告", ["日期", "报告"], "reports",
                   {rel: value for rel, value in reports.items() if rel not in draft_paths},
                   optional=self.runs_by_path)
        return len(features), len(components), len(scripts), len(reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("knowledge", type=Path, help="path to docs/testing")
    parser.add_argument("--mode", choices=("project", "package"), default="project",
                        help="validate the complete project (default) or an extracted knowledge package")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--sync-index", action="store_true",
                        help="rebuild the generated case and finalized run catalog after project validation")
    action.add_argument("--preflight", metavar="RUN_ID",
                        help="check an in-progress report body before recording preflight evidence")
    action.add_argument("--finalize-check", metavar="RUN_ID",
                        help="validate the final archived bytes for a specified finalized run")
    args = parser.parse_args()
    if (args.sync_index or args.preflight or args.finalize_check) and args.mode != "project":
        parser.error("this option requires project mode")
    run = args.preflight or args.finalize_check
    if run is not None and not IDENTIFIER.fullmatch(run):
        parser.error("RUN_ID must be lowercase kebab-case")
    try:
        requested = args.knowledge.absolute()
        root = requested.resolve(strict=True)
        is_project_layout = (requested.parent.name, requested.name) == ("docs", "testing")
        if requested.is_symlink() or (is_project_layout
                                      and requested.parent.parent.resolve() not in root.parents):
            print("knowledge directory must not be redirected outside the project", file=sys.stderr)
            return 1
        if not root.is_dir():
            raise NotADirectoryError("expected a directory")
        validator = Validator(root, args.mode, args.preflight, args.finalize_check)
        counts = validator.validate()
    except (OSError, UnicodeError, RuntimeError):
        print("Could not read the knowledge directory or one of its files.", file=sys.stderr)
        return 2
    for where, target in validator.pending_links:
        print(f"{where}: external project reference pending: {target}", file=sys.stderr)
    for where, warning in validator.warnings:
        print(f"{where}: warning: {warning}", file=sys.stderr)
    if validator.errors:
        print("\n".join(validator.errors), file=sys.stderr)
        return 1
    if args.sync_index:
        if validator.index_ends_in_example and not validator.catalog_span:
            print("index.md: close the fenced code block or raw HTML block before appending the catalog", file=sys.stderr)
            return 1
        try:
            validator.sync_index()
        except OSError:
            print("Could not rebuild index.md. Check permissions and concurrent edits.", file=sys.stderr)
            return 2
    mode = "Full project structural validation" if args.mode == "project" else "Package-internal structural validation only"
    if args.preflight:
        print(f"Report preflight passed for {args.preflight}.")
    elif args.finalize_check:
        print(f"Archive structural validation passed for {args.finalize_check}.")
    features, components, scripts, reports = counts
    drafts = sum(state == "in-progress" for _, state in validator.report_states.values())
    print(f"{mode} passed: {features} features, {components} components, {scripts} scripts, {reports} reports ({drafts} in-progress), {len(validator.cases)} cases.")
    if args.mode == "package":
        print(f"Pending external project references: {len(validator.pending_links)}. Full project validation not performed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
