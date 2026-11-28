from conftest import cli


def test_preamble_dropped_and_h3_is_content():
    text = "# Title\npreamble\n## A\n### sub\nbody\n## B\nb\n"
    assert cli.split_sections(text) == [("## A", ["### sub", "body"]), ("## B", ["b"])]


def test_no_headings():
    assert cli.split_sections("just text\n") == []


def test_heading_inside_fence_is_content():
    text = "## A\n```md\n## not-heading\n```\nafter\n## B\n"
    assert cli.split_sections(text) == [
        ("## A", ["```md", "## not-heading", "```", "after"]),
        ("## B", []),
    ]
