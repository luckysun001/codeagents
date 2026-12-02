"""执行可观测性（tracing）测试。

覆盖：结构化事件、span 计时与异常传播、订阅/过滤/导出/汇总，
以及与 BaseAgent / Orchestrator 的接入与向后兼容。
"""

import json

import pytest

from codeagents import EventType, NullTracer, TraceEvent, Tracer
from codeagents.core.agent import BaseAgent
from codeagents.core.schema import ToolCall, ToolResult
from codeagents.orchestration.orchestrator import ExecutionMode, Orchestrator


class MockAgent(BaseAgent):
    """可控行为的测试 Agent"""

    def __init__(self, tool_calls=None, fail_tool=False, **kwargs):
        super().__init__(**kwargs)
        self._tool_calls = tool_calls or []
        self._fail_tool = fail_tool
        self._emitted = False

    def think(self) -> str:
        if not self._emitted:
            self._emitted = True
            return "use tools"
        return "done"

    def parse_tool_calls(self, thinking: str):
        return self._tool_calls if thinking == "use tools" else []

    def execute_tool_call(self, tool_call: ToolCall) -> ToolResult:
        if self._fail_tool:
            raise RuntimeError("tool boom")
        return ToolResult(tool_call_id=tool_call.id, name=tool_call.name, content="ok")


class TestTracerCore:
    def test_emit_and_filter(self):
        tracer = Tracer()
        tracer.emit(TraceEvent(event_type=EventType.AGENT_STEP, agent_id="a1", name="step"))
        tracer.emit(TraceEvent(event_type=EventType.TOOL_CALL, agent_id="a2", name="tool"))

        assert len(tracer.events()) == 2
        assert len(tracer.events(event_type=EventType.AGENT_STEP)) == 1
        assert len(tracer.events(agent_id="a1")) == 1
        assert len(tracer.events(agent_id="missing")) == 0

    def test_subscribe_and_unsubscribe(self):
        tracer = Tracer()
        received = []
        cb = lambda event: received.append(event)  # noqa: E731
        tracer.subscribe(cb)
        tracer.emit(TraceEvent(event_type=EventType.AGENT_STEP))
        assert len(received) == 1

        tracer.unsubscribe(cb)
        tracer.emit(TraceEvent(event_type=EventType.AGENT_STEP))
        assert len(received) == 1

    def test_subscriber_exception_does_not_break_emit(self):
        tracer = Tracer()

        def bad(_):
            raise ValueError("bad subscriber")

        tracer.subscribe(bad)
        event = tracer.emit(TraceEvent(event_type=EventType.AGENT_STEP))
        assert len(tracer.events()) == 1
        assert event.event_type == EventType.AGENT_STEP

    def test_span_records_duration(self):
        tracer = Tracer()
        with tracer.span(EventType.LLM_CALL, name="llm") as span:
            span.metadata["model"] = "test"
        events = tracer.events(event_type=EventType.LLM_CALL)
        assert len(events) == 1
        assert events[0].duration_ms is not None
        assert events[0].duration_ms >= 0
        assert events[0].metadata["model"] == "test"

    def test_span_records_error_and_reraises(self):
        tracer = Tracer()
        with pytest.raises(RuntimeError, match="boom"):
            with tracer.span(EventType.TOOL_CALL, name="bad"):
                raise RuntimeError("boom")
        event = tracer.events(event_type=EventType.TOOL_CALL)[0]
        assert event.error is not None
        assert "boom" in event.error
        assert event.duration_ms is not None

    def test_json_export_and_summary(self):
        tracer = Tracer()
        with tracer.span(EventType.TOOL_CALL, name="t1"):
            pass
        tracer.emit(TraceEvent(event_type=EventType.TASK_FAILED, error="x"))

        data = json.loads(tracer.to_json())
        assert len(data) == 2
        assert data[0]["event_type"] == "tool_call"
        summary = tracer.summary()
        assert summary["total_events"] == 2
        assert summary["errors"] == 1
        assert summary["event_counts"][EventType.TOOL_CALL.value] == 1
        assert "timing" in summary

    def test_max_events_fifo(self):
        tracer = Tracer(max_events=2)
        for i in range(5):
            tracer.emit(TraceEvent(event_type=EventType.AGENT_STEP, name=f"s{i}"))
        names = [e.name for e in tracer.events()]
        assert names == ["s3", "s4"]

    def test_clear(self):
        tracer = Tracer()
        tracer.emit(TraceEvent(event_type=EventType.AGENT_STEP))
        tracer.clear()
        assert tracer.events() == []

    def test_null_tracer_records_nothing(self):
        tracer = NullTracer()
        tracer.emit(TraceEvent(event_type=EventType.AGENT_STEP))
        with tracer.span(EventType.TOOL_CALL):
            pass
        assert tracer.events() == []
        assert tracer.summary()["total_events"] == 0


