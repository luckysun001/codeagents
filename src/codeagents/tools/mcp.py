"""MCP 客户端与 schema 转换入口。

这里刻意不含 :mod:`mcp_server`：一旦本模块被 ``codeagents.tools.__init__`` 导入，
再执行 ``python -m codeagents.tools.mcp_server`` 就会触发
"found in sys.modules ... may result in unpredictable behaviour" 警告。
需要 Server 侧能力时请显式导入 ``codeagents.tools.mcp_server``。
"""

from .mcp_client import MCPToolSource, McpToolSpec
from .mcp_schema import input_schema_to_parameters, normalize_tool_name, tool_annotations, tool_to_input_schema

__all__ = [
    "MCPToolSource",
    "McpToolSpec",
    "input_schema_to_parameters",
    "normalize_tool_name",
    "tool_annotations",
    "tool_to_input_schema",
]
