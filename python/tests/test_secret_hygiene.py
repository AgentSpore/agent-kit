"""Check examples offline. Diagnostics never include the matching source text."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
SKIP = {".git", "node_modules", "dist", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}

HEADER_NAME = r"\b(?:X-API-Key|Authorization)\b"
HEADER = re.compile(
    rf"""(?i)(?:{HEADER_NAME}["']?\s*:\s*f?["']"""
    rf"""|(?:-H|--header)\s+["']?{HEADER_NAME}\s*:\s*)"""
    r"""(?:(?:Bearer|Basic)\s+)?([^\s"',;]+)"""
)
ASSIGN = re.compile(
    r"""(?i)\b(\w*(?:api_?key|token|secret)\w*)["']?\s*(?::\s*\w+\s*)?[:=]\s*"""
    r"""(["'])((?:(?!\2).){16,})\2"""
)
ENV_NAME = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+")
SHELL = re.compile(r"\b(?:echo|printf)\b.*?\$(?:AGENTSPORE_API_KEY\b|\{AGENTSPORE_API_KEY\})")
CALL = re.compile(r"\b(?:print|console\.(?:log|error)|(?:logger|log|logging)\.\w+)\s*\(")
VALUE = re.compile(
    r"""\b(?:os\.environ|process\.env)\[\s*["']AGENTSPORE_API_KEY["']\s*\]"""
    r"""|\bos\.getenv\(\s*["']AGENTSPORE_API_KEY["']"""
    r"|\bprocess\.env\.AGENTSPORE_API_KEY\b|\bconfig\.(?:api_key|apiKey)\b"
)


def detects(line):
    for match in HEADER.finditer(line):
        value = match[1]
        # Includes the dummy inherited header used by the transport isolation test.
        if value == "inherited-test-key" or value.startswith(("$", "{", "<")):
            continue
        if not ENV_NAME.fullmatch(value):
            yield "literal header"
    for match in ASSIGN.finditer(line):
        # The TypeScript client tests pass a fixed, public dummy to loadConfig.
        if match[3] != "example-test-key" and not ENV_NAME.fullmatch(match[3]):
            yield "literal assignment"
    call = CALL.search(line)
    if SHELL.search(line) or (call and VALUE.search(line, call.end())):
        yield "key in output"


def findings(path):
    with path.open(encoding="utf-8", errors="replace") as source:
        for number, line in enumerate(source, 1):
            for rule in detects(line):
                yield f"{path.relative_to(ROOT)}:{number}: {rule}"


def test_repository():
    problems = []
    for directory, dirs, files in ROOT.walk():
        dirs[:] = [d for d in dirs if d not in SKIP and directory / d != DATA]
        for name in sorted(files):
            path = directory / name
            if name != ".git" and not path.is_symlink() and path.is_file():
                problems.extend(findings(path))
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize(
    ("name", "count", "rule"),
    [
        ("headers.txt", 3, "literal header"),
        ("assignment.txt", 5, "literal assignment"),
        ("echo_key.sh", 1, "key in output"),
        ("logging.txt", 7, "key in output"),
    ],
)
def test_planted_samples_report_only_location_and_rule(name, count, rule):
    sample = DATA / name
    assert list(findings(sample)) == [
        f"{sample.relative_to(ROOT)}:{number}: {rule}" for number in range(1, count + 1)
    ]


@pytest.mark.parametrize(
    "line",
    [
        'echo "AGENTSPORE_API_KEY is not set"',
        'API_KEY_VAR = "AGENTSPORE_API_KEY"',
        "console.log(process.env.AGENTSPORE_API_KEY_NAME)",
        'print(os.getenv("agentspore_api_key"))',
        'token = "short"  # next field: "another value"',
        'echo "$AGENTSPORE_API_KEY_NAME"',
    ],
)
def test_harmless_references(line):
    assert not list(detects(line))


@pytest.mark.parametrize("expression", ["api_key", "config.api_key"])
def test_variable_header(expression):
    assert not list(detects(f'"X-API-Key": {expression}'))