class TestAgentIntegration:
    def test_default_no_tracer_still_works(self):
        agent = MockAgent(agent_id="a0", name="A0")
        ctx = agent.run("task")
        assert ctx.status.value == "finished"
        assert agent.tracer is not None

    def test_agent_run_emits_lifecycle_events(self):
        tracer = Tracer()
        tool_call = ToolCall(id="tc-1", name="read", arguments={"path": "x"})
        agent = MockAgent(agent_id="a1", name="A1", tool_calls=[tool_call], tracer=tracer)
        agent.run("task")

        events = tracer.events()
        types = [e.event_type for e in events]
        assert EventType.AGENT_RUN_START in types
        assert EventType.AGENT_STEP in types
        assert EventType.TOOL_CALL in types
        assert EventType.AGENT_RUN_END in types
        # 同一链路共享 trace_id
        trace_ids = {e.trace_id for e in events if e.trace_id}
        assert len(trace_ids) == 1
        tool_event = tracer.events(event_type=EventType.TOOL_CALL)[0]
        assert tool_event.duration_ms is not None
        assert tool_event.metadata["is_error"] is False

    def test_agent_tool_error_is_recorded(self):
        tracer = Tracer()
        tool_call = ToolCall(id="tc-1", name="bad", arguments={})
        agent = MockAgent(agent_id="a2", name="A2", tool_calls=[tool_call], fail_tool=True, tracer=tracer)
        # execute_tool_call 抛异常会冒泡（原语义不变）
        with pytest.raises(RuntimeError, match="tool boom"):
            agent.run("task")
        failed = tracer.events(event_type=EventType.TOOL_CALL)
        assert len(failed) == 1
        assert "tool boom" in failed[0].error


class TestOrchestratorIntegration:
    def _make_agent(self, agent_id, tracer=None):
        return MockAgent(agent_id=agent_id, name=agent_id, tracer=tracer)

    def test_orchestrator_injects_tracer_to_agents(self):
        tracer = Tracer()
        orch = Orchestrator(tracer=tracer)
        agent = self._make_agent("a1")
        orch.register_agent(agent)
        assert agent.tracer is tracer

    def test_workflow_events_share_trace_id(self):
        tracer = Tracer()
        orch = Orchestrator(tracer=tracer)
        orch.register_agent(self._make_agent("a1"))
        orch.register_agent(self._make_agent("a2"))
        wf = orch.create_workflow(
            "wf",
            [orch.create_task("t1", "a1"), orch.create_task("t2", "a2")],
            mode=ExecutionMode.SEQUENTIAL,
        )
        orch.run_workflow(wf)

        types = [e.event_type for e in tracer.events()]
        assert EventType.WORKFLOW_START in types
        assert EventType.WORKFLOW_COMPLETE in types
        assert types.count(EventType.TASK_START) == 2
        assert types.count(EventType.TASK_COMPLETE) == 2
        trace_ids = {e.trace_id for e in tracer.events() if e.trace_id}
        assert len(trace_ids) == 1  # 全链路（含 agent 内部事件）同一 trace_id

    def test_failed_task_emits_failed_event(self):
        tracer = Tracer()
        orch = Orchestrator(tracer=tracer)
        agent = self._make_agent("missing-trigger")
        orch.register_agent(agent)
        # 指定不存在的 agent 触发失败
        task = orch.create_task("t", "not-registered")
        wf = orch.create_workflow("wf", [task])
        orch.run_workflow(wf)

        failed = tracer.events(event_type=EventType.TASK_FAILED)
        assert len(failed) == 1
        assert "not found" in failed[0].error
        complete = tracer.events(event_type=EventType.WORKFLOW_COMPLETE)[0]
        assert "1 task(s) failed" in complete.error
