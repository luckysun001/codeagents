"""工具定义与 MCP 之间的纯数据转换。

这一层刻意不导入 ``mcp`` SDK：schema 本质是 JSON Schema 文本，与 SDK 版本无关。
好处是 ``codeagents mcp list``、单元测试、以及没装 mcp 的环境都能用同一套逻辑，
真正需要 SDK 的只有 :mod:`mcp_server` 与 :mod:`mcp_client`。

同时这里定义了工具的危险性注解（``readOnlyHint`` / ``destructiveHint`` /
``openWorldHint``），MCP 客户端可据此在调用前决定是否要人类审批。
未知工具一律按"非只读"处理——宁可多问一次，也不要默默写盘。
"""

import re
from typing import Any, Dict, List, Optional

from .registry import ToolDefinition, ToolParameter

#: MCP inputSchema 里合法的单值类型
JSON_SCHEMA_TYPES = frozenset({"string", "integer", "number", "boolean", "array", "object", "null"})

#: 只读工具：不改变磁盘、仓库或进程状态，重复调用结果一致
READ_ONLY_TOOLS = frozenset(
    {
        "read_file",
        "list_dir",
        "file_exists",
        "search_files",
        "grep_file",
        "check_pep8",
        "check_type_hints",
        "git_status",
        "git_diff",
        "git_log",
    }
)

#: 破坏性工具：可能不可逆地改动文件或仓库状态
DESTRUCTIVE_TOOLS = frozenset(
    {
        "write_file",
        "execute_python",
        "execute_command",
        "git_add",
        "git_commit",
        "git_checkout",
        "git_init",
    }
)

#: 开放世界工具：能执行任意子进程，理论上可触达网络与整机文件
OPEN_WORLD_TOOLS = frozenset({"execute_python", "execute_command", "run_pytest"})

#: MCP 工具名允许的字符集（规范要求 [A-Za-z0-9_-]），这里按 64 字符截断以兼容客户端限制
_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9_-]")
MAX_TOOL_NAME_LENGTH = 64


def normalize_tool_name(name: str) -> str:
    """把工具名规整为 MCP 可接受的标识符。

    内置工具名本来就合规，这里主要防御外部导入的工具名带点号或空格。
    """
    cleaned = _UNSAFE_NAME.sub("_", (name or "").strip())
    return (cleaned or "tool")[:MAX_TOOL_NAME_LENGTH]


def tool_to_input_schema(tool: ToolDefinition) -> Dict[str, Any]:
    """把工具定义转成 MCP ``inputSchema``。

    外部导入的工具自带原始 schema（可能含嵌套对象、数组等本仓无法表达的结构），
    此时直接透传，避免"转换一遍反而丢信息"。
    """
    existing = getattr(tool, "input_schema", None)
    if existing:
        return dict(existing)

    properties: Dict[str, Any] = {}
    required: List[str] = []

    for param in tool.parameters:
        prop: Dict[str, Any] = {"type": param.type if param.type in JSON_SCHEMA_TYPES else "string"}
        if param.description:
            prop["description"] = param.description
        # 默认值只在"可选且确实有默认值"时写出；写 default: null 会误导模型主动传空值
        if not param.required and param.default is not None:
            prop["default"] = param.default
        properties[param.name] = prop
        if param.required:
            required.append(param.name)

    schema: Dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    # 严格模式：多传字段由 SDK 的 jsonschema 校验直接拦下，好过在函数里抛 TypeError
    schema["additionalProperties"] = False
    return schema


def input_schema_to_parameters(schema: Optional[Dict[str, Any]]) -> List[ToolParameter]:
    """把外部 MCP 工具的 ``inputSchema`` 转成本仓的扁平参数列表。

    嵌套结构无法用 :class:`ToolParameter` 表达，调用方应同时保留原始 schema
    （``ToolDefinition.input_schema``），这样回传给模型时仍然是完整定义。
    """
    if not isinstance(schema, dict):
        return []

    raw_properties = schema.get("properties")
    properties: Dict[str, Any] = raw_properties if isinstance(raw_properties, dict) else {}
    required_names = schema.get("required")
    required_set = set(required_names) if isinstance(required_names, list) else set()

    parameters: List[ToolParameter] = []

    for name, raw_spec in properties.items():
        spec: Dict[str, Any] = raw_spec if isinstance(raw_spec, dict) else {}

        raw_type = spec.get("type", "string")
        if isinstance(raw_type, list):
            # 联合类型（如 ["string", "null"]）降级为第一个非 null 分支
            raw_type = next((item for item in raw_type if item != "null"), "string")
        param_type = raw_type if isinstance(raw_type, str) and raw_type in JSON_SCHEMA_TYPES else "string"

        description = spec.get("description")
        parameters.append(
            ToolParameter(
                name=name,
                type=param_type,
                description=str(description) if description else f"Parameter: {name}",
                required=name in required_set,
                default=spec.get("default"),
            )
        )

    return parameters


def tool_annotations(tool: ToolDefinition) -> Dict[str, bool]:
    """生成 MCP ``ToolAnnotations`` 字段。

    未知工具默认 ``readOnlyHint=False``：宿主宁可多弹一次确认，也不该默默执行写操作。
    """
    read_only = tool.name in READ_ONLY_TOOLS
    annotations: Dict[str, bool] = {
        "readOnlyHint": read_only,
        "destructiveHint": tool.name in DESTRUCTIVE_TOOLS,
        # 只读工具的重复调用必然幂等；写操作是否幂等由具体实现决定，这里不擅自承诺
        "idempotentHint": read_only,
    }
    if tool.name in OPEN_WORLD_TOOLS:
        annotations["openWorldHint"] = True
    return annotations
