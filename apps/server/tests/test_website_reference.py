"""What the website reads from the command line of each version: apps/website/reference.py, which no test of the website
runs with the code of now."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "website" / "reference.py"


def test_the_website_reads_the_tools_an_agent_is_offered():
    spec = importlib.util.spec_from_file_location("website_reference", SCRIPT)
    assert spec and spec.loader
    reference = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reference)
    assert "get_task" in {tool["name"] for tool in reference.tools()}
