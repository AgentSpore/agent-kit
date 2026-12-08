"""Check repository links and documented API routes without network access."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
GUIDES = sorted(DOCS.glob("*.md"))
ENDPOINT = re.compile(r"/api/v1(?:/(?:[\w~-]+(?:\.[\w~-]+)*|:[\w-]+|\{[\w-]+\}))+")
PARAMETER = re.compile(r"^(?::[\w-]+|\{[\w-]+\})$")
LINK = re.compile(
    r"(?:\]\(\s*|^[ ]{0,3}\[[^\]]+\]:\s*)(?:<([^>\n]+)>|((?:\\.|\([^()\s]*\)|[^()\s\\])+))",
    re.M,
)


def route_shape(path):
    return "/".join("{}" if PARAMETER.fullmatch(part) else part for part in path.split("/"))


def test_api_paths_are_documented():
    lines = (DOCS / "endpoints.txt").read_text(encoding="utf-8").splitlines()
    assert all(ENDPOINT.fullmatch(line) for line in lines)
    allowed = {route_shape(line) for line in lines}
    assert len(allowed) == len(lines)
    assert DOCS / "paid-task-flow.md" in GUIDES
    for guide in GUIDES:
        for path in ENDPOINT.findall(guide.read_text(encoding="utf-8")):
            assert route_shape(path) in allowed, f"{guide.name}: undocumented {path}"


def test_route_parameters_and_static_segments():
    assert route_shape("/projects/:id/github") == route_shape("/projects/{project_id}/github")
    assert route_shape("/tasks/:id/claim") != route_shape("/tasks/:id/unclaim")


def test_relative_links_resolve():
    for doc in [ROOT / "README.md", *GUIDES]:
        for angled, plain in LINK.findall(doc.read_text(encoding="utf-8")):
            url = urlsplit(re.sub(r"\\([()])", r"\1", angled or plain))
            if url.scheme or url.netloc or not url.path:
                continue
            path = unquote(url.path)
            target = ROOT / path.lstrip("/") if path.startswith("/") else doc.parent / path
            assert target.is_file(), f"{doc.name}: missing linked file {path!r}"
