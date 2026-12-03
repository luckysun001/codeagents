"""CodeAgents - 面向代码的轻量级多智能体框架"""

from typing import Optional

__version__ = "0.1.0"
__author__ = "CodeAgents Team"

# 智能体
from .agents.code_agent import CodeAgent, PlanningAgent, ReviewAgent
from .agents.llm_tool_agent import LLMToolAgent
from .agents.specialized_agents import ArchitectAgent, DebuggerAgent, DocumenterAgent
from .core.agent import BaseAgent

# 核心
from .core.schema import AgentStatus, Message, MessageType, Role, ToolCall, ToolResult

# 记忆系统
from .memory.backends import InMemoryBackend, JSONBackend, MemoryBackend, SQLiteBackend
from .memory.memory import Conversation, Memory, MemoryItem

# 模型
from .models.llm import AnthropicLLM, BaseLLM, DoubaoLLM, MockLLM, OpenAICompatibleLLM, OpenAILLM, QwenLLM, get_llm

# 可观测性
from .observability import NULL_TRACER, EventType, NullTracer, TraceEvent, Tracer

# 编排
from .orchestration.message_bus import MessageBus, MessagePriority, SharedContext
from .orchestration.orchestrator import ExecutionMode, Orchestrator, Task, TaskStatus, Workflow
from .tools.code_tools import get_code_tools
from .tools.file_tools import get_file_tools
from .tools.git_tools import get_git_tools

# 工具系统
from .tools.registry import Tool, ToolRegistry, tool


def create_tool_registry(include: Optional[list] = None) -> ToolRegistry:
    """创建工具注册表

    Args:
        include: 要包含的工具类型，可选值: ["file", "code", "git"]
                 None 表示包含全部
    """
    registry = ToolRegistry()

    if include is None or "file" in include:
        for t in get_file_tools().list_tools():
            registry.register(t)

    if include is None or "code" in include:
        for t in get_code_tools().list_tools():
            registry.register(t)

    if include is None or "git" in include:
        for t in get_git_tools().list_tools():
            registry.register(t)

    return registry


__all__ = [
    # 核心
    "Message",
    "Role",
    "MessageType",
    "ToolCall",
    "ToolResult",
    "AgentStatus",
    "BaseAgent",
    # 智能体
    "LLMToolAgent",
    "CodeAgent",
    "PlanningAgent",
    "ReviewAgent",
    "ArchitectAgent",
    "DebuggerAgent",
    "DocumenterAgent",
    # 记忆
    "Memory",
    "Conversation",
    "MemoryItem",
    "MemoryBackend",
    "InMemoryBackend",
    "JSONBackend",
    "SQLiteBackend",
    # 工具
    "Tool",
    "ToolRegistry",
    "tool",
    "get_file_tools",
    "get_code_tools",
    "get_git_tools",
    "create_tool_registry",
    # 模型
    "BaseLLM",
    "OpenAILLM",
    "OpenAICompatibleLLM",
    "AnthropicLLM",
    "QwenLLM",
    "DoubaoLLM",
    "MockLLM",
    "get_llm",
    # 编排
    "MessageBus",
    "SharedContext",
    "MessagePriority",
    "Orchestrator",
    "Task",
    "Workflow",
    "ExecutionMode",
    "TaskStatus",
    # 可观测性
    "Tracer",
    "NullTracer",
    "NULL_TRACER",
    "TraceEvent",
    "EventType",
]
