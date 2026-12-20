import ast
import io
import json
import re
import tokenize
import tomllib
from pathlib import Path

from ..library.data import Invalid, require

QUOTES = {
    "'": re.compile(r"'(?:\\.|[^'\\])*'"),
    '"': re.compile(r'"(?:\\.|[^"\\])*"'),
}
RAW = re.compile(r'(?:b|c)?r(#{0,255})"')
ATOM = re.compile(r"'(?:\\(?:[^\n]|x[\da-fA-F]{2}|u\{[\da-fA-F_]+\})|[^\\'\n])'")


def python_source(text):
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        require(token.type != tokenize.COMMENT, f"Line {token.start[0]} contains a comment")
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, (ast.Constant, ast.JoinedStr)):
            if isinstance(node.value, ast.JoinedStr) or isinstance(node.value.value, (str, bytes)):
                raise Invalid(f"Line {node.lineno} contains a standalone string")


def native(text, proof):
    pos = 0
    markers = ("--", "/-", "{-") if proof else ("//", "/*")
    while pos < len(text):
        if text.startswith(markers, pos):
            raise Invalid(f"Line {text.count(chr(10), 0, pos) + 1} contains a comment")
        if not proof and (prefix := RAW.match(text, pos)):
            end = '"' + prefix[1]
            close = text.find(end, prefix.end())
            require(close != -1, "Unterminated raw string")
            pos = close + len(end)
        elif text[pos] == '"':
            token = QUOTES['"'].match(text, pos)
            require(token, "Unterminated string")
            pos = token.end()
        elif text[pos] == "'" and (token := ATOM.match(text, pos)):
            pos = token.end()
        else:
            pos += 1


def directive(text, shell):
    for line, value in enumerate(text.splitlines(), 1):
        if shell and line == 1 and value == "#!/usr/bin/env bash":
            continue
        pos = 0
        while pos < len(value):
            if value[pos] == "#":
                raise Invalid(f"Line {line} contains a comment")
            if value[pos] in QUOTES and (token := QUOTES[value[pos]].match(value, pos)):
                pos = token.end()
            else:
                pos += 1


def check_source(path, body):
    p = Path(path)
    suffix = p.suffix
    text = body.decode("utf-8")
    require("\0" not in text and "\r" not in text, "Use UTF-8 text with LF endings")
    require(
        not any("\u202a" <= ch <= "\u202e" or "\u2066" <= ch <= "\u2069" for ch in text),
        "Bidirectional overrides are not source syntax",
    )
    if suffix == ".md":
        require("<!--" not in text, "No hidden comments")
        return
    if suffix == ".json":
        json.loads(text)
        return
    if suffix in {".py", ".rs", ".rt", ".antt", ".lean", ".sh", ".c", ".h"}:
        require(len(text.splitlines()) <= 300, "Split source exceeding 300 lines")
    if suffix in (".py", ".bazel", ".bzl"):
        python_source(text)
    elif suffix in (".rt", ".rs", ".lean", ".antt", ".c", ".h"):
        native(text, suffix in (".lean", ".antt"))
    elif suffix in {".sh", ".toml", ".yml", ".yaml", ".in"} or p.name in {
        ".gitignore",
        "Makefile",
        "lean-toolchain",
        ".bazelversion",
        ".bazelrc",
        "CODEOWNERS",
    }:
        directive(text, suffix == ".sh")
        if suffix == ".toml":
            tomllib.loads(text)
    else:
        raise Invalid(f"Unsupported source format {suffix!r}")
