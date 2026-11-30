#!/usr/bin/env python3
"""Manage project-local development work items and deterministic gates."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import importlib.util
import os
import re
import secrets
import subprocess
import sys
import tempfile
import stat
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract_markdown import MarkdownScanError, index_markers, line_ending, read_markdown, scan_markdown


WORK_ID_RE = re.compile(r"^WORK-(\d{8})-(?:[0-9a-f]{12}|\d{3})$")
WORK_ID_FORMATS = "WORK-YYYYMMDD-<12 lowercase hex digits> or legacy WORK-YYYYMMDD-NNN"
FEATURE_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
METADATA_RE = re.compile(
    r"^<!--[ \t]*(work-id|work-title|work-type|work-status|risk-level|feature-ids|created|updated|code-basis|verification-basis):[ \t]*([^\r\n]*?)[ \t]*-->[ \t]*(?=\r?$)",
    re.MULTILINE,
)
FIELD_RE = re.compile(r"^-[ \t]+\*\*([^\r\n]+?)\*\*：[ \t]*([^\r\n]*)", re.MULTILINE)
TITLE_RE = re.compile(r"^#[ \t]+(?=[^\r\n]*\S)([^\r\n]+)", re.MULTILINE)
SECTION_RE = re.compile(r"^##[ \t]+[^\r\n]*", re.MULTILINE)
RECORD_HEADING_RE = re.compile(r"^###[ \t]+(?:REQ|DEC|RSK|VER|REV)(?![A-Za-z])[^\r\n]*", re.MULTILINE)
RECORD_RE = re.compile(
    r"^###[ \t]+((REQ|DEC|RSK|VER|REV)-([0-9]+))(?=[ \t\r\n]|$)[^\r\n]*"
    r"(?:\r?\n|$).*?(?=^#{2,3}[ \t]|\Z)",
    re.MULTILINE | re.DOTALL,
)
V2_BASIS_RE = re.compile(r"impl-v2 sha256:[0-9a-f]{64}")
GIT_BASIS_RE = re.compile(
    V2_BASIS_RE.pattern + r"|"
    r"HEAD[ \t]+(?:[0-9a-fA-F]{12}|unborn);[ \t]*"
    r"(?:working-tree=(?:clean|dirty)|worktree-digest[ \t]+sha256:[0-9a-fA-F]{64})"
)
NON_GIT_BASES = {"no-git; working-tree=unknown", "no-git; worktree-digest=unknown"}
STATUSES = {
    "intake",
    "clarified",
    "planned",
    "implementing",
    "verifying",
    "handoff-ready",
    "closed",
    "blocked",
    "cancelled",
    "rolled-back",
}
ALLOWED_TRANSITIONS = {
    "intake": {"clarified", "blocked", "cancelled"},
    "clarified": {"planned", "blocked", "cancelled"},
    "planned": {"implementing", "blocked", "cancelled"},
    "implementing": {"verifying", "blocked", "rolled-back", "cancelled"},
    "verifying": {"implementing", "handoff-ready", "blocked", "rolled-back"},
    "handoff-ready": {"implementing", "closed", "blocked", "rolled-back"},
    "blocked": {"clarified", "cancelled"},
    "rolled-back": {"implementing", "cancelled"},
    "cancelled": set(),
    "closed": set(),
}
WORK_TYPES = {"feature", "bugfix", "change"}
RISK_LEVELS = {"low", "medium", "high"}
RISK_RANK = {"low": 1, "medium": 2, "high": 3}
DEC_STATUSES = {"BLOCKER", "OPEN", "RESOLVED", "DEFERRED"}
RSK_STATUSES = {"OPEN", "MITIGATED", "ACCEPTED", "CLOSED"}
REQ_STATUSES = {"OPEN", "IMPLEMENTED", "VERIFIED", "DEFERRED"}
VER_STATUSES = {"OPEN", "PASS", "FAIL", "SKIPPED"}
REV_STATUSES = {"OPEN", "PASS", "FAIL"}
RECORD_SECTIONS = {
    "REQ": ("## 范围与验收", REQ_STATUSES),
    "DEC": ("## 决策", DEC_STATUSES),
    "RSK": ("## 风险", RSK_STATUSES),
    "VER": ("## 验证", VER_STATUSES),
    "REV": ("## 代码审查", REV_STATUSES),
}
REGRESSION_RESULTS = {"pending", "passed", "failed", "not-required"}
HIGH_IMPACTS = {"Database", "MQ", "Security", "Concurrency", "Transaction", "Cross-service"}
MEDIUM_IMPACTS = {"API", "Configuration", "Compatibility", "Deployment"}
IMPACT_DIMENSIONS = (
    "Code",
    "API",
    "Database",
    "Configuration",
    "Cache",
    "MQ",
    "Security",
    "Concurrency",
    "Observability",
    "Deployment",
    "Compatibility",
    "Transaction",
    "Performance",
    "Cross-service",
)
MANAGEMENT_DOC_PREFIXES = ("docs/features/", "docs/work-items/", "docs/superpowers/")
REGRESSION_FIELDS = (
    "是否需要用户回归",
    "需更新、部署或重启的服务",
    "无需操作的服务",
    "操作顺序",
    "前置条件",
    "回归步骤与预期结果",
    "用户回归结果",
)
UNRESOLVED_RE = re.compile(r"待确认|待定|未知|不明确|不清楚|TODO|TBD|unknown|pending confirmation|稍后补充", re.IGNORECASE)
INDEX_START = "<!-- manage-dev-work:index:start -->"
INDEX_END = "<!-- manage-dev-work:index:end -->"


class DevWorkError(Exception):
    pass


@dataclass(frozen=True)
class WorkItem:
    path: Path
    text: str
    scan_text: str
    metadata: dict[str, str]

    @property
    def work_id(self) -> str:
        return self.metadata.get("work-id", "")


def work_directory(repo: Path) -> Path:
    return repo / "docs" / "work-items"


def parse_metadata(text: str) -> dict[str, str]:
    return {match.group(1): match.group(2).strip() for match in METADATA_RE.finditer(text)}


def read_work_item(path: Path) -> WorkItem:
    text = read_markdown(path)
    scan_text = scan_contract(text)
    return WorkItem(path=path, text=text, scan_text=scan_text, metadata=parse_metadata(scan_text))


def scan_contract(text: str) -> str:
    return scan_markdown(text, lambda line: METADATA_RE.fullmatch(line) or line.rstrip(" \t") == "<!-- WORK_ITEM:REPLACE -->")


def ensure_repo(value: str | Path) -> Path:
    repo = Path(value).expanduser().resolve()
    if not repo.is_dir():
        raise DevWorkError(f"repository directory does not exist: {repo}")
    return repo


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as output:
            temporary_name = output.name
            if path.exists():
                os.chmod(temporary_name, stat.S_IMODE(path.stat().st_mode))
            output.write(text)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name:
            Path(temporary_name).unlink(missing_ok=True)


def git_code_basis(repo: Path) -> str:
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)

    if git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        return "no-git; working-tree=unknown"
    head = git("rev-parse", "--short=12", "HEAD")
    sha = head.stdout.strip() if head.returncode == 0 else "unborn"
    dirty = bool(git("status", "--porcelain").stdout.strip())
    return f"HEAD {sha}; working-tree={'dirty' if dirty else 'clean'}"


def implementation_worktree_digest(repo: Path) -> str | None:
    """Hash changed implementation files while excluding management documents."""
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)

    if git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        return None
    status = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain", "-z", "--untracked-files=all"],
        capture_output=True,
        check=False,
    )
    entries: list[bytes] = []
    records = status.stdout.split(b"\0")
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if len(record) < 4:
            continue
        state, raw_path = record[:2], record[3:]
        paths = [raw_path]
        if b"R" in state or b"C" in state:
            if index < len(records):
                paths.append(records[index])
                index += 1
        for path_bytes in paths:
            path = path_bytes.decode("utf-8", "surrogateescape")
            if path.startswith(MANAGEMENT_DOC_PREFIXES):
                continue
            absolute = repo / path
            try:
                content = absolute.read_bytes() if absolute.exists() else b""
            except OSError:
                content = b""
            entries.append(state + b"\0" + path_bytes + b"\0" + hashlib.sha256(content).digest())
    digest = hashlib.sha256()
    for entry in sorted(entries):
        digest.update(entry)
        digest.update(b"\n")
    return digest.hexdigest()


def verification_basis(repo: Path) -> str:
    """Return the canonical implementation snapshot."""
    spec = importlib.util.spec_from_file_location("implementation_snapshot", Path(__file__).with_name("implementation_snapshot.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        return module.snapshot(repo)
    except module.SnapshotError as exc:
        try:
            probe = subprocess.run(["git", "-C", str(repo), "rev-parse", "--is-inside-work-tree"],
                                   capture_output=True, text=True)
        except OSError:
            raise DevWorkError(f"Git snapshot unavailable: {exc}") from exc
        if probe.returncode and "not a git repository" in probe.stderr.lower():
            has_git_marker = any((parent / ".git").exists() or (parent / ".git").is_symlink()
                                 for parent in (repo, *repo.parents))
            if not has_git_marker and not os.environ.get("GIT_DIR"):
                return "no-git; worktree-digest=unknown"
            raise DevWorkError(f"Git snapshot unavailable: invalid Git metadata: {exc}") from exc
        raise DevWorkError(f"Git snapshot unavailable: {exc}") from exc



def has_git_basis(item: WorkItem) -> bool:
    return any(
        GIT_BASIS_RE.fullmatch(item.metadata.get(field, ""))
        for field in ("code-basis", "verification-basis")
    )


def work_item_basis(repo: Path, item: WorkItem) -> str:
    current = verification_basis(repo)
    if current in NON_GIT_BASES and has_git_basis(item):
        raise DevWorkError("Git metadata is missing for a Work Item with a Git basis")
    return current


def template_path() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "work-item-template.md"


def discover_work_items(repo: Path) -> list[WorkItem]:
    directory = work_directory(repo)
    if not directory.exists():
        return []
    return [read_work_item(path) for path in sorted(directory.glob("WORK-*.md"))]


def render_index(items: list[WorkItem], existing: str | None) -> str:
    lines = [INDEX_START, "| Work Item | 标题 | 类型 | 风险 | 状态 | Feature | 更新日期 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for item in sorted(items, key=lambda value: value.work_id):
        meta = item.metadata
        if not WORK_ID_RE.fullmatch(item.work_id) or item.path.name != f"{item.work_id}.md":
            raise DevWorkError(f"invalid work item in index: {item.path.name}")
        def escape(value: str) -> str:
            return html.escape(value.replace("\\", "\\\\").replace("|", "\\|"), quote=True).replace("\n", " ").replace("\r", " ")
        meta = {key: escape(value) for key, value in meta.items()}
        lines.append(
            f"| [`{item.work_id}`]({item.path.name}) | {meta.get('work-title', '待确认')} | "
            f"{meta.get('work-type', '待确认')} | {meta.get('risk-level', '待确认')} | "
            f"{meta.get('work-status', '待确认')} | {meta.get('feature-ids', '') or '—'} | "
            f"{meta.get('updated', '待确认')} |"
        )
    lines.append(INDEX_END)
    block = "\n".join(lines)
    if existing is None:
        return "# 研发 Work Item 索引\n\n" + block + "\n"
    starts, ends = index_markers(existing, INDEX_START, INDEX_END)
    if len(starts) != len(ends) or len(starts) > 1:
        raise DevWorkError("index contains mismatched or duplicate managed-block markers")
    newline = line_ending(existing)
    block = block.replace("\n", newline)
    if starts:
        if ends[0] < starts[0]:
            raise DevWorkError("work-item index has reversed managed markers")
        return existing[:starts[0]] + block + existing[ends[0] + len(INDEX_END):]
    return existing.rstrip() + newline * 2 + block + newline


def sync_index(repo: Path) -> Path:
    directory = work_directory(repo)
    index = directory / "index.md"
    existing = read_markdown(index) if index.exists() else None
    atomic_write(index, render_index(discover_work_items(repo), existing))
    return index


def write_item_and_index(repo: Path, item: WorkItem, text: str, updates: dict[str, str]) -> None:
    """Verify the updated item and restore it if the index write fails."""
    scan = scan_contract(text)
    updated = WorkItem(item.path, text, scan, parse_metadata(scan))
    if updated.metadata != {**item.metadata, **updates}:
        raise DevWorkError("metadata update did not produce the expected values")
    errors = structural_errors(updated)
    if errors:
        raise DevWorkError("invalid updated Work Item: " + "; ".join(errors))
    items = [updated if candidate.path == item.path else candidate for candidate in discover_work_items(repo)]
    index = work_directory(repo) / "index.md"
    existing = read_markdown(index) if index.exists() else None
    rendered = render_index(items, existing)
    atomic_write(item.path, text)
    try:
        atomic_write(index, rendered)
    except Exception:
        atomic_write(item.path, item.text)
        raise


def work_index_errors(repo: Path) -> list[str]:
    index = work_directory(repo) / "index.md"
    if not index.exists():
        return ["work-item index is missing"]
    current = read_markdown(index)
    try:
        expected = render_index(discover_work_items(repo), current)
    except (DevWorkError, MarkdownScanError) as exc:
        return [str(exc)]
    return [] if current == expected else ["work-item index is stale or inconsistent"]


def init_work_item(
    repo: str | Path,
    work_id: str | None,
    title: str,
    work_type: str,
    risk: str,
    feature_ids: tuple[str, ...],
) -> Path:
    root = ensure_repo(repo)
    if work_id:
        match = WORK_ID_RE.fullmatch(work_id)
        if not match:
            raise DevWorkError(f"work ID must use {WORK_ID_FORMATS}")
        try:
            dt.datetime.strptime(match.group(1), "%Y%m%d")
        except ValueError as exc:
            raise DevWorkError("work ID contains invalid date") from exc
    if work_type not in WORK_TYPES:
        raise DevWorkError(f"unsupported work type: {work_type}")
    if risk not in RISK_LEVELS:
        raise DevWorkError(f"unsupported risk level: {risk}")
    normalized_features = tuple(value.strip() for value in feature_ids if value.strip())
    if len(normalized_features) != len(set(normalized_features)):
        raise DevWorkError("feature IDs must be unique")
    if any(not FEATURE_ID_RE.fullmatch(value) for value in normalized_features):
        raise DevWorkError("feature IDs must use lowercase kebab-case")
    if not title.strip():
        raise DevWorkError("title cannot be empty")
    if any(value in title for value in ("\n", "\r", "-->", "|")):
        raise DevWorkError("title cannot contain newlines, '|', or '-->'")
    source = template_path().read_text(encoding="utf-8")
    today = dt.date.today()
    basis = verification_basis(root)
    if basis == "no-git; worktree-digest=unknown":
        basis = "no-git; working-tree=unknown"
    replacements = {
        "{{WORK_TITLE}}": title,
        "{{WORK_ID}}": "",
        "{{WORK_TYPE}}": work_type,
        "{{RISK_LEVEL}}": risk,
        "{{FEATURE_IDS}}": ", ".join(normalized_features),
        "{{TODAY}}": today.isoformat(),
        "{{CODE_BASIS}}": basis,
    }
    directory = work_directory(root)
    directory.mkdir(parents=True, exist_ok=True)
    while True:
        actual_id = work_id or f"WORK-{today:%Y%m%d}-{secrets.token_hex(6)}"
        target = directory / f"{actual_id}.md"
        replacements["{{WORK_ID}}"] = actual_id
        rendered = source
        for placeholder, value in replacements.items():
            rendered = rendered.replace(placeholder, value)
        try:
            output = target.open("x", encoding="utf-8")
        except FileExistsError as exc:
            if work_id:
                raise DevWorkError(f"refusing to overwrite existing work item: {target}") from exc
        else:
            break
    try:
        with output:
            output.write(rendered)
        sync_index(root)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


def section(text: str, heading: str) -> str:
    match = re.search(rf"^{re.escape(heading)}[ \t]*\r?$", text, re.MULTILINE)
    if not match:
        return ""
    next_heading = SECTION_RE.search(text, match.end())
    return text[match.end() : next_heading.start() if next_heading else len(text)]


def records(text: str, prefix: str) -> list[re.Match[str]]:
    return [match for match in RECORD_RE.finditer(text) if match.group(2) == prefix]



def numeric_id_key(digits: str) -> tuple[int, str]:
    number = digits.lstrip("0")
    return len(number), number


def field_value(text: str, field: str) -> str | None:
    return next((match.group(2).strip() for match in FIELD_RE.finditer(text) if match.group(1) == field), None)


def duplicate_fields(text: str) -> list[str]:
    fields = [match.group(1) for match in FIELD_RE.finditer(text)]
    return [f"duplicate field: {field}" for field in sorted(set(fields)) if fields.count(field) > 1]


def has_placeholder(value: str | None) -> bool:
    return not value or "WORK_ITEM:REPLACE" in value or value in {"OPEN", "pending", "待确认"}


def structural_errors(item: WorkItem) -> list[str]:
    errors: list[str] = []
    counts: dict[str, int] = {}
    for match in METADATA_RE.finditer(item.scan_text):
        counts[match.group(1)] = counts.get(match.group(1), 0) + 1
    for key, count in counts.items():
        if count > 1:
            errors.append(f"duplicate metadata: {key}")
    required = ("work-id", "work-title", "work-type", "work-status", "risk-level", "feature-ids", "created", "updated", "code-basis")
    for key in required:
        if key not in item.metadata:
            errors.append(f"missing metadata: {key}")
    title_match = TITLE_RE.search(item.scan_text)
    if title_match:
        following = item.scan_text[title_match.end():].splitlines()
        while following and not following[0].strip():
            following.pop(0)
        observed: list[str] = []
        for line in following:
            match = METADATA_RE.fullmatch(line)
            if not match:
                break
            observed.append(match.group(1))
        expected = required + ("verification-basis",) if "verification-basis" in item.metadata else required
        if tuple(observed) != expected:
            errors.append("metadata block must be contiguous immediately after the title")
    dates: dict[str, dt.date] = {}
    for key in ("created", "updated"):
        value = item.metadata.get(key, "")
        if key not in item.metadata:
            continue
        if not value:
            errors.append(f"{key} cannot be empty")
            continue
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise ValueError("invalid date format")
            parsed = dt.date.fromisoformat(value)
            dates[key] = parsed
            if parsed > dt.date.today():
                errors.append(f"{key} date cannot be in the future: {value}")
        except ValueError:
            errors.append(f"{key} must use YYYY-MM-DD")
    if "created" in dates and "updated" in dates and dates["created"] > dates["updated"]:
        errors.append("created date cannot be later than updated date")
    for field in ("code-basis", "verification-basis"):
        if field not in item.metadata:
            continue
        value = item.metadata[field]
        if (not GIT_BASIS_RE.fullmatch(value) and value not in NON_GIT_BASES
                and not (field == "verification-basis" and value == "pending")):
            errors.append(f"{field} has unsupported syntax or is empty")
    for heading in ("## 用户回归", "## 长期知识提炼", "## 发布与回滚", "## Bug Fix 闭环"):
        errors.extend(duplicate_fields(section(item.scan_text, heading)))
    if not item.metadata.get("work-title", "").strip():
        errors.append("work-title cannot be empty")
    work_id_match = WORK_ID_RE.fullmatch(item.work_id)
    if "work-id" in item.metadata and not work_id_match:
        errors.append(f"work-id must use {WORK_ID_FORMATS}")
    if work_id_match:
        try:
            dt.datetime.strptime(work_id_match.group(1), "%Y%m%d")
        except ValueError:
            errors.append("work-id contains invalid date")
    if item.work_id and item.path.name != f"{item.work_id}.md":
        errors.append(f"filename does not match work-id {item.work_id!r}")
    if not title_match:
        errors.append("missing level-one title")
    elif item.metadata.get("work-title") and title_match.group(1).strip() != item.metadata["work-title"]:
        errors.append("level-one title does not match work-title")
    feature_values = tuple(value.strip() for value in item.metadata.get("feature-ids", "").split(",") if value.strip())
    if len(feature_values) != len(set(feature_values)):
        errors.append("feature IDs must be unique")
    for feature_id in feature_values:
        if not FEATURE_ID_RE.fullmatch(feature_id):
            errors.append(f"invalid feature ID: {feature_id}")
    if item.metadata.get("work-status") not in STATUSES:
        errors.append(f"unsupported work-status: {item.metadata.get('work-status', '')}")
    if item.metadata.get("work-type") not in WORK_TYPES:
        errors.append(f"unsupported work-type: {item.metadata.get('work-type', '')}")
    if item.metadata.get("risk-level") not in RISK_LEVELS:
        errors.append(f"unsupported risk-level: {item.metadata.get('risk-level', '')}")
    required_headings = (
        "## 工作概述", "## 范围与验收", "## 变更影响", "## 决策", "## 风险", "## 实施计划",
        "## 实施记录", "## 验证", "## 代码审查", "## 发布与回滚", "## 用户回归", "## 长期知识提炼", "## Bug Fix 闭环",
    )
    for heading in required_headings:
        count = len(re.findall(rf"^{re.escape(heading)}[ \t]*\r?$", item.scan_text, re.MULTILINE))
        if count == 0:
            errors.append(f"missing heading: {heading}")
        elif count > 1:
            errors.append(f"duplicate heading: {heading}")
    for prefix, (heading, allowed) in RECORD_SECTIONS.items():
        content = section(item.scan_text, heading)
        blocks = {match.start(): match for match in records(content, prefix)}
        seen = set()
        for title in RECORD_HEADING_RE.finditer(content):
            block = blocks.get(title.start())
            if block is None:
                errors.append(f"invalid or misplaced {prefix} record heading: {title.group(0)}")
                continue
            record_id = block.group(1)
            if record_id in seen:
                errors.append(f"duplicate {prefix} ID: {record_id}")
            seen.add(record_id)
            errors.extend(duplicate_fields(block.group(0)))
            status = field_value(block.group(0), "状态")
            if status not in allowed:
                errors.append(f"unsupported {prefix} status in {record_id}: {status or '(empty or missing)'}")
    current_section = None
    record_sections = {heading for heading, _ in RECORD_SECTIONS.values()}
    for match in re.finditer(f"{SECTION_RE.pattern}|{RECORD_HEADING_RE.pattern}", item.scan_text, re.MULTILINE):
        title = match.group(0).rstrip()
        if title.startswith(("## ", "##\t")):
            current_section = title
        elif current_section not in record_sections:
            errors.append(f"misplaced record heading: {title}")
    return errors


def canonical_feature_validation_errors(
    repo: Path, feature_ids: tuple[str, ...], validator: str | Path | None, *, basis: str | None = None
) -> list[str]:
    validator_path = Path(validator).expanduser().resolve() if validator else (
        Path(__file__).resolve().parents[2] / "manage-feature-docs" / "scripts" / "feature_docs.py"
    )
    if not validator_path.exists():
        return [f"canonical Feature Docs validator not found: {validator_path}"]
    current = basis if basis is not None else verification_basis(repo)
    mode = "structural" if current in NON_GIT_BASES else "fresh"
    errors: list[str] = []
    for feature_id in feature_ids:
        result = subprocess.run(
            [sys.executable, str(validator_path), "validate-contract", "--repo", str(repo), "--id", feature_id, "--mode", mode],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            messages = (result.stderr or result.stdout).splitlines()
            errors.extend(
                [f"Feature Doc {feature_id}: {message}" for message in messages]
                or [f"Feature Doc {feature_id} failed canonical validation"]
            )
    return errors


def decision_links(body: str) -> list[str]:
    value = field_value(body, "关联需求")
    return [part.strip() for part in value.split(",")] if value else []


def valid_decision_links(links: list[str], req_ids: set[str]) -> bool:
    return len(links) == len(set(links)) and set(links) <= req_ids


def has_approval_details(decision: str) -> bool:
    for field in ("决定", "证据"):
        value = field_value(decision, field) or ""
        if has_placeholder(value) or re.fullmatch(r"(?:TODO|TBD|待确认|待补充|不适用)(?:[：:].*)?", value, re.IGNORECASE):
            return False
    return True


def deferral_decision_error(req_id: str, reference: str, decision: str | None, req_ids: set[str]) -> str | None:
    if decision is None:
        return f"deferred requirement {req_id} references unknown decision {reference}"
    if field_value(decision, "状态") not in {"RESOLVED", "DEFERRED"}:
        return f"deferred requirement {req_id} decision {reference} must be resolved"
    links = decision_links(decision)
    if links and req_id not in links:
        return f"deferred decision {reference} does not cover {req_id}"
    if not valid_decision_links(links, req_ids):
        return f"deferred decision {reference} has invalid requirement links"
    if not has_approval_details(decision):
        return f"deferred decision {reference} requires approved scope and evidence"
    return None


def inherited_acceptance_error(item: WorkItem, received: re.Match[str], original: str) -> str | None:
    body = received.group(0)
    criteria = field_value(body, "验收标准")
    label = f"receiving requirement {item.work_id}/{received.group(1)}"
    original_criteria = field_value(original, "验收标准")
    if field_value(body, "需求") != field_value(original, "需求"):
        return f"{label} must carry source requirement text"
    if not has_placeholder(criteria) and criteria == original_criteria:
        return None
    reference = field_value(body, "验收变更依据")
    decision = next((
        match.group(0) for match in records(section(item.scan_text, "## 决策"), "DEC")
        if match.group(1) == reference
    ), "")
    related = decision_links(decision)
    req_ids = {match.group(1) for match in records(section(item.scan_text, "## 范围与验收"), "REQ")}
    if (
        not has_placeholder(original_criteria) and not has_placeholder(criteria)
        and field_value(decision, "状态") == "RESOLVED"
        and received.group(1) in related and valid_decision_links(related, req_ids)
        and field_value(decision, "原验收标准") == original_criteria
        and field_value(decision, "批准验收标准") == criteria
        and has_approval_details(decision)
    ):
        return None
    return f"{label} must inherit source acceptance criteria or cite an approved acceptance change"


def receiving_requirement_error(repo: Path, item: WorkItem, received: re.Match[str], source: str) -> str | None:
    work_id, _, req_id = source.partition("/")
    if not WORK_ID_RE.fullmatch(work_id) or not re.fullmatch(r"REQ-[0-9]+", req_id) or work_id == item.work_id:
        return f"invalid source requirement: {source}"
    path = work_directory(repo) / f"{work_id}.md"
    if not path.is_file():
        return f"missing source requirement: {source}"
    original = read_work_item(path)
    if original.work_id != work_id or structural_errors(original):
        return f"invalid source Work Item: {work_id}"
    if original.metadata["work-status"] == "cancelled":
        return f"source Work Item {work_id} is cancelled"
    requirements = {match.group(1): match.group(0) for match in records(section(original.scan_text, "## 范围与验收"), "REQ")}
    body = requirements.get(req_id)
    if body is None:
        return f"missing source requirement: {source}"
    if field_value(body, "状态") != "DEFERRED" or field_value(body, "后续工作") != item.work_id:
        return f"source requirement {source} does not defer to {item.work_id}"
    reference = field_value(body, "延期依据") or ""
    decision = next((
        match.group(0) for match in records(section(original.scan_text, "## 决策"), "DEC")
        if match.group(1) == reference
    ), None)
    return deferral_decision_error(req_id, reference, decision, set(requirements)) or inherited_acceptance_error(item, received, body)


def deferred_work_errors(repo: Path, source: str, original: str, follow_up: str) -> list[str]:
    path = work_directory(repo) / f"{follow_up}.md"
    label = f"deferred requirement {source} follow-up work {follow_up}"
    if not path.exists():
        return [f"deferred requirement {source} references missing follow-up work {follow_up}"]
    item = read_work_item(path)
    if item.work_id != follow_up or structural_errors(item):
        return [f"{label} is not a valid Work Item"]
    status = item.metadata["work-status"]
    if status == "cancelled":
        return [f"{label} is cancelled"]
    matches = [
        match for match in records(section(item.scan_text, "## 范围与验收"), "REQ")
        if field_value(match.group(0), "来源需求") == source
    ]
    if len(matches) != 1:
        return [f"{label} must carry source {source} and its requirement text"]
    match = matches[0]
    error = inherited_acceptance_error(item, match, original)
    if error:
        return [error]
    if status in {"handoff-ready", "closed"}:
        body = match.group(0)
        basis = item.metadata.get("verification-basis", "")
        git_required = has_git_basis(item)
        verifies_git = V2_BASIS_RE.fullmatch(basis) is not None
        verified = any(
            field_value(check.group(0), "关联需求") == match.group(1)
            and field_value(check.group(0), "验收标准") == field_value(body, "验收标准")
            and field_value(check.group(0), "状态") == "PASS"
            and not has_placeholder(field_value(check.group(0), "证据"))
            and (not git_required or (verifies_git and field_value(check.group(0), "证据基线") == basis))
            for check in records(section(item.scan_text, "## 验证"), "VER")
        )
        if (field_value(body, "状态") != "VERIFIED" or not verified or
                any(has_placeholder(field_value(body, field)) for field in ("验收标准", "实现证据", "验证证据"))):
            return [f"{label} lacks completed evidence for the source requirement"]
    return []


def gate_errors(
    item: WorkItem,
    target: str,
    repo: Path | None = None,
    feature_validator: str | Path | None = None,
) -> list[str]:
    errors = structural_errors(item)
    if errors:
        return errors
    decisions = section(item.scan_text, "## 决策")
    impacts = section(item.scan_text, "## 变更影响")
    plan = section(item.scan_text, "## 实施计划")
    verification = section(item.scan_text, "## 验证")
    release = section(item.scan_text, "## 发布与回滚")
    regression = section(item.scan_text, "## 用户回归")
    knowledge = section(item.scan_text, "## 长期知识提炼")
    bugfix = section(item.scan_text, "## Bug Fix 闭环")
    risk = item.metadata.get("risk-level", "")
    requirement_blocks = records(section(item.scan_text, "## 范围与验收"), "REQ")
    verification_blocks = records(verification, "VER")
    risk_blocks = records(section(item.scan_text, "## 风险"), "RSK")
    decision_blocks = records(decisions, "DEC")

    if target in {"clarified", "planned", "implementing", "verifying", "handoff-ready", "closed"}:
        requirement_ids = {match.group(1) for match in requirement_blocks}
        for decision in decision_blocks:
            body = decision.group(0)
            if field_value(body, "状态") == "BLOCKER":
                errors.append("BLOCKER decision remains")
            linked = decision_links(body)
            if not valid_decision_links(linked, requirement_ids):
                errors.append(f"decision {decision.group(1)} has invalid requirement links: {', '.join(linked)}")

    if target in {"planned", "implementing", "verifying", "handoff-ready", "closed"}:
        if not requirement_blocks:
            errors.append("planning requires at least one REQ")
        for match in requirement_blocks:
            title = match.group(0).splitlines()[0]
            for field in ("需求", "验收标准"):
                if has_placeholder(field_value(match.group(0), field)):
                    errors.append(f"{title} requires {field}")
        for dimension in IMPACT_DIMENSIONS:
            matches = re.findall(rf"^\|[ \t]*{re.escape(dimension)}[ \t]*\|[ \t]*([^\r\n]*?)[ \t]*\|[ \t]*\r?$", impacts, re.MULTILINE)
            if len(matches) != 1:
                errors.append(f"impact {dimension} must appear exactly once")
                continue
            value = matches[0]
            if value not in {"affected", "none"}:
                errors.append(f"impact {dimension} must be affected or none")
            elif value == "affected":
                minimum = "high" if dimension in HIGH_IMPACTS else "medium" if dimension in MEDIUM_IMPACTS else "low"
                if RISK_RANK.get(risk, 0) < RISK_RANK[minimum]:
                    errors.append(f"impact {dimension} requires minimum risk {minimum}")
        for match in decision_blocks:
            body = match.group(0)
            if field_value(body, "状态") == "OPEN" and has_placeholder(field_value(body, "确认路径")):
                errors.append(f"open decision lacks confirmation path: {match.group(0).splitlines()[0]}")
        for match in risk_blocks:
            body = match.group(0)
            if field_value(body, "状态") == "OPEN" and has_placeholder(field_value(body, "确认路径")):
                errors.append(f"open risk lacks confirmation path: {match.group(0).splitlines()[0]}")

    if target in {"implementing", "verifying", "handoff-ready", "closed"}:
        checkbox_lines = re.findall(r"^[ \t]*[-+*][ \t]+\[.*$", plan, re.MULTILINE)
        if (not checkbox_lines or any(not re.fullmatch(r"[ \t]*[-+*][ \t]+\[[ xX]\][ \t]+\S.*", line) for line in checkbox_lines)
                or (target != "implementing" and any(re.match(r"[ \t]*[-+*][ \t]+\[ \]", line) for line in checkbox_lines))
                or "WORK_ITEM:REPLACE" in plan):
            errors.append("implementation plan is incomplete")

    if target in {"verifying", "handoff-ready", "closed"}:
        for match in requirement_blocks:
            body = match.group(0)
            if has_placeholder(field_value(body, "实现证据")):
                errors.append(f"requirement {match.group(0).splitlines()[0]} lacks implementation evidence")
            if field_value(body, "状态") not in {"IMPLEMENTED", "VERIFIED", "DEFERRED"}:
                errors.append(f"requirement {match.group(0).splitlines()[0]} is not implemented")

    if target in {"handoff-ready", "closed"}:
        for match in decision_blocks:
            body = match.group(0)
            status = field_value(body, "状态")
            required_fields = {
                "BLOCKER": ("确认路径",),
                "OPEN": ("确认路径",),
                "RESOLVED": ("决定", "原因", "取舍", "证据"),
                "DEFERRED": ("原因", "确认路径"),
            }.get(status, ())
            for field in required_fields:
                if has_placeholder(field_value(body, field)):
                    errors.append(f"decision {match.group(0).splitlines()[0]} requires {field} for status {status}")
        decision_bodies = {match.group(1): match.group(0) for match in decision_blocks}
        recorded_basis = item.metadata.get("verification-basis", "")
        current_basis = work_item_basis(repo, item) if repo is not None else ""
        if current_basis.startswith("impl-v2 "):
            if not V2_BASIS_RE.fullmatch(recorded_basis):
                errors.append("verification basis is missing")
            elif recorded_basis != current_basis:
                errors.append("verification basis does not match current implementation")
        for match in verification_blocks:
            linked = field_value(match.group(0), "关联需求")
            if not linked or linked not in requirement_ids:
                errors.append(f"verification references unknown requirement {linked}")
            status = field_value(match.group(0), "状态")
            if status == "PASS" and current_basis.startswith("impl-v2 ") and field_value(match.group(0), "证据基线") != recorded_basis:
                errors.append("PASS verification evidence basis does not match verification basis")
            if status in {"PASS", "FAIL", "SKIPPED"} and has_placeholder(field_value(match.group(0), "证据")):
                errors.append(f"verification {match.group(0).splitlines()[0]} requires evidence for status {status}")
        for match in requirement_blocks:
            body = match.group(0)
            req_id = match.group(1)
            status = field_value(body, "状态")
            if status not in {"VERIFIED", "DEFERRED"}:
                errors.append(f"requirement {match.group(0).splitlines()[0]} lacks verification")
            if has_placeholder(field_value(body, "验证证据")):
                errors.append(f"requirement {match.group(0).splitlines()[0]} lacks verification evidence")
            source = field_value(body, "来源需求")
            if source and repo is not None:
                error = receiving_requirement_error(repo, item, match, source)
                if error:
                    errors.append(error)
            if status == "VERIFIED" and not any(
                field_value(block.group(0), "关联需求") == req_id
                and field_value(block.group(0), "状态") == "PASS"
                and (not source or field_value(block.group(0), "验收标准") == field_value(body, "验收标准"))
                for block in verification_blocks
            ):
                suffix = " covering its acceptance criteria" if source else ""
                errors.append(f"requirement {req_id} requires a PASS VER{suffix}")
            if status == "DEFERRED":
                basis = field_value(body, "延期依据") or ""
                follow_up = field_value(body, "后续工作") or ""
                if not re.fullmatch(r"DEC-[0-9]+", basis) or not WORK_ID_RE.fullmatch(follow_up):
                    errors.append(f"deferred requirement {req_id} needs DEC approval and follow-up WORK")
                else:
                    error = deferral_decision_error(req_id, basis, decision_bodies.get(basis), requirement_ids)
                    if error:
                        errors.append(error)
                    if follow_up == item.work_id:
                        errors.append(f"deferred requirement {req_id} cannot follow up with itself")
                    elif repo is not None:
                        errors.extend(deferred_work_errors(
                            repo, f"{item.work_id}/{req_id}", body, follow_up
                        ))
        if "WORK_ITEM:REPLACE" in verification:
            errors.append("verification evidence is incomplete")
        for match in verification_blocks:
            status = field_value(match.group(0), "状态")
            if status != "PASS":
                errors.append(f"verification {match.group(0).splitlines()[0]} must PASS")
        review_blocks = records(section(item.scan_text, "## 代码审查"), "REV")
        for match in review_blocks:
            status = field_value(match.group(0), "状态")
            if status == "PASS" and current_basis.startswith("impl-v2 ") and field_value(match.group(0), "证据基线") != recorded_basis:
                errors.append("PASS review evidence basis does not match verification basis")
            if status in {"PASS", "FAIL"}:
                for field in ("范围", "证据"):
                    if has_placeholder(field_value(match.group(0), field)):
                        errors.append(f"review {match.group(0).splitlines()[0]} requires {field} for status {status}")
        if risk in {"medium", "high"} and review_blocks:
            latest_review = max(review_blocks, key=lambda match: numeric_id_key(match.group(3)))
            if field_value(latest_review.group(0), "状态") != "PASS":
                errors.append("latest review must pass for medium or high risk")
        elif risk in {"medium", "high"}:
            errors.append("review must pass for medium or high risk")
        if risk == "high":
            if has_placeholder(field_value(release, "发布策略")):
                errors.append("release strategy is required for high risk")
            if has_placeholder(field_value(release, "回滚策略")):
                errors.append("rollback strategy is required for high risk")
        for match in risk_blocks:
            body = match.group(0)
            if field_value(body, "状态") == "OPEN":
                errors.append(f"open risk remains: {match.group(0).splitlines()[0]}")
            status = field_value(body, "状态")
            required_fields = {
                "MITIGATED": ("概率", "影响", "缓解措施", "验证"),
                "ACCEPTED": ("影响", "确认路径", "验证"),
                "CLOSED": ("缓解措施", "验证"),
            }.get(status, ())
            for field in required_fields:
                if has_placeholder(field_value(body, field)):
                    errors.append(f"{match.group(0).splitlines()[0]} requires {field} for status {status}")
        for field in REGRESSION_FIELDS[:-1]:
            if has_placeholder(field_value(regression, field)):
                errors.append(f"user regression handoff lacks {field}")
        if UNRESOLVED_RE.search(regression):
            errors.append("user regression handoff contains unresolved language")
        needed = field_value(regression, "是否需要用户回归")
        result = field_value(regression, "用户回归结果")
        if needed not in {"是", "否"}:
            errors.append("user regression decision must be 是 or 否")
        if result not in REGRESSION_RESULTS:
            errors.append("user regression result must be pending, passed, failed, or not-required")
        elif (needed == "是" and result == "not-required") or (needed == "否" and result in {"passed", "failed"}):
            errors.append("user regression result conflicts with the handoff decision")
        if item.metadata.get("work-type") == "bugfix":
            for field in ("症状", "复现", "根因", "失败机制", "修复", "回归保护"):
                if has_placeholder(field_value(bugfix, field)) or (field_value(bugfix, field) or "").startswith("不适用"):
                    errors.append(f"bugfix requires {field}")

    if target == "closed":
        needed = field_value(regression, "是否需要用户回归")
        result = field_value(regression, "用户回归结果")
        if needed == "是" and result != "passed":
            errors.append("user regression must pass before close")
        if needed == "否" and result != "not-required":
            errors.append("no-regression work must record result not-required")
        if has_placeholder(field_value(knowledge, "Feature Docs")):
            errors.append("closure requires Feature Docs evidence")
        if has_placeholder(field_value(knowledge, "提炼结果")):
            errors.append("closure requires 提炼结果")
        if repo is not None:
            feature_ids = tuple(value.strip() for value in item.metadata.get("feature-ids", "").split(",") if value.strip())
            documented_features = tuple(value.strip() for value in (field_value(knowledge, "Feature Docs") or "").split(",") if value.strip())
            if feature_ids and documented_features != feature_ids:
                errors.append("Feature Docs evidence must list feature-ids in the same order")
            if feature_ids:
                errors.extend(canonical_feature_validation_errors(repo, feature_ids, feature_validator, basis=current_basis))
    return errors


def find_work_item(repo: Path, work_id: str) -> WorkItem:
    if not WORK_ID_RE.fullmatch(work_id):
        raise DevWorkError(f"work ID must use {WORK_ID_FORMATS}")
    path = work_directory(repo) / f"{work_id}.md"
    if path.exists():
        return read_work_item(path)
    matches = [item for item in discover_work_items(repo) if item.work_id == work_id]
    if len(matches) == 1:
        return matches[0]
    raise DevWorkError(f"work item not found: {work_id}")


def update_metadata(text: str, updates: dict[str, str]) -> str:
    matches = [match for match in METADATA_RE.finditer(scan_contract(text)) if match.group(1) in updates]
    if sorted(match.group(1) for match in matches) != sorted(updates):
        raise DevWorkError("each updated metadata field must occur exactly once")
    for match in reversed(matches):
        text = text[:match.start(2)] + updates[match.group(1)] + text[match.end(2):]
    return text


def reset_fields(text: str, replacements: dict[tuple[str, str], str], empty_baseline: bool = False) -> str:
    scan = scan_contract(text)
    for match in reversed(list(FIELD_RE.finditer(scan))):
        field, raw_value = match.groups()
        replacement = replacements.get((field, raw_value.strip()))
        if empty_baseline and field == "证据基线":
            replacement = "pending"
        if replacement is not None:
            start = match.start(2)
            end = start + len(raw_value.rstrip())
            if not raw_value.strip():
                start = scan.index("：", match.end(1), start) + 1
                text = text[:start] + replacement + text[start:]
            elif text[start:end] == scan[start:end]:
                text = text[:start] + replacement + text[end:]
            else:
                # Replace visible words and leave embedded comment bytes in place.
                words = list(re.finditer(r"\S+", raw_value))
                for word in reversed(words):
                    value = replacement if word is words[0] else ""
                    text = text[:start + word.start()] + value + text[start + word.end():]
    return text


def invalidate_evidence(text: str) -> str:
    records = list(RECORD_RE.finditer(scan_contract(text)))
    for record in reversed(records):
        if record.group(2) in {"VER", "REV"}:
            block = reset_fields(text[record.start():record.end()], {("状态", "PASS"): "OPEN"}, empty_baseline=True)
            text = text[:record.start()] + block + text[record.end():]
    scan = scan_contract(text)
    regression = re.search(r"^## 用户回归[ \t]*(?=\r?$)", scan, re.MULTILINE)
    if regression:
        following = SECTION_RE.search(scan, regression.end())
        end = following.start() if following else len(scan)
        block = reset_fields(text[regression.start():end], {
            ("用户回归结果", "passed"): "pending",
            ("用户回归结果", "failed"): "pending",
            ("用户回归结果", "not-required"): "pending",
        })
        text = text[:regression.start()] + block + text[end:]
    return text


def migrate_work_item(repo: Path, work_id: str) -> None:
    item = find_work_item(repo, work_id)
    errors = structural_errors(item)
    if errors:
        raise DevWorkError("invalid Work Item: " + "; ".join(errors))
    if item.metadata.get("work-status") != "implementing":
        raise DevWorkError("migration requires implementing status")
    work_item_basis(repo, item)
    text = item.text
    prior = item.metadata.get("verification-basis")
    updates = {}
    if prior is None:
        code_basis = next(match for match in METADATA_RE.finditer(item.scan_text) if match.group(1) == "code-basis")
        pos = code_basis.end()
        newline = "\r\n" if text.startswith("\r\n", pos) else "\n"
        text = text[:pos] + newline + "<!-- verification-basis: pending -->" + text[pos:]
        updates["verification-basis"] = "pending"
    newline = "\r\n" if "\r\n" in text else "\n"
    for match in reversed(list(RECORD_RE.finditer(scan_contract(text)))):
        if match.group(2) in {"VER", "REV"} and field_value(match.group(0), "证据基线") is None:
            pos = match.end()
            prefix = "" if pos == 0 or text[pos - 1] in "\r\n" else newline
            text = text[:pos] + prefix + "- **证据基线**：pending" + newline + text[pos:]
    if text != item.text or not GIT_BASIS_RE.fullmatch(prior or ""):
        text = invalidate_evidence(text)
        if prior in NON_GIT_BASES:
            updates["verification-basis"] = "pending"
            text = update_metadata(text, updates)
    if text != item.text:
        write_item_and_index(repo, item, text, updates)


def transition_work_item(
    repo: str | Path, work_id: str, target: str, feature_validator: str | Path | None = None
) -> list[str]:
    root = ensure_repo(repo)
    if target not in STATUSES:
        return [f"unsupported target status: {target}"]
    item = find_work_item(root, work_id)
    current = item.metadata.get("work-status", "")
    errors = []
    if target not in ALLOWED_TRANSITIONS.get(current, set()):
        errors.append(f"invalid transition: {current} -> {target}")
    errors.extend(gate_errors(item, target, root, feature_validator))
    if errors:
        return errors
    text = item.text
    updates = {"work-status": target, "updated": dt.date.today().isoformat()}
    if target == "verifying":
        if "verification-basis" not in item.metadata:
            return ["legacy work item requires migration before verification"]
        updates["verification-basis"] = work_item_basis(root, item)
        # Re-entry can follow a requirements-only change with the same snapshot.
        if item.metadata["verification-basis"] != "pending":
            text = invalidate_evidence(text)
    text = update_metadata(text, updates)
    write_item_and_index(root, item, text, updates)
    return []


def validate_work_item(
    repo: str | Path, work_id: str, gate: str | None = None, feature_validator: str | Path | None = None
) -> list[str]:
    root = ensure_repo(repo)
    item = find_work_item(root, work_id)
    errors = gate_errors(item, gate, root, feature_validator) if gate else structural_errors(item)
    if not errors and gate == "verifying":
        if "verification-basis" not in item.metadata:
            return ["legacy work item requires migration before verification"]
        work_item_basis(root, item)
    if not gate:
        errors.extend(work_index_errors(root))
    return errors


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser(description="Create and gate project-local development work items.")
    sub = value.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--repo", required=True)
    init.add_argument("--id")
    init.add_argument("--title", required=True)
    init.add_argument("--type", dest="work_type", required=True, choices=sorted(WORK_TYPES))
    init.add_argument("--risk", required=True, choices=sorted(RISK_LEVELS))
    init.add_argument("--features", nargs="*", default=[])
    status = sub.add_parser("status")
    status.add_argument("--repo", required=True)
    status.add_argument("--id", required=True)
    validate = sub.add_parser("validate")
    validate.add_argument("--repo", required=True)
    validate.add_argument("--id", required=True)
    validate.add_argument("--gate", choices=sorted(STATUSES))
    validate.add_argument("--feature-validator", help="path to manage-feature-docs/scripts/feature_docs.py")
    transition = sub.add_parser("transition")
    transition.add_argument("--repo", required=True)
    transition.add_argument("--id", required=True)
    transition.add_argument("--to", required=True, choices=sorted(STATUSES))
    transition.add_argument("--feature-validator", help="path to manage-feature-docs/scripts/feature_docs.py")
    snap = sub.add_parser("snapshot")
    snap.add_argument("--repo", required=True)
    sync = sub.add_parser("sync-index")
    sync.add_argument("--repo", required=True)
    migrate = sub.add_parser("migrate")
    migrate.add_argument("--repo", required=True)
    migrate.add_argument("--id", required=True)
    close = sub.add_parser("close")
    close.add_argument("--repo", required=True)
    close.add_argument("--id", required=True)
    close.add_argument("--feature-validator", help="path to manage-feature-docs/scripts/feature_docs.py")
    return value


def main() -> int:
    args = parser().parse_args()
    try:
        if args.command == "init":
            path = init_work_item(args.repo, args.id, args.title, args.work_type, args.risk, tuple(args.features))
            print(path)
            return 0
        root = ensure_repo(args.repo)
        if args.command == "snapshot":
            print(verification_basis(root))
            return 0
        if args.command == "sync-index":
            print(sync_index(root))
            return 0
        if args.command == "migrate":
            migrate_work_item(root, args.id)
            print("OK")
            return 0
        if args.command == "status":
            item = find_work_item(root, args.id)
            print(f"{item.work_id}\t{item.metadata.get('work-status')}\t{item.metadata.get('risk-level')}\t{item.metadata.get('work-title')}")
            return 0
        target = "closed" if args.command == "close" else getattr(args, "to", None)
        errors = (
            transition_work_item(root, args.id, target, getattr(args, "feature_validator", None))
            if target
            else validate_work_item(root, args.id, args.gate, args.feature_validator)
        )
        if errors:
            for error in errors:
                print(f"ERROR\t{error}", file=sys.stderr)
            return 1
        print("OK")
        return 0
    except (DevWorkError, MarkdownScanError, OSError) as error:
        print(f"ERROR\t{error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
