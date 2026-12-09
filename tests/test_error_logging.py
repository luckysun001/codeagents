"""异常留痕的回归测试。

这些用例锁住一件事：异常被"收敛成返回值"而不是向上抛出时，必须同时写日志。
改动前有 27 处 ``except Exception`` 既不记日志也不重抛（部分只 print 到 stdout），
工具或订阅者坏掉时进程里毫无痕迹，只能靠现象猜。
"""

import logging

from codeagents import EventType, TraceEvent, Tracer
from codeagents.tools.git_tools import git_status
from codeagents.tools.registry import ToolRegistry, tool


def test_registry_execute_json_logs_failure(caplog):
    """execute_json 把异常压成 JSON，但必须留下 warning 与堆栈"""
    registry = ToolRegistry()

    @tool(name="always_fails", description="总是失败", category="test")
    def always_fails() -> str:
        raise RuntimeError("故意失败")

    registry.register(always_fails)

    with caplog.at_level(logging.WARNING, logger="codeagents.tools.registry"):
        payload = registry.execute_json("always_fails", "{}")

    assert '"error"' in payload
    assert "故意失败" in payload
    records = [r for r in caplog.records if r.name == "codeagents.tools.registry"]
    assert records, "execute_json 失败时未写日志"
    assert records[0].levelno == logging.WARNING
    assert records[0].exc_info is not None, "异常日志应带堆栈（exc_info）"


def test_tracer_subscriber_failure_is_logged_and_swallowed(caplog):
    """订阅者异常不能中断 emit，但必须留痕"""
    tracer = Tracer()

    def broken_subscriber(event):
        raise ValueError("订阅者炸了")

    tracer.subscribe(broken_subscriber)

    with caplog.at_level(logging.WARNING, logger="codeagents.observability.tracer"):
        event = tracer.emit(TraceEvent(event_type=EventType.AGENT_STEP, name="step"))

    assert event is not None
    records = [r for r in caplog.records if r.name == "codeagents.observability.tracer"]
    assert records, "订阅者异常未写日志"
    assert records[0].levelno == logging.WARNING
    assert records[0].exc_info is not None, "异常日志应带堆栈（exc_info）"
    assert isinstance(records[0].exc_info[1], ValueError)


def test_git_tool_failure_is_logged(tmp_path, caplog):
    """git 工具在 cwd 不存在时降级为错误字符串，同时留 warning"""
    missing = tmp_path / "not_a_repo"

    with caplog.at_level(logging.WARNING, logger="codeagents.tools.git_tools"):
        # @tool 装饰器返回 ToolDefinition，原函数挂在 .function 上
        result = git_status.function(cwd=str(missing))

    assert result.startswith("Error:")
    records = [r for r in caplog.records if r.name == "codeagents.tools.git_tools"]
    assert records, "git 工具异常未写日志"
    assert records[0].exc_info is not None
