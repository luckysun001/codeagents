"""MCP 客户端导入层的测试：真起一个 stdio 子进程，走完整握手与调用。"""

import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from codeagents import create_tool_registry
from codeagents.tools.mcp import MCPToolSource

SRC_DIR = Path(__file__).resolve().parents[1] / "src"


def _child_env():
    """子进程需要能找到 codeagents 包（未 pip install 时靠 PYTHONPATH）。"""
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC_DIR) + (os.pathsep + existing if existing else "")
    return env


def _source(**kwargs):
    return MCPToolSource(
        command=sys.executable,
        args=["-m", "codeagents.tools.mcp_server"],
        env=_child_env(),
        server_name="codeagents",
        startup_timeout=60.0,
        **kwargs,
    )


def test_source_reads_remote_tool_list():
    with _source() as src:
        names = {spec.name for spec in src.tool_specs}

    assert len(names) == 19
    assert "read_file" in names
    assert "git_status" in names


def test_import_remote_tools_and_execute(tmp_path):
    target = tmp_path / "data.txt"
    target.write_text("mcp works", encoding="utf-8")

    registry = create_tool_registry()
    with _source() as src:
        imported = src.register_into(registry)
        assert len(imported) == 19

        local_name = "mcp__codeagents__read_file"
        assert local_name in {item.name for item in imported}
        # 前缀化后的名字不该覆盖内置工具
        assert registry.get_tool("read_file").category != "mcp"

        result = registry.execute(local_name, {"path": str(target)})

    assert "mcp works" in result


def test_imported_tool_keeps_original_schema(tmp_path):
    registry = create_tool_registry()
    with _source() as src:
        src.register_into(registry)

    tool_def = registry.get_tool("mcp__codeagents__read_file")
    assert tool_def.input_schema["type"] == "object"
    assert tool_def.to_openai_format()["function"]["parameters"] == tool_def.input_schema


def test_register_into_skips_existing_tools_by_default():
    """远端提供的正是这 19 个内置工具，前缀为空时应当全部跳过而不是静默替换。"""
    registry = create_tool_registry()
    before = {item.name: item.category for item in registry.list_tools()}

    with _source(prefix="") as src:
        imported = src.register_into(registry)

    assert imported == []
    assert {item.name: item.category for item in registry.list_tools()} == before


def test_remote_tool_failure_raises():
    with _source() as src:
        with pytest.raises(RuntimeError):
            # 把目录当文件读，远端返回 isError
            src.call("read_file", {"path": "."})


def test_unreachable_server_raises_on_start():
    src = MCPToolSource(command="codeagents-no-such-binary", startup_timeout=10.0)
    try:
        with pytest.raises(RuntimeError):
            src.start()
    finally:
        src.close()
