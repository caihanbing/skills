"""Offset-preserving scan for the Markdown contracts used by both skills."""

import re


class MarkdownScanError(ValueError):
    """Malformed Markdown prevents a trustworthy contract scan."""


FENCE = re.compile(r"^[ \t]{0,3}(\x60{3,}|~{3,})")
FENCE_CLOSE = re.compile(r"^[ \t]{0,3}(\x60{3,}|~{3,})[ \t]*$")
TOKEN = re.compile(r"<!--|-->|\x60+")


def read_markdown(path):
    with path.open(encoding="utf-8", newline="") as source:
        return source.read()


def escaped(line, position):
    start = position
    while start and line[start - 1] == "\\":
        start -= 1
    return (position - start) % 2 == 1


def scan_markdown(text, keep_comment=lambda line: False, *, require_closed_fence=False):
    """Blank fenced examples and ordinary comments without changing offsets."""
    visible = []
    fence = ""
    depth = 0
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        newline = line[len(body):]
        if fence:
            closing = FENCE_CLOSE.match(body)
            if closing and closing[1].startswith(fence):
                fence = ""
            visible.append(" " * len(body) + newline)
            continue
        if not depth:
            opening = FENCE.match(body)
            if opening:
                fence = opening[1]
                visible.append(" " * len(body) + newline)
                continue
            if body.count("<!--") == body.count("-->") == 1 and keep_comment(body):
                visible.append(line)
                continue

        masked = list(body)
        start = 0 if depth else None
        position = 0
        while True:
            token = TOKEN.search(body, position)
            if token is None:
                break
            marker = token[0]
            position = token.end()
            if not depth and escaped(body, token.start()):
                continue
            if marker == "<!--":
                if not depth:
                    start = token.start()
                depth += 1
            elif marker == "-->" and depth:
                depth -= 1
                if not depth:
                    masked[start:position] = " " * (position - start)
                    start = None
            elif marker.startswith(chr(96)) and not depth:
                closer = re.compile(r"(?<!\x60)" + marker + r"(?!\x60)").search(body, position)
                if closer:
                    position = closer.end()
        if depth:
            masked[start:] = " " * (len(body) - start)
        visible.append("".join(masked) + newline)
    if depth:
        raise MarkdownScanError("unclosed HTML comment")
    if fence and require_closed_fence:
        raise MarkdownScanError("unclosed fenced block in index")
    return "".join(visible)


def index_markers(text, opening, closing):
    """Locate live index markers so examples cannot become write targets."""
    markers = {opening, closing}
    scan = scan_markdown(text, lambda line: line.rstrip(" \t") in markers, require_closed_fence=True)
    return tuple(
        [match.start() for match in re.finditer(rf"^{re.escape(marker)}(?=[ \t]*\r?$)", scan, re.MULTILINE)]
        for marker in (opening, closing)
    )


def line_ending(text):
    first = text.find("\n")
    return "\r\n" if first > 0 and text[first - 1] == "\r" else "\n"
