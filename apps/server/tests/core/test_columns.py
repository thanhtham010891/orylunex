from orylunex.core.text import in_columns


def test_each_column_is_as_wide_as_its_longest_cell():
    rows = [("Web app", "running", "http://a"), ("MCP server", "not installed", "")]
    assert in_columns(rows) == "Web app     running        http://a\nMCP server  not installed"
