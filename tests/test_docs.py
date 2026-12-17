"""Docs must keep up with the code: every CLI command and every workflow on main is documented."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _commands() -> set[str]:
    src = (ROOT / "outreach" / "cli.py").read_text(encoding="utf-8")
    return set(re.findall(r'sub\.add_parser\("([a-z-]+)"', src))


def test_every_command_is_documented():
    cmds = _commands()
    assert {"search", "send", "criteria-import", "archive-candidates"} <= cmds
    for doc in ("README.md", "README.zh-CN.md", "CLAUDE.md"):
        text = _read(doc)
        missing = sorted(c for c in cmds if c not in text)
        assert not missing, f"{doc} does not mention: {missing}"


def test_every_workflow_is_documented():
    text = _read("docs/WORKFLOW.md")
    files = sorted(p.name for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    missing = [f for f in files if f not in text]
    assert not missing, f"docs/WORKFLOW.md does not list: {missing}"


def test_changelog_has_entries():
    assert re.search(r"^## \d{4}-\d{2}-\d{2}$", _read("CHANGELOG.md"), re.M)
