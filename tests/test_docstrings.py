"""docstring 参数段解析测试"""

from codeagents.tools.docstrings import parse_param_descriptions


def test_parses_google_style_section():
    doc = """
    读取文件。

    Args:
        path: 文件路径。
        encoding: 文件编码。
    """
    assert parse_param_descriptions(doc) == {"path": "文件路径。", "encoding": "文件编码。"}


def test_parses_type_annotations_in_entry():
    doc = """
    摘要。

    Args:
        count (int): 条目数量。
        name (str | None): 可选名称。
    """
    assert parse_param_descriptions(doc) == {"count": "条目数量。", "name": "可选名称。"}


def test_joins_continuation_lines():
    doc = """
    摘要。

    Args:
        path: 很长的说明，
            换行后应当拼接成一句。
        flag: 另一个参数。
    """
    parsed = parse_param_descriptions(doc)
    assert parsed["path"] == "很长的说明， 换行后应当拼接成一句。"
    assert parsed["flag"] == "另一个参数。"


def test_stops_at_next_section():
    doc = """
    摘要。

    Args:
        path: 文件路径。

    Returns:
        文件内容。
    """
    assert parse_param_descriptions(doc) == {"path": "文件路径。"}


def test_stops_at_dedented_trailing_text():
    doc = """
    摘要。

    Args:
        path: 文件路径。

    这里是不属于参数段的补充说明。
    """
    assert parse_param_descriptions(doc) == {"path": "文件路径。"}


def test_returns_empty_without_section():
    assert parse_param_descriptions("只有一行摘要。") == {}
    assert parse_param_descriptions("") == {}
    assert parse_param_descriptions(None) == {}


def test_drops_entries_without_description():
    doc = """
    摘要。

    Args:
        described: 有说明。
        bare:
        also_bare:
            续行补充的说明。
    """
    parsed = parse_param_descriptions(doc)
    assert parsed["described"] == "有说明。"
    # 续行归到上一条，正文非空所以保留
    assert parsed["also_bare"] == "续行补充的说明。"
    assert "bare" not in parsed


def test_supports_varargs_names():
    doc = """
    摘要。

    Args:
        *args: 位置参数。
        **kwargs: 关键字参数。
    """
    assert parse_param_descriptions(doc) == {"*args": "位置参数。", "**kwargs": "关键字参数。"}


def test_accepts_alternative_section_titles():
    for title in ("Arguments", "Parameters"):
        doc = f"""
        摘要。

        {title}:
            path: 文件路径。
        """
        assert parse_param_descriptions(doc) == {"path": "文件路径。"}
