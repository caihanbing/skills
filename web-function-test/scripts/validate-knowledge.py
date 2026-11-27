#!/usr/bin/env python3
"""Read-only structural checks for a project docs/testing directory."""

import argparse
from collections import defaultdict, deque
import os
from pathlib import Path
import re
import sys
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
RUN_MARKER = "<!-- wft-run-report -->"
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

    def index(self, catalog, title, header, folder, ids, status_column=None):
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
        for missing in sorted(expected.keys() - seen):
            self.error(where, f"missing index entry: {missing}")

    def check_links_and_secrets(self, path, body, markdown=True):
        relative = path.relative_to(self.root)
        for match in SECRET.finditer(body):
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

    def validate(self):
        for required in ("index.md", "environments.md"):
            if not (self.root / required).is_file():
                self.error(required, "required file is missing")
        for path in sorted(self.root.rglob("*.md")):
            self.documents[path] = self.read(path)
        for path, body in self.documents.items():
            self.check_links_and_secrets(path, body)
        catalog = self.keyed_sections(self.documents.get(self.root / "index.md", ""), "index.md")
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
                    if path.name != f"{fid}-web.md":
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
                if not declared_runs and (
                    RUN_MARKER in body.splitlines() or RUN_SECTIONS <= {heading for heading, _ in sections(body)}
                ):
                    self.error(rel, "run report is missing run_id")
                for run in declared_runs:
                    if self.unique_id(run, runs, rel):
                        runs.add(run)
                if len(declared_runs) > 1:
                    self.error(rel, "report contains multiple run_id fields")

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
        self.index(catalog, "报告", ["日期", "报告"], "reports", reports)
        return len(features), len(components), len(scripts), len(reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("knowledge", type=Path, help="path to docs/testing")
    parser.add_argument("--mode", choices=("project", "package"), default="project",
                        help="validate the complete project (default) or an extracted knowledge package")
    args = parser.parse_args()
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
    mode = "Full project structural validation" if args.mode == "project" else "Package-internal structural validation only"
    features, components, scripts, reports = counts
    print(f"{mode} passed: {features} features, {components} components, {scripts} scripts, {reports} reports.")
    if args.mode == "package":
        print(f"Pending external project references: {len(validator.pending_links)}. Full project validation not performed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
