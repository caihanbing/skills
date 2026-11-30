"""Small Markdown subset shared by the knowledge validator's structure scans."""

import re


FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})([^\n]*)")
RAW_HTML = re.compile(r"^ {0,3}<(pre|script|style|textarea)(?=[ \t>\n]|$)", re.I)
INDENTED = re.compile(r"^(?: {4}| {0,3}\t)")


LEGACY_RUN_MARKER = "<!-- wft-run-report -->"
RUN_MARKER = "<!-- mft-run-report -->"
CATALOG_START = "<!-- mft-catalog:start -->"
CATALOG_END = "<!-- mft-catalog:end -->"
CASE_MARKER = "<!-- mft-case -->"
EVIDENCE_MARKER = "<!-- mft-evidence -->"
MARKERS = {LEGACY_RUN_MARKER, RUN_MARKER, CATALOG_START, CATALOG_END, CASE_MARKER, EVIDENCE_MARKER}


def structure(body):
    """Mask examples while retaining line offsets for diagnostics and index updates."""
    visible = []
    fence = html_end = ""
    indented = False
    after_blank = True
    for line in body.splitlines(keepends=True):
        # A UTF-8 BOM is tolerated at the start of a document.
        if not visible:
            line = line.lstrip("\ufeff")
        marker = FENCE.match(line)
        raw_tag = RAW_HTML.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
        elif html_end:
            if html_end in line.lower():
                html_end = ""
        elif marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            indented = False
        elif raw_tag:
            closing = f"</{raw_tag[1].lower()}>"
            html_end = "" if closing in line.lower() else closing
            indented = False
        elif line.lstrip(" ").startswith("<!--") and len(line) - len(line.lstrip(" ")) <= 3 and (
            line.strip() not in MARKERS
        ):
            html_end = "" if "-->" in line else "-->"
            indented = False
        elif INDENTED.match(line) and (after_blank or indented):
            indented = True
        else:
            visible.append(line)
            after_blank = not line.strip()
            if not after_blank:
                indented = False
            continue
        visible.append(re.sub(r"[^\n]", " ", line))
        after_blank = False
    return "".join(visible), bool(fence or html_end)


KEY = r"(?:password|passwd|api[_-]?key|access[_-]?token|client[_-]?secret|token)"
VALUE = r"""(?:"[^"\r\n]*"|'[^'\r\n]*'|\S+?)"""
END_VALUE = r"(?=[\s,;#}\]]|$)"
SECRET_FIELDS = (
    re.compile(rf"""(?i)\b{KEY}["']?\s*[:=][ \t]*(?P<value>{VALUE}){END_VALUE}"""),
    re.compile(rf"""(?i)(?<![\w-])--{KEY}(?:[ \t]+|=)(?P<value>{VALUE}){END_VALUE}"""),
    re.compile(r"""(?i)\bauthorization["']?[ \t]*:[ \t]*["']?(?:Bearer|Basic)[ \t]+(?P<value>[^"'\s,;]+)"""),
    re.compile(r"""(?i)[a-z][a-z0-9+.-]*://[^:/@\s]+:(?P<value>[^/@\s]+)@"""),
)
COOKIE_HEADER = re.compile(r"""(?i)\b(?P<set>set-)?cookie["']?[ \t]*:[ \t]*["']?(?P<body>[^"\r\n']+)""")
COOKIE_PAIR = re.compile(r"(?:^|;)[ \t]*[\w.-]+=([^\s;]+)")
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
REFERENCE = re.compile(
    r"""(?ix)
        \$\{|\$[a-z_]|\$\(|%[a-z_][\w]*%|\{\{|\$env:
        | (?:env|secret|vault|keychain|credential|file):\S+
        | \[(?:redacted|masked|removed)\] | <(?:redacted|masked|removed|secret|password|token)>
        | (?:redacted|masked|removed|placeholder|example|changeme|your[-_](?:password|token|api[-_]key))
        | \*+ | x{4,}
    """
)


def safe_reference(value):
    return not value or bool(REFERENCE.fullmatch(value)) or (
        value.startswith(("$", "{{")) and bool(REFERENCE.match(value))
    )


def credential_offsets(body):
    """Yield locations only. Keep credential values out of diagnostics."""
    yield from (match.start() for match in PRIVATE_KEY.finditer(body))
    for pattern in SECRET_FIELDS:
        for match in pattern.finditer(body):
            value = match["value"].strip("\"'`")
            if safe_reference(value):
                continue
            if pattern in SECRET_FIELDS[:3] and len(value) < 8:
                continue
            yield match.start("value")
    for header in COOKIE_HEADER.finditer(body):
        for pair in COOKIE_PAIR.finditer(header["body"]):
            if not safe_reference(pair[1]):
                yield header.start("body") + pair.start(1)
            if header["set"]:
                break
