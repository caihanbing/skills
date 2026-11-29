#!/usr/bin/env python3
"""Validate docs/testing and optionally rebuild its generated catalog."""

import argparse
from collections import defaultdict, deque
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit


STATES = set("static inferred observed verified stale deprecated".split())
IDENTIFIER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
FIELD = re.compile(r"^- \*\*([^*\n]+)\*\*:[ \t]*(.*)$", re.M)
LINK = re.compile(r"\]\((<[^>\n]+>|[^)\n]+)\)")
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|(?im:^\s*(?:[\"']?(?:set-)?cookie[\"']?\s*:\s*)[^\r\n]*\b[\w.-]+=[^\s;]+)"
    r"|(?i:\bauthorization[\"']?\s*:\s*[\"']?(?:Bearer|Basic)\s+[A-Za-z0-9+/_.=-]{8,})"
    r"|(?i:\b(?:password|passwd|api[_-]?key|access[_-]?token|client[_-]?secret)[\"']?\s*[:=]\s*[\"'][^\"'\r\n]{8,}[\"'])"
)
ENV_FIELDS = "产品形态 入口与域名 认证方式 角色 部署版本 源码版本 授权范围 证据".split()
COMPONENT_FIELDS = (
    "标识 目的 适用环境 验证基线 所需权限/角色 依赖组件 输入参数 输出 "
    "前置条件检查方式 前置条件不满足时 执行方式 成功验证方式 幂等性 资源隔离与清理 副作用与安全限制 状态 证据"
).split()
SCRIPT_FIELDS = "路径 用途 执行命令 依赖环境 输入 输出 结果判定 超时与重试 副作用 环境 验证基线 状态 证据".split()
ITEM_COLUMNS = ["条目", "状态", "环境", "验证基线与适用条件", "证据"]
LEGACY_RUN_MARKER = "<!-- wft-run-report -->"
RUN_MARKER = "<!-- mft-run-report -->"
CATALOG_START = "<!-- mft-catalog:start -->"
CATALOG_END = "<!-- mft-catalog:end -->"
CASE_MARKER = "<!-- mft-case -->"
CASE_FIELDS = "case_id feature_id 目标 适用条件 角色 前置调用 输入 操作 断言与预期来源 清理 证据".split()
RUN_SECTIONS = {"环境与范围", "用例与逐项断言", "资源台账与清理"}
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
    def __init__(self, root, mode):
        self.root = root
        self.mode = mode
        self.project = root
        if (root.parent.name, root.name) == ("docs", "testing"):
            self.project = root.parent.parent
        self.errors = []
        self.documents = {}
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

    def evidence(self, status, value, where):
        evidence = state_token(value).lower().rstrip("。.!！")
        if status == "verified" and (not evidence or evidence in PLACEHOLDER_EVIDENCE):
            self.error(where, "verified state requires non-placeholder evidence")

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

    def check_links_and_secrets(self, path, body, markdown=True, scan_secrets=True):
        relative = path.relative_to(self.root)
        for match in SECRET.finditer(body) if scan_secrets else ():
            line = body.count("\n", 0, match.start()) + 1
            self.error(f"{relative}:{line}", "possible literal credential")
        if not markdown:
            return
        for match in LINK.finditer(body):
            line = body.count("\n", 0, match.start()) + 1
            where = f"{relative}:{line}"
            link = match[1].strip("<>")
            try:
                parsed = urlsplit(link)
            except ValueError:
                self.error(where, "invalid Markdown link")
                continue
            if parsed.scheme and parsed.scheme != "file":
                continue
            if link.startswith("//"):
                continue
            link_path = unquote(parsed.path)
            local = Path(os.path.normpath(path.parent / link_path)) if link_path else path
            if self.mode == "package" and self.root not in local.parents and local != self.root:
                if Path(link_path).is_absolute() or parsed.scheme == "file":
                    self.error(where, "absolute local link cannot be deferred in package mode")
                else:
                    self.pending_links.append((where, link_path))
                continue
            target = (path.parent / link_path).resolve() if link_path else path
            if self.mode == "package" and self.root not in target.parents and target != self.root:
                self.error(where, "knowledge link escapes package via symlink")
                continue
            if target != self.project and self.project not in target.parents:
                self.error(where, "local link escapes project")
            elif not target.exists():
                self.error(where, "missing local link target")
            elif parsed.fragment and target.suffix == ".md" and target.is_file():
                text = self.documents.get(target)
                if text is None:
                    text = target.read_text(encoding="utf-8")
                headings = re.findall(r"^#{1,6}\s+(.+)$", text, re.M)
                anchors = set()
                for heading in headings:
                    anchor = slug(heading)
                    suffix = 1
                    candidate = anchor
                    while candidate in anchors:
                        candidate = f"{anchor}-{suffix}"
                        suffix += 1
                    anchors.add(candidate)
                if unquote(parsed.fragment) not in anchors:
                    self.error(where, "missing Markdown heading anchor")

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

    def items(self, document, where, environments, owners, required):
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
            self.evidence(status, evidence, where)
            self.environment(env, environments, where)

    def scan_scripts(self, registered):
        directory = self.root / "scripts"
        if directory.is_symlink():
            self.error("scripts", "script directory must be inside the knowledge directory")
            return
        for path in sorted(directory.rglob("*")):
            relative = path.relative_to(self.root).as_posix()
            if not (path.is_symlink() or path.is_file()):
                continue
            script = relative in registered or path.suffix.lower() in SCRIPT_SUFFIXES
            if not script and not path.suffix and not path.is_symlink():
                with path.open("rb") as stream:
                    script = stream.read(2) == b"#!"
            if not script:
                continue
            if relative not in registered:
                self.error(relative, "unregistered script (missing scripts/README.md entry)")
            self.check_links_and_secrets(path, self.read(path), markdown=False)

    def catalog_source(self, body):
        visible = []
        fence = ""
        html_end = ""
        for line in body.splitlines(keepends=True):
            if not fence and not html_end:
                tag = re.match(r"^ {0,3}<(pre|script|style|textarea)(?=[ \t>\n]|$)", line, re.I)
                if tag:
                    html_end = f"</{tag[1].lower()}>"
            if html_end:
                if html_end in line.lower():
                    html_end = ""
                visible.append(re.sub(r"[^\n]", " ", line))
                continue
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})([^\n]*)", line)
            if fence:
                if marker and marker[1].startswith(fence) and not marker[2].strip():
                    fence = ""
            elif marker and (marker[1][0] == "~" or "`" not in marker[2]):
                fence = marker[1]
            else:
                visible.append(line)
                continue
            visible.append(re.sub(r"[^\n]", " ", line))
        self.index_ends_in_example = bool(fence or html_end)
        scan = "".join(visible)
        starts = list(re.finditer(rf"^{re.escape(CATALOG_START)}[ \t]*$", scan, re.M))
        ends = list(re.finditer(rf"^{re.escape(CATALOG_END)}[ \t]*$", scan, re.M))
        if starts or ends:
            if len(starts) != 1 or len(ends) != 1 or starts[0].end() >= ends[0].start():
                self.error("index.md", "invalid managed catalog markers")
            else:
                start, end = starts[0].start(), ends[0].end()
                self.catalog_span = start, end
                # Keep line offsets while skipping links from the derived catalog.
                body = body[:start] + "\n" * body[start:end].count("\n") + body[end:]
        conflicts = re.finditer(r"^(?:<{7}|>{7}|\|{7})[ \t]+", scan, re.M)
        start, end = self.catalog_span or (0, 0)
        if any(not start <= marker.start() < end for marker in conflicts):
            self.error("index.md", "unresolved merge conflict outside the managed catalog")
        return body

    def sync_index(self):
        path = self.root / "index.md"
        lines = [CATALOG_START, "## 用例与运行记录", "", "### 用例", ""]
        for case_id, rel in sorted(self.cases.items(), key=lambda entry: entry[1]):
            lines.append(f"- [{case_id}]({rel})")
        lines.extend(["", "### 运行记录", ""])
        for rel, run_id in sorted(self.runs_by_path.items(), reverse=True):
            lines.append(f"- [{run_id}]({rel})")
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
            first = original.count("\n", 0, start)
            last = original.count("\n", 0, end)
            old_end = source_lines[last]
            line_ending = old_end[len(old_end.rstrip(b"\r\n")):]
            content = b"".join([*source_lines[:first], encoded, line_ending, *source_lines[last + 1:]])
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

    def validate_case(self, path, body, features):
        rel = path.relative_to(self.root).as_posix()
        document = self.keyed_sections(body, rel)
        fields = self.fields(document.get("用例", ""), CASE_FIELDS, rel)
        case_id, feature_id = fields.get("case_id", ""), fields.get("feature_id", "")
        if self.unique_id(case_id, self.cases, rel):
            self.cases[case_id] = rel
        if feature_id not in features:
            self.error(rel, "unknown feature_id")
        if rel != f"cases/{feature_id}/{case_id}.md":
            self.error(rel, "case path disagrees with feature_id and case_id")

    def validate(self):
        for required in ("index.md", "environments.md"):
            if not (self.root / required).is_file():
                self.error(required, "required file is missing")
        for path in sorted(self.root.rglob("*.md")):
            self.documents[path] = self.read(path)
        index_path = self.root / "index.md"
        index_body = self.catalog_source(self.documents.get(index_path, ""))
        for path, body in self.documents.items():
            if path == index_path:
                self.check_links_and_secrets(path, body, markdown=False)
                self.check_links_and_secrets(path, index_body, scan_secrets=False)
            else:
                self.check_links_and_secrets(path, body)
        catalog = self.keyed_sections(index_body, "index.md")
        if not re.search(r"\]\((?:\./)?environments\.md\)", catalog.get("环境", "")):
            self.error("index.md", "environment catalog must link environments.md")
        environments = self.keyed_sections(
            self.documents.get(self.root / "environments.md", ""), "environments.md"
        )
        if not environments:
            self.error("environments.md", "at least one environment is required")
        for env, body in environments.items():
            self.unique_id(env, set(), "environments.md")
            self.fields(body, ENV_FIELDS, "environments.md")

        features, components, scripts, reports = {}, {}, {}, {}
        graph, items, runs = {}, {}, set()
        for path, body in self.documents.items():
            rel = path.relative_to(self.root).as_posix()
            if path.parent == self.root / "features":
                doc = self.keyed_sections(body, rel)
                fields = self.fields(doc.get("元信息", ""), ["feature_id", "功能名", "验证基线"], rel)
                fid = fields.get("feature_id", "")
                if self.unique_id(fid, features, rel):
                    features[fid] = (rel,)
                    if path.name not in (f"{fid}.md", f"{fid}-web.md"):
                        self.error(rel, "feature filename disagrees with feature_id")
                self.items(doc, rel, environments, items, required=True)
            elif path.parent == self.root / "components":
                fields = self.fields(body, COMPONENT_FIELDS, rel)
                cid = fields.get("标识", "")
                status = self.state(fields.get("状态", ""), rel)
                self.evidence(status, fields.get("证据", ""), rel)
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
                self.items(self.keyed_sections(body, rel), rel, environments, items, required=False)
            elif path.parent == self.root / "reports":
                reports[rel] = (rel,)
                declared_runs = [plain(value) for key, value in FIELD.findall(body) if key == "run_id"]
                markers = set(body.splitlines())
                if RUN_MARKER in markers and len(declared_runs) == 1:
                    run = declared_runs[0]
                    if path.stem == run and IDENTIFIER.fullmatch(run):
                        self.runs_by_path[rel] = run
                    else:
                        self.error(rel, "report filename disagrees with run_id")
                if not declared_runs and (
                    markers & {RUN_MARKER, LEGACY_RUN_MARKER}
                    or RUN_SECTIONS <= {heading for heading, _ in sections(body)}
                ):
                    self.error(rel, "run report is missing run_id")
                for run in declared_runs:
                    if self.unique_id(run, runs, rel):
                        runs.add(run)
                if len(declared_runs) > 1:
                    self.error(rel, "report contains multiple run_id fields")

        for path, body in self.documents.items():
            marker = body.split("\n", 1)[0]
            if marker == CASE_MARKER:
                self.validate_case(path, body, features)
            elif marker == RUN_MARKER and path.parent != self.root / "reports":
                self.error(path.relative_to(self.root), "run report must be directly under reports/")

        where = "scripts/README.md"
        for name, body in self.keyed_sections(self.documents.get(self.root / where, ""), where).items():
            fields = self.fields(body, SCRIPT_FIELDS, where)
            rel = fields.get("路径", "")
            status = self.state(fields.get("状态", ""), where)
            self.evidence(status, fields.get("证据", ""), where)
            self.environment(fields.get("环境", ""), environments, where)
            path = self.root / rel
            if path.parent != self.root / "scripts" or path.name != name or not path.is_file():
                self.error(where, "script contract must reference its named script in scripts/")
                continue
            scripts[name] = (path.relative_to(self.root).as_posix(), status)

        self.scan_scripts({entry[0] for entry in scripts.values()})
        self.validate_graph(graph)
        self.index(catalog, "功能", ["feature_id", "名称", "检索线索", "档案"], "features", features)
        self.index(catalog, "操作组件", ["组件", "用途", "状态", "文件"], "components", components, 2)
        self.index(catalog, "脚本", ["脚本", "用途", "状态"], "script contracts", scripts, 2)
        self.index(catalog, "报告", ["日期", "报告"], "reports", reports, optional=self.runs_by_path)
        return len(features), len(components), len(scripts), len(reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("knowledge", type=Path, help="path to docs/testing")
    parser.add_argument("--mode", choices=("project", "package"), default="project",
                        help="validate the complete project (default) or an extracted knowledge package")
    parser.add_argument("--sync-index", action="store_true",
                        help="rebuild the generated case and run catalog after project validation")
    args = parser.parse_args()
    if args.sync_index and args.mode != "project":
        parser.error("--sync-index requires project mode")
    try:
        root = args.knowledge.resolve(strict=True)
        if not root.is_dir():
            raise NotADirectoryError("expected a directory")
        validator = Validator(root, args.mode)
        counts = validator.validate()
    except (OSError, UnicodeError, RuntimeError):
        print("Could not read the knowledge directory or one of its files.", file=sys.stderr)
        return 2
    for where, target in validator.pending_links:
        print(f"{where}: external project reference pending: {target}", file=sys.stderr)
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
    features, components, scripts, reports = counts
    print(f"{mode} passed: {features} features, {components} components, {scripts} scripts, {reports} reports, {len(validator.cases)} cases.")
    if args.mode == "package":
        print(f"Pending external project references: {len(validator.pending_links)}. Full project validation not performed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
