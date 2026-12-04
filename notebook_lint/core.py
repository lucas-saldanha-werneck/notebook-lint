"""Lint exported notebooks (the plain-text "source" format) for
production-readiness problems. Standard library only, fully offline."""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, asdict

CELL_SEP = "# COMMAND ----------"
HEADER = "# Databricks notebook source"

RULES = {
    "NB001": ("error", "Hardcoded secret or token"),
    "NB002": ("warning", "collect()/toPandas() with no limit pulls all rows to the driver"),
    "NB003": ("info", "Leftover display()/show() call"),
    "NB004": ("warning", "Hardcoded storage path; pass it as a parameter"),
    "NB005": ("warning", "SELECT * in SQL; name the columns"),
    "NB006": ("warning", "repartition(1)/coalesce(1) forces a single partition"),
    "NB007": ("info", "Python UDF; check for a built-in function first"),
    "NB008": ("warning", "Bare except or silently swallowed exception"),
    "NB009": ("warning", "Wildcard import"),
    "NB010": ("error", "SQL built with an f-string or concatenation (injection risk)"),
    "NB011": ("info", "Notebook has no parameters (no widgets / job arguments)"),
}

SECRET_RES = [
    re.compile(r"\bdapi[0-9a-f]{32}\b"),
    re.compile(r"""(?i)\b(password|passwd|secret|token|api[_-]?key)\s*=\s*["'][^"'\s]{6,}["']"""),
]
PATH_RE = re.compile(r"""["'](dbfs:/|/dbfs/|s3a?://|abfss?://|gs://)[^"']*["']""")
SELECT_STAR_RE = re.compile(r"(?is)\bselect\s+(distinct\s+)?\*\s+from\b")


@dataclass
class Finding:
    rule: str
    severity: str
    line: int
    message: str
    snippet: str = ""


def _add(out, rule, line, snippet=""):
    sev, msg = RULES[rule]
    out.append(Finding(rule, sev, line, msg, snippet.strip()[:100]))


def split_cells(text: str):
    """Yield (first_line_number, [lines]) for each cell."""
    lines = text.splitlines()
    cells, cur, start = [], [], 1
    for i, ln in enumerate(lines, 1):
        if ln.strip() == CELL_SEP:
            cells.append((start, cur))
            cur, start = [], i + 1
        else:
            cur.append(ln)
    cells.append((start, cur))
    return cells


def _magic_kind(lines):
    for ln in lines:
        if ln.strip():
            m = re.match(r"#\s*MAGIC\s+%(\w+)", ln.strip())
            return m.group(1).lower() if m else None
    return None


def _call_name(node):
    f = node.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return ""


def _chain_has_limit(node):
    """True if a call chain like df.limit(5).toPandas() contains limit/take/head."""
    cur = node
    while isinstance(cur, (ast.Call, ast.Attribute)):
        if isinstance(cur, ast.Call):
            if _call_name(cur) in {"limit", "take", "head", "first", "sample"}:
                return True
            cur = cur.func
        else:
            cur = cur.value
    return False


def _is_dynamic_sql(arg):
    if isinstance(arg, ast.JoinedStr):
        return any(isinstance(v, ast.FormattedValue) for v in arg.values)
    if isinstance(arg, ast.BinOp) and isinstance(arg.op, (ast.Add, ast.Mod)):
        return True
    if isinstance(arg, ast.Call) and _call_name(arg) == "format":
        return True
    return False


def _lint_python(src, offset, out):
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        line = offset + getattr(node, "lineno", 1) - 1
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name in {"collect", "toPandas"} and not _chain_has_limit(node):
                _add(out, "NB002", line, name + "()")
            elif name in {"display", "show"}:
                _add(out, "NB003", line, name + "()")
            elif name in {"repartition", "coalesce"} and node.args and \
                    isinstance(node.args[0], ast.Constant) and node.args[0].value == 1:
                _add(out, "NB006", line, name + "(1)")
            elif name == "udf":
                _add(out, "NB007", line, "udf(...)")
            elif name == "sql" and node.args:
                a = node.args[0]
                if _is_dynamic_sql(a):
                    _add(out, "NB010", line, "spark.sql(<dynamic>)")
                elif isinstance(a, ast.Constant) and isinstance(a.value, str) \
                        and SELECT_STAR_RE.search(a.value):
                    _add(out, "NB005", line, a.value)
        elif isinstance(node, ast.ExceptHandler):
            swallowed = len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
            if node.type is None or swallowed:
                _add(out, "NB008", line, "except")
        elif isinstance(node, ast.ImportFrom):
            if any(a.name == "*" for a in node.names):
                _add(out, "NB009", line, f"from {node.module} import *")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in node.decorator_list:
                n = d.func if isinstance(d, ast.Call) else d
                if (isinstance(n, ast.Name) and n.id == "udf") or \
                        (isinstance(n, ast.Attribute) and n.attr == "udf"):
                    _add(out, "NB007", line, "@udf")
    return True


def lint_text(text: str) -> list[Finding]:
    out: list[Finding] = []
    uses_params = bool(re.search(r"dbutils\.widgets\.|getArgument\(|sys\.argv", text))
    for start, lines in split_cells(text):
        kind = _magic_kind(lines)
        if kind == "md":
            continue
        if kind == "sql":
            body = "\n".join(re.sub(r"^\s*#\s*MAGIC ?", "", l) for l in lines)
            m = SELECT_STAR_RE.search(body)
            if m:
                ln = start + body[: m.start()].count("\n")
                _add(out, "NB005", ln, m.group(0))
            continue
        src = "\n".join(lines)
        _lint_python(src, start, out)
        for i, ln in enumerate(lines):
            if ln.lstrip().startswith("#"):
                continue
            if any(r.search(ln) for r in SECRET_RES):
                _add(out, "NB001", start + i, "<redacted>")
            if PATH_RE.search(ln):
                _add(out, "NB004", start + i, ln)
    if not uses_params:
        _add(out, "NB011", 1)
    # one finding per (rule, line)
    seen, uniq = set(), []
    for f in sorted(out, key=lambda f: (f.line, f.rule)):
        if (f.rule, f.line) not in seen:
            seen.add((f.rule, f.line))
            uniq.append(f)
    return uniq


def to_markdown(path: str, findings: list[Finding]) -> str:
    lines = [f"# {path}", ""]
    if not findings:
        return "\n".join(lines + ["No findings."])
    counts = {}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    lines.append(", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    lines += ["", "| Line | Rule | Severity | Message |", "|---|---|---|---|"]
    for f in findings:
        lines.append(f"| {f.line} | {f.rule} | {f.severity} | {f.message} |")
    return "\n".join(lines)


def to_json(path: str, findings: list[Finding]) -> str:
    return json.dumps({"file": path, "findings": [asdict(f) for f in findings]}, indent=2)
