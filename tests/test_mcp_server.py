"""MCP Server 导出层的测试：用 SDK 的内存传输，不起子进程、不占端口。"""

import asyncio
import json

import pytest

pytest.importorskip("mcp")

from mcp.shared.memory import create_connected_server_and_client_session

from codeagents import create_tool_registry
from codeagents.tools.mcp_server import build_mcp_server, main, tool_manifest


def _registry():
    return create_tool_registry()


def test_manifest_covers_all_builtin_tools():
    manifest = {item["name"]: item for item in tool_manifest(_registry())}

    # 文件 6 + 代码 5 + Git 8
    assert len(manifest) == 19
    assert manifest["read_file"]["annotations"]["readOnlyHint"] is True
    assert manifest["write_file"]["annotations"]["destructiveHint"] is True
    assert manifest["execute_command"]["annotations"]["openWorldHint"] is True
    # 必填参数要出现在 required 里
    assert manifest["read_file"]["inputSchema"]["required"]


def test_server_lists_tools_and_executes_one(tmp_path):
    target = tmp_path / "note.txt"
    target.write_text("hello", encoding="utf-8")

    async def _run():
        server = build_mcp_server(_registry())
        async with create_connected_server_and_client_session(server) as session:
            listed = await session.list_tools()
            exists = await session.call_tool("file_exists", {"path": str(target)})
            missing = await session.call_tool("file_exists", {"path": str(tmp_path / "nope.txt")})
            return listed, exists, missing

    listed, exists, missing = asyncio.run(_run())

    assert len(listed.tools) == 19
    # MCP 规范要求工具名为 [A-Za-z0-9_-]
    assert all(name.replace("_", "").isalnum() for name in (tool.name for tool in listed.tools))

    assert exists.isError is False
    assert exists.content[0].text
    assert missing.isError is False


def test_unknown_tool_returns_error_result():
    async def _run():
        server = build_mcp_server(_registry())
        async with create_connected_server_and_client_session(server) as session:
            return await session.call_tool("no_such_tool", {})

    result = asyncio.run(_run())
    assert result.isError is True


def test_extra_arguments_are_rejected_by_strict_schema():
    """additionalProperties=False 让多传字段在校验层就被拒，而不是进到函数里抛 TypeError。"""

    async def _run():
        server = build_mcp_server(_registry())
        async with create_connected_server_and_client_session(server) as session:
            return await session.call_tool("file_exists", {"path": "x", "unexpected": 1})

    result = asyncio.run(_run())
    assert result.isError is True


def test_tool_failure_is_reported_as_error_result():
    """工具内部抛异常时应转成 isError，而不是让整个 Server 崩掉。"""

    async def _run():
        server = build_mcp_server(_registry())
        async with create_connected_server_and_client_session(server) as session:
            # 传给 read_file 一个目录，读文件会失败
            return await session.call_tool("read_file", {"path": "."})

    result = asyncio.run(_run())
    assert result.isError is True


def test_tool_exception_is_reported_as_error_result():
    """工具直接抛异常时走 except 分支，也要转成 isError。"""
    from codeagents.tools.registry import ToolRegistry, tool

    @tool(name="boom", description="总是失败")
    def boom() -> str:
        raise ValueError("boom")

    registry = ToolRegistry()
    registry.register(boom)

    async def _run():
        server = build_mcp_server(registry)
        async with create_connected_server_and_client_session(server) as session:
            return await session.call_tool("boom", {})

    result = asyncio.run(_run())
    assert result.isError is True
    assert "boom" in result.content[0].text


def test_looks_like_error_detects_tool_failure_prefix():
    from codeagents.tools.mcp_server import _looks_like_error

    assert _looks_like_error("Error reading file: [Errno 13]") is True
    assert _looks_like_error("  错误：找不到文件") is True
    assert _looks_like_error("No matches found for 'x'") is False
    assert _looks_like_error("") is False


def test_cli_list_prints_tool_manifest(capsys):
    assert main(["--list"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload) == 19
    assert "inputSchema" in payload[0]
