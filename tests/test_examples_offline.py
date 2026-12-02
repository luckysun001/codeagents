"""离线示例与 MockLLM 测试：确保三种编排模式无需 API Key 即可运行。"""

import importlib

from codeagents import ExecutionMode, MockLLM, Tracer

# 示例文件名以数字开头，需用 importlib 导入
example = importlib.import_module("codeagents.examples.04_orchestration_modes")


class TestMockLLM:
    def test_chat_returns_sequential_responses(self):
        llm = MockLLM(responses=["a", "b"])
        assert llm.chat([])["content"] == "a"
        assert llm.chat([])["content"] == "b"
        # 耗尽后重复最后一条
        assert llm.chat([])["content"] == "b"
        assert llm.call_count == 3

    def test_chat_without_responses_is_deterministic(self):
        llm = MockLLM()
        messages = [{"role": "user", "content": "hello world"}]
        first = llm.chat(messages)["content"]
        assert first == llm.chat(messages)["content"]
        assert "hello world" in first

    def test_chat_with_tools_has_no_tool_calls(self):
        llm = MockLLM(responses=["done"])
        out = llm.chat_with_tools([], [{"name": "x"}])
        assert out["tool_calls"] is None
        assert out["content"] == "done"


class TestOfflineExample:
    def test_all_three_modes_succeed(self):
        for mode in (ExecutionMode.SEQUENTIAL, ExecutionMode.PARALLEL, ExecutionMode.PIPELINE):
            tracer = Tracer()
            orch = example.build_orchestrator(tracer=tracer)
            workflow = orch.create_workflow(f"demo-{mode.value}", example.make_tasks(orch, mode), mode=mode)
            orch.run_workflow(workflow)
            summary = orch.get_workflow_summary(workflow)
            assert summary["success_rate"] == 1.0
            assert summary["completed"] == 2

    def test_mode_emits_full_trace(self):
        tracer = Tracer()
        orch = example.build_orchestrator(tracer=tracer)
        workflow = orch.create_workflow(
            "trace-demo", example.make_tasks(orch, ExecutionMode.SEQUENTIAL), mode=ExecutionMode.SEQUENTIAL
        )
        orch.run_workflow(workflow)
        summary = tracer.summary()
        assert summary["errors"] == 0
        assert summary["event_counts"]["workflow_start"] == 1
        assert summary["event_counts"]["workflow_complete"] == 1
