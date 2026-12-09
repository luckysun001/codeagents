"""内置工具参数说明测试

守住一条底线：19 个内置工具的参数不许退化成 ``Parameter: <name>`` 占位文本。
占位文本会让模型和外部 MCP 客户端只能看到参数名、用途靠猜，这等于工具没有文档。
"""

import pytest

from codeagents import create_tool_registry
from codeagents.tools.mcp_schema import tool_to_input_schema
from codeagents.tools.registry import PLACEHOLDER_PARAM_DESCRIPTION, tool

EXPECTED_TOOL_COUNT = 19


@pytest.fixture(scope="module")
def registry():
    return create_tool_registry()


def test_registry_exposes_all_builtin_tools(registry):
    tools = registry.list_tools()
    assert len(tools) == EXPECTED_TOOL_COUNT


def test_no_builtin_parameter_uses_placeholder(registry):
    offenders = []
    for definition in registry.list_tools():
        for param in definition.parameters:
            placeholder = PLACEHOLDER_PARAM_DESCRIPTION.format(param.name)
            if not param.description.strip() or param.description == placeholder:
                offenders.append(f"{definition.name}.{param.name}")

    assert offenders == [], f"以下参数缺少说明，仍在使用占位文本: {offenders}"


def test_builtin_descriptions_are_not_trivially_short(registry):
    """说明得太短基本等于没写，单独拦一道。"""
    too_short = []
    for definition in registry.list_tools():
        for param in definition.parameters:
            if len(param.description.strip()) < 6:
                too_short.append(f"{definition.name}.{param.name}: {param.description!r}")

    assert too_short == [], f"参数说明过短，未能表达用途: {too_short}"


def test_specific_parameters_describe_their_intent(registry):
    read_file = registry.get_tool("read_file")
    assert read_file is not None
    path_param = {p.name: p for p in read_file.parameters}["path"]
    assert "路径" in path_param.description

    git_diff = registry.get_tool("git_diff")
    assert git_diff is not None
    staged = {p.name: p for p in git_diff.parameters}["staged"]
    assert "暂存" in staged.description


def test_descriptions_reach_mcp_input_schema(registry):
    """参数说明必须一路传到 MCP inputSchema，否则外部客户端看不到。"""
    read_file = registry.get_tool("read_file")
    assert read_file is not None

    schema = tool_to_input_schema(read_file)
    properties = schema["properties"]
    by_name = {p.name: p for p in read_file.parameters}

    assert properties["path"]["description"] == by_name["path"].description
    assert properties["encoding"]["description"] == by_name["encoding"].description


def test_descriptions_reach_openai_format(registry):
    read_file = registry.get_tool("read_file")
    assert read_file is not None

    payload = read_file.to_openai_format()
    assert payload["function"]["parameters"]["properties"]["path"]["description"] == (
        {p.name: p for p in read_file.parameters}["path"].description
    )


def test_custom_tool_without_docstring_falls_back_to_placeholder():
    @tool(name="bare_tool")
    def bare_tool(x: str) -> str:
        return x

    assert bare_tool.parameters[0].description == PLACEHOLDER_PARAM_DESCRIPTION.format("x")


def test_tool_description_uses_docstring_summary_only():
    """补了 Args 段之后，工具简介不能把参数说明一起吞进去。"""

    @tool(name="summary_tool")
    def summary_tool(x: str) -> str:
        """只取这一行作为简介。

        Args:
            x: 这个参数说明不该出现在工具简介里。
        """
        return x

    assert summary_tool.description == "只取这一行作为简介。"
    assert "不该出现" not in summary_tool.description
