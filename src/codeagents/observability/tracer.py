"""执行可观测性：结构化事件流 + span 耗时统计。

设计目标：
- 零外部依赖，纯标准库；
- 可选接入：不传 tracer 时使用 ``NullTracer``，行为与开销均无变化；
- 线程安全：编排器的并行模式会在多线程中写入事件；
- 可消费：支持回调订阅、按条件过滤、JSON 导出与聚合汇总。

用法::

    from codeagents import Tracer, Orchestrator

    tracer = Tracer()
    orch = Orchestrator(tracer=tracer)
    orch.register_agent(agent)          # 有 tracer 时自动注入到 agent
    orch.run_workflow(workflow)
    print(tracer.summary())
"""

import json
import logging
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, Iterator, List, Optional

logger = logging.getLogger(__name__)


class EventType(str, Enum):
    """可观测事件类型"""

    AGENT_RUN_START = "agent_run_start"
    AGENT_RUN_END = "agent_run_end"
    AGENT_STEP = "agent_step"
    LLM_CALL = "llm_call"
    TOOL_CALL = "tool_call"
    TASK_START = "task_start"
    TASK_COMPLETE = "task_complete"
    TASK_FAILED = "task_failed"
    WORKFLOW_START = "workflow_start"
    WORKFLOW_COMPLETE = "workflow_complete"


@dataclass
class TraceEvent:
    """一条结构化追踪事件"""

    event_type: EventType
    name: str = ""
    agent_id: Optional[str] = None
    task_id: Optional[str] = None
    trace_id: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    duration_ms: Optional[float] = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """转为可 JSON 序列化的字典"""
        return {
            "event_type": self.event_type.value,
            "name": self.name,
            "agent_id": self.agent_id,
            "task_id": self.task_id,
            "trace_id": self.trace_id,
            "timestamp": self.timestamp,
            "duration_ms": self.duration_ms,
            "error": self.error,
            "metadata": self.metadata,
        }


class Tracer:
    """轻量事件收集器：订阅 + 过滤 + 导出 + 汇总，无外部依赖。

    Args:
        max_events: 最多保留的事件数（FIFO 淘汰），防止长任务内存无限增长。
    """

    def __init__(self, max_events: int = 1000):
        self.max_events = max_events
        self._events: List[TraceEvent] = []
        self._subscribers: List[Callable[[TraceEvent], None]] = []
        self._lock = threading.Lock()

    def new_trace_id(self) -> str:
        """生成一条新的 trace ID，用于关联同一执行链路的事件"""
        return str(uuid.uuid4())

    def subscribe(self, callback: Callable[[TraceEvent], None]) -> Callable[[TraceEvent], None]:
        """订阅事件流，返回原 callback 便于取消订阅时传给 unsubscribe"""
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)
        return callback

    def unsubscribe(self, callback: Callable[[TraceEvent], None]) -> None:
        """取消订阅"""
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def emit(self, event: TraceEvent) -> TraceEvent:
        """记录一个事件并通知订阅者"""
        with self._lock:
            self._events.append(event)
            if self.max_events > 0 and len(self._events) > self.max_events:
                del self._events[: len(self._events) - self.max_events]
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(event)
            except Exception:
                # 订阅者异常不应破坏被观测的 Agent 执行——但也不能静默吞掉：
                # 订阅者坏掉意味着观测链路断了，必须留痕。
                logger.warning(
                    "tracer subscriber %r failed while handling %s",
                    getattr(callback, "__qualname__", callback),
                    event.event_type.value,
                    exc_info=True,
                )
        return event

    @contextmanager
    def span(self, event_type: EventType, **kwargs: Any) -> Iterator[TraceEvent]:
        """计时上下文：退出时自动 emit 一个带 duration_ms 的事件。

        若代码块抛出异常，事件仍会被记录并在 ``error`` 字段标注异常信息，
        然后原样重新抛出（不改变原有异常语义）。
        """
        event = TraceEvent(event_type=event_type, **kwargs)
        start = time.perf_counter()
        try:
            yield event
        except Exception as exc:  # noqa: BLE001 - 目的是记录任何失败后原样重抛
            event.error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            event.duration_ms = round((time.perf_counter() - start) * 1000, 3)
            self.emit(event)

    def events(
        self,
        event_type: Optional[EventType] = None,
        agent_id: Optional[str] = None,
        task_id: Optional[str] = None,
        trace_id: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[TraceEvent]:
        """按条件过滤事件（返回快照列表）"""
        with self._lock:
            result = [
                e
                for e in self._events
                if (event_type is None or e.event_type == event_type)
                and (agent_id is None or e.agent_id == agent_id)
                and (task_id is None or e.task_id == task_id)
                and (trace_id is None or e.trace_id == trace_id)
            ]
        if limit is not None:
            result = result[-limit:]
        return result

    def to_list(self) -> List[Dict[str, Any]]:
        """导出全部事件为字典列表"""
        with self._lock:
            return [e.to_dict() for e in self._events]

    def to_json(self, indent: Optional[int] = 2) -> str:
        """导出全部事件为 JSON 字符串"""
        return json.dumps(self.to_list(), ensure_ascii=False, indent=indent)

    def summary(self) -> Dict[str, Any]:
        """聚合汇总：事件计数、错误数、各类耗时统计"""
        with self._lock:
            events = list(self._events)
        counts: Dict[str, int] = {}
        durations: Dict[str, List[float]] = {}
        errors = 0
        for event in events:
            key = event.event_type.value
            counts[key] = counts.get(key, 0) + 1
            if event.duration_ms is not None:
                durations.setdefault(key, []).append(event.duration_ms)
            if event.error:
                errors += 1
        timing = {
            key: {
                "count": len(values),
                "total_ms": round(sum(values), 3),
                "avg_ms": round(sum(values) / len(values), 3),
                "max_ms": round(max(values), 3),
            }
            for key, values in durations.items()
        }
        return {
            "total_events": len(events),
            "event_counts": counts,
            "errors": errors,
            "timing": timing,
        }

    def clear(self) -> None:
        """清空已记录事件（保留订阅者）"""
        with self._lock:
            self._events.clear()


class NullTracer(Tracer):
    """空实现：不记录任何事件，用于默认注入以保证零开销/零行为变化"""

    def __init__(self):
        super().__init__(max_events=0)

    def emit(self, event: TraceEvent) -> TraceEvent:
        return event


NULL_TRACER = NullTracer()
