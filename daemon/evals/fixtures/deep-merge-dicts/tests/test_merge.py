from src.merge import deep_merge


def test_nested_dicts_merge_key_by_key():
    result = deep_merge({"a": {"x": 1, "y": 2}}, {"a": {"y": 3}})
    assert result == {"a": {"x": 1, "y": 3}}


def test_top_level_override():
    assert deep_merge({"a": 1}, {"a": 2}) == {"a": 2}
