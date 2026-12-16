"""Guard the GitHub Actions workflows: every file must parse, and every
`python -m outreach ...` command in them must be accepted by the CLI parser.
A bad indent or a misplaced flag (e.g. `outreach search -v`) fails here
instead of on the daily scheduled run."""
import re
import shlex
from pathlib import Path

import pytest
import yaml

from outreach.cli import build_parser

WORKFLOWS = sorted((Path(__file__).parent.parent / ".github" / "workflows").glob("*.yml"))
CMD = re.compile(r"python -m outreach((?:[ \t]+[^\s;&|`]+)*)")


def _commands():
    for wf in WORKFLOWS:
        for job in (yaml.safe_load(wf.read_text()).get("jobs") or {}).values():
            for step in job.get("steps") or []:
                for m in CMD.finditer(step.get("run") or ""):
                    args = m.group(1).strip()
                    if "$" not in args:  # skip commands built from inputs at run time
                        yield pytest.param(args, id=f"{wf.name}: outreach {args}")


@pytest.mark.parametrize("wf", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_parses(wf):
    data = yaml.safe_load(wf.read_text())
    assert isinstance(data, dict) and data.get("jobs"), f"{wf.name} has no jobs"


@pytest.mark.parametrize("args", list(_commands()))
def test_workflow_command_is_valid(args):
    argv = shlex.split(args)
    parsed = build_parser().parse_args(argv)
    assert parsed.cmd


def test_misplaced_verbose_flag_is_caught():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["search", "-v"])
