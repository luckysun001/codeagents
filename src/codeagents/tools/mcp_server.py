"""把本仓工具注册表暴露为 MCP Server。

用途：让 codeagents 的 19 个内置工具能被任意 MCP 客户端（Claude Code、Cursor、
IDE 插件等）直接挂载，不必再走自研的 function calling 协议。

设计约束：
- ``mcp`` 是可选依赖，模块顶层不导入它，保证没装依赖时 ``import codeagents`` 仍然可用；
- 工具执行走线程池，避免阻塞 MCP 的事件循环（内置工具都是同步阻塞调用）；
- 工具名会按 MCP 规范规整，执行时再映射回原名。

命令行用法::

    python -m codeagents.tools.mcp_server --list     # 只打印工具清单
    python -m codeagents.tools.mcp_server            # 以 stdio 启动 MCP Server
"""

import argparse
import asyncio
import functools
import json
import logging
import sys
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, cast

from .mcp_schema import normalize_tool_name, tool_annotations, tool_to_input_schema
from .registry import ToolRegistry

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查，运行时不导入
    from mcp.server.lowlevel import Server
    from mcp.types import Tool

logger = logging.getLogger(__name__)

DEFAULT_SERVER_NAME = "codeagents"


def _import_mcp() -> Any:
    """延迟导入 mcp SDK，缺失时给出可直接执行的安装命令。"""
    try:
        import mcp.types as mcp_types
        from mcp.server.lowlevel import Server
    except ImportError as exc:
        raise ImportError(
            "MCP 支持需要 mcp 包，请安装：pip install 'codeagents[mcp]'（或 pip install 'mcp>=1.2,<2'）"
        ) from exc
    return Server, mcp_types


def tool_manifest(registry: ToolRegistry) -> List[Dict[str, Any]]:
    """生成不依赖 SDK 的工具清单，供 ``--list`` 与文档使用。"""
    manifest: List[Dict[str, Any]] = []
    for tool_def in registry.list_tools():
        manifest.append(
            {
                "name": normalize_tool_name(tool_def.name),
                "description": tool_def.description or "",
                "inputSchema": tool_to_input_schema(tool_def),
                "annotations": tool_annotations(tool_def),
            }
        )
    return manifest


def list_tools_payload(registry: ToolRegistry) -> List["Tool"]:
    """构造 MCP ``Tool`` 对象列表（需要 SDK）。"""
    _, mcp_types = _import_mcp()
    payload: List["Tool"] = []
    for item in tool_manifest(registry):
        payload.append(
            mcp_types.Tool(
                name=item["name"],
                description=item["description"],
                inputSchema=item["inputSchema"],
                annotations=mcp_types.ToolAnnotations(**item["annotations"]),
            )
        )
    return payload


def _text_of(result: Any) -> str:
    """把工具返回值统一成 MCP 文本内容。"""
    if isinstance(result, str):
        return result
    if isinstance(result, bytes):
        return result.decode("utf-8", "replace")
    try:
        return json.dumps(result, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(result)


#: 内置工具约定用 ``"Error..."`` 前缀回报失败（它们刻意不抛异常，见各工具的 try/except）。
#: MCP 客户端需要 ``isError`` 才能决定重试或升级审批，因此这里按前缀识别。
ERROR_PREFIXES = ("Error", "错误", "ERROR")


def _looks_like_error(text: str) -> bool:
    """判断工具返回的文本是否表示失败。

    局限：若工具正常返回的内容本身以 ``Error`` 开头（例如读一个日志文件），
    会被误判。相比"把失败静默当成功交给宿主"，多标一次错误的代价小得多。
    """
    head = text.lstrip()[:64]
    return head.startswith(ERROR_PREFIXES)


def build_mcp_server(registry: ToolRegistry, *, name: str = DEFAULT_SERVER_NAME) -> "Server":
    """把注册表包装成 MCP Server 实例。

    工具名规整后可能与原名不同（如 ``a.b`` → ``a_b``），因此维护一张反向映射表，
    执行时用原名到注册表里取工具体，避免"列出来的名字调不通"。
    """
    server_cls, mcp_types = _import_mcp()
    server = server_cls(name)

    name_map: Dict[str, str] = {}
    for tool_def in registry.list_tools():
        safe_name = normalize_tool_name(tool_def.name)
        if safe_name in name_map:
            logger.warning(
                "工具名规整后冲突：%r 与 %r 均映射为 %r，后者将无法被调用",
                name_map[safe_name],
                tool_def.name,
                safe_name,
            )
        name_map[safe_name] = tool_def.name

    @server.list_tools()
    async def _list_tools() -> List["Tool"]:
        return list_tools_payload(registry)

    @server.call_tool()
    async def _call_tool(tool_name: str, arguments: Dict[str, Any]) -> Any:
        real_name = name_map.get(tool_name)
        if real_name is None:
            return mcp_types.CallToolResult(
                content=[mcp_types.TextContent(type="text", text=f"Unknown tool: {tool_name}")],
                isError=True,
            )

        try:
            loop = asyncio.get_running_loop()
            # 内置工具是同步阻塞实现（子进程、文件 IO），放线程池里跑
            result = await loop.run_in_executor(
                None,
                functools.partial(registry.execute, real_name, arguments),
            )
        except Exception as exc:
            # 工具失败转成 isError 结果返回给客户端，同时本地留痕便于排障
            logger.warning("MCP 工具调用失败：%s", exc, exc_info=True)
            return mcp_types.CallToolResult(
                content=[mcp_types.TextContent(type="text", text=f"{type(exc).__name__}: {exc}")],
                isError=True,
            )

        text = _text_of(result)
        if _looks_like_error(text):
            # 工具用字符串回报失败，MCP 侧要转成 isError，否则客户端无法区分成功与降级
            logger.info("MCP 工具 %s 返回错误文本，标记 isError", real_name)
            return mcp_types.CallToolResult(
                content=[mcp_types.TextContent(type="text", text=text)],
                isError=True,
            )
        return [mcp_types.TextContent(type="text", text=text)]

    return cast("Server", server)


async def serve_stdio(registry: ToolRegistry, *, name: str = DEFAULT_SERVER_NAME) -> None:
    """以 stdio 传输启动 MCP Server，阻塞到客户端断开。"""
    from mcp.server.stdio import stdio_server

    server = build_mcp_server(registry, name=name)
    logger.info("MCP server %r 启动（stdio），可用工具 %d 个", name, len(registry.list_tools()))
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main(argv: Optional[Sequence[str]] = None) -> int:
    """命令行入口（``python -m codeagents.tools.mcp_server``）。"""
    parser = argparse.ArgumentParser(
        prog="codeagents-mcp",
        description="把 codeagents 内置工具暴露为 MCP Server",
    )
    parser.add_argument("--transport", choices=["stdio"], default="stdio", help="传输方式（当前仅 stdio）")
    parser.add_argument("--name", default=DEFAULT_SERVER_NAME, help="Server 名称")
    parser.add_argument("--list", action="store_true", help="仅打印工具清单后退出")
    args = parser.parse_args(list(argv) if argv is not None else None)

    # 延迟导入：codeagents/__init__ 会导入 tools 包，模块顶层导入会形成循环
    from .. import create_tool_registry

    registry = create_tool_registry()

    if args.list:
        print(json.dumps(tool_manifest(registry), ensure_ascii=False, indent=2))
        return 0

    asyncio.run(serve_stdio(registry, name=args.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
