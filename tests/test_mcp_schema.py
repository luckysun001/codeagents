"""MCP schema 转换层的单元测试（不依赖 mcp SDK）。"""

from codeagents.tools.mcp_schema import (
    input_schema_to_parameters,
    normalize_tool_name,
    tool_annotations,
    tool_to_input_schema,
)
from codeagents.tools.registry import ToolDefinition, tool


def _greet_tool() -> ToolDefinition:
    @tool(name="greet", description="打招呼", category="demo")
    def greet(name: str, times: int = 1) -> str:
        return name * times

    return greet


def test_tool_to_input_schema_builds_object_schema():
    schema = tool_to_input_schema(_greet_tool())

    assert schema["type"] == "object"
    assert schema["properties"]["name"]["type"] == "string"
    assert schema["properties"]["times"]["type"] == "integer"
    # 有默认值的可选参数写出 default，方便模型省略
    assert schema["properties"]["times"]["default"] == 1
    assert schema["required"] == ["name"]
    # 严格模式：多传字段在 SDK 侧的 jsonschema 校验就被拦掉
    assert schema["additionalProperties"] is False


def test_tool_to_input_schema_passes_through_external_schema():
    nested = {
        "type": "object",
        "properties": {"cfg": {"type": "object", "properties": {"x": {"type": "string"}}}},
        "required": ["cfg"],
    }
    tool_def = ToolDefinition(name="ext", description="外部工具", input_schema=nested)

    # 嵌套结构无法用扁平 ToolParameter 表达，必须原样透传
    assert tool_to_input_schema(tool_def) == nested
    assert tool_def.to_openai_format()["function"]["parameters"] == nested


def test_input_schema_to_parameters_handles_optional_and_union_types():
    schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "文件路径"},
            "limit": {"type": "integer", "default": 10},
            "flag": {"type": ["boolean", "null"]},
            "weird": {"type": "unknown_type"},
        },
        "required": ["path"],
    }

    params = {param.name: param for param in input_schema_to_parameters(schema)}

    assert params["path"].required is True
    assert params["path"].description == "文件路径"
    assert params["limit"].required is False
    assert params["limit"].default == 10
    # 联合类型降级为第一个非 null 分支
    assert params["flag"].type == "boolean"
    # 无法识别的类型退回 string，至少不会生成非法 schema
    assert params["weird"].type == "string"


def test_input_schema_to_parameters_tolerates_malformed_input():
    assert input_schema_to_parameters(None) == []
    assert input_schema_to_parameters({"properties": "not-a-dict"}) == []
    assert input_schema_to_parameters({}) == []


def test_normalize_tool_name_enforces_mcp_identifiers():
    assert normalize_tool_name("a.b c") == "a_b_c"
    assert normalize_tool_name("  ") == "tool"
    assert len(normalize_tool_name("x" * 100)) == 64


def test_tool_annotations_marks_risk_levels():
    read_only = tool_annotations(ToolDefinition(name="read_file", description=""))
    assert read_only["readOnlyHint"] is True
    assert read_only["idempotentHint"] is True
    assert read_only["destructiveHint"] is False

    destructive = tool_annotations(ToolDefinition(name="write_file", description=""))
    assert destructive["destructiveHint"] is True
    assert destructive["readOnlyHint"] is False

    open_world = tool_annotations(ToolDefinition(name="execute_python", description=""))
    assert open_world["openWorldHint"] is True

    # 未知工具按非只读处理：宁可多要一次确认
    unknown = tool_annotations(ToolDefinition(name="brand_new_tool", description=""))
    assert unknown["readOnlyHint"] is False
    assert unknown["destructiveHint"] is False
    assert "openWorldHint" not in unknown
