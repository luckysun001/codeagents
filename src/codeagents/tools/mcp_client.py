"""把外部 MCP Server 的工具导入为本仓工具。

与 :mod:`mcp_server` 相反的方向：codeagents 作为 MCP 客户端，挂载别人提供的工具。

同步桥接说明：本仓工具是同步可调用对象（``ToolDefinition.function``），而 MCP 客户端
API 是异步的。这里在后台线程养一个独立事件循环，同步调用通过
``run_coroutine_threadsafe`` 投递进去，既不阻塞调用方线程，也不要求调用方是异步环境。
"""

import asyncio
import logging
import os
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Sequence

from .mcp_schema import input_schema_to_parameters, normalize_tool_name
from .registry import ToolDefinition, ToolRegistry

if TYPE_CHECKING:  # pragma: no cover - 仅类型检查
    from mcp.client.session import ClientSession

logger = logging.getLogger(__name__)

#: 导入工具默认加前缀，避免与内置工具（read_file 等）重名后互相覆盖
DEFAULT_PREFIX_TEMPLATE = "mcp__{server}__"

DEFAULT_STARTUP_TIMEOUT = 30.0
DEFAULT_CALL_TIMEOUT = 120.0


@dataclass
class McpToolSpec:
    """从 MCP 侧读到的工具描述（不依赖 SDK，便于测试与序列化）。"""

    name: str
    description: str
    input_schema: Dict[str, Any]


class MCPToolSource:
    """一个 stdio MCP Server 连接，可把其工具注册进本仓注册表。

    用法::

        with MCPToolSource(command="python", args=["-m", "some_mcp_server"]) as src:
            src.register_into(registry)
            registry.execute("mcp__some_mcp_server__do_thing", {"x": 1})
    """

    def __init__(
        self,
        command: str,
        args: Sequence[str] = (),
        *,
        env: Optional[Dict[str, str]] = None,
        prefix: Optional[str] = None,
        server_name: Optional[str] = None,
        startup_timeout: float = DEFAULT_STARTUP_TIMEOUT,
        call_timeout: float = DEFAULT_CALL_TIMEOUT,
    ):
        self.command = command
        self.args = list(args)
        self.env = dict(env) if env is not None else None
        self.server_name = server_name or os.path.splitext(os.path.basename(command))[0] or "mcp"
        self.prefix = prefix if prefix is not None else DEFAULT_PREFIX_TEMPLATE.format(server=self.server_name)
        self.startup_timeout = startup_timeout
        self.call_timeout = call_timeout

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._session: Optional["ClientSession"] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._ready = threading.Event()
        self._error: Optional[BaseException] = None
        self._specs: List[McpToolSpec] = []

    # ------------------------------------------------------------------ 生命周期
    def __enter__(self) -> "MCPToolSource":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def start(self) -> "MCPToolSource":
        """启动子进程并完成 MCP 握手，读回工具清单。"""
        if self._thread is not None:
            raise RuntimeError("MCPToolSource 已启动，不能重复 start()")

        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name=f"mcp-{self.server_name}", daemon=True)
        self._thread.start()

        if not self._ready.wait(self.startup_timeout):
            raise RuntimeError(f"MCP server 启动超时（{self.startup_timeout}s）：{self.command} {' '.join(self.args)}")
        if self._error is not None:
            raise RuntimeError(f"MCP server 启动失败：{self._error}") from self._error
        return self

    def close(self) -> None:
        """通知后台循环退出并回收线程。可重复调用。"""
        loop = self._loop
        stop_event = self._stop_event
        if loop is not None and stop_event is not None and not loop.is_closed():
            loop.call_soon_threadsafe(stop_event.set)
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=5.0)
        self._session = None

    def _run_loop(self) -> None:
        assert self._loop is not None
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        except BaseException as exc:  # noqa: B036 - 后台线程异常必须转交给 start() 的调用方
            self._error = exc
            self._ready.set()
        finally:
            try:
                self._loop.close()
            except Exception:  # pragma: no cover - 关闭失败不影响主流程
                logger.debug("关闭 MCP 事件循环失败", exc_info=True)

    async def _serve(self) -> None:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self._stop_event = asyncio.Event()
        params = StdioServerParameters(command=self.command, args=self.args, env=self.env)

        try:
            async with stdio_client(params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    self._specs = [
                        McpToolSpec(
                            name=tool.name,
                            description=tool.description or "",
                            input_schema=dict(tool.inputSchema) if isinstance(tool.inputSchema, dict) else {},
                        )
                        for tool in listed.tools
                    ]
                    self._session = session
                    # 只有握手成功才置位；失败时由 _run_loop 记录异常后再置位，
                    # 否则 start() 会把"启动失败"误判成"启动成功"。
                    self._ready.set()
                    await self._stop_event.wait()
        finally:
            self._session = None

    # ------------------------------------------------------------------ 工具访问
    @property
    def tool_specs(self) -> List[McpToolSpec]:
        """已读到的远端工具描述。"""
        return list(self._specs)

    def call(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
        """同步调用远端工具，返回文本结果。"""
        if self._session is None or self._loop is None:
            raise RuntimeError("MCPToolSource 未启动或已关闭")

        coro = self._call_async(tool_name, arguments or {})
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result(self.call_timeout)

    async def _call_async(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        assert self._session is not None
        result = await self._session.call_tool(tool_name, arguments)
        # content 是 TextContent | ImageContent | AudioContent | ... 的联合类型，
        # 只有 TextContent 带 text；用 getattr 取，避免为可选依赖在顶层 import mcp
        texts = [text for text in (getattr(item, "text", None) for item in result.content) if isinstance(text, str)]
        text = "\n".join(texts)
        if result.isError:
            raise RuntimeError(text or f"MCP 工具 {tool_name} 返回错误")
        return text

    def _make_sync_callable(self, remote_name: str) -> Callable[..., str]:
        """生成绑定到具体远端工具的同步可调用对象。"""

        def _call(**kwargs: Any) -> str:
            return self.call(remote_name, kwargs)

        _call.__name__ = normalize_tool_name(remote_name)
        return _call

    def register_into(self, registry: ToolRegistry, *, override: bool = False) -> List[ToolDefinition]:
        """把远端工具注册进本仓注册表，返回新注册的定义。

        默认不覆盖同名工具：内置工具（``read_file`` 等）被外部工具静默替换会很难排查。
        """
        if self._session is None:
            raise RuntimeError("MCPToolSource 未启动，无法注册工具")

        registered: List[ToolDefinition] = []
        for spec in self._specs:
            local_name = normalize_tool_name(f"{self.prefix}{spec.name}")
            if not override and registry.get_tool(local_name) is not None:
                logger.warning("跳过重名工具 %r（来自 MCP server %r）", local_name, self.server_name)
                continue

            tool_def = ToolDefinition(
                name=local_name,
                description=spec.description or f"MCP tool {spec.name}",
                parameters=input_schema_to_parameters(spec.input_schema),
                function=self._make_sync_callable(spec.name),
                category="mcp",
                # 保留原始 schema：嵌套对象/数组无法用扁平参数表达
                input_schema=spec.input_schema,
            )
            registry.register(tool_def)
            registered.append(tool_def)

        logger.info("从 MCP server %r 导入 %d 个工具", self.server_name, len(registered))
        return registered
