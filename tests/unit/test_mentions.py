from daemon.ui.mentions import expand_mentions, mention_candidates


def test_file_mention_inlines_content(tmp_path):
    (tmp_path / "a.py").write_text("print('hi')\n")
    expanded, resolved = expand_mentions("fix @a.py please", tmp_path)
    assert resolved == ["a.py"]
    assert "print('hi')" in expanded
    assert '<file path="a.py">' in expanded


def test_dir_mention_lists_entries(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("x=1")
    expanded, resolved = expand_mentions("look at @src/", tmp_path)
    assert resolved == ["src/"] or resolved == ["src"]
    assert "main.py" in expanded


def test_unknown_mention_left_literal(tmp_path):
    expanded, resolved = expand_mentions("mail me @nobody or @missing.py", tmp_path)
    assert resolved == []
    assert expanded == "mail me @nobody or @missing.py"


def test_mention_cannot_escape_workspace(tmp_path):
    outside = tmp_path.parent / "secret.txt"
    outside.write_text("secret")
    expanded, resolved = expand_mentions("read @../secret.txt", tmp_path)
    assert resolved == []
    assert "secret" not in expanded.split("@../secret.txt")[-1]


def test_candidates(tmp_path):
    (tmp_path / "daemon").mkdir()
    (tmp_path / "daemon" / "cli.py").write_text("")
    assert "daemon/cli.py" in mention_candidates(tmp_path, "cli")
