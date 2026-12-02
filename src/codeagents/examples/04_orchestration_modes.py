"""示例4：三种编排模式的端到端演示（无需 API Key）。

运行::

    python -m codeagents.examples.04_orchestration_modes

用 ``MockLLM`` 替代真实模型，覆盖顺序（SEQUENTIAL）、并行（PARALLEL）、
流水线（PIPELINE）三种模式，并演示回调与执行可观测性的用法。
"""

from codeagents import ExecutionMode, MockLLM, Orchestrator, PlanningAgent, ReviewAgent, Tracer


def build_orchestrator(tracer=None):
    """构造带两个 Agent 的编排器（离线、无副作用）"""
    llm = MockLLM(responses=["分析完成：拆成 3 步", "审查完成：建议补充边界测试"])
    planner = PlanningAgent(agent_id="planner", name="Planner", llm=llm)
    reviewer = ReviewAgent(agent_id="reviewer", name="Reviewer", llm=llm)
    orch = Orchestrator(tracer=tracer)
    orch.register_agent(planner)
    orch.register_agent(reviewer)
    return orch


def make_tasks(orch, mode):
    """为指定模式构造两个独立任务"""
    return [
        orch.create_task("分析需求并拆分步骤", "planner", metadata={"mode": mode.value}),
        orch.create_task("审查实现并给出建议", "reviewer", metadata={"mode": mode.value}),
    ]


def run_mode(mode):
    """运行一种编排模式并打印摘要"""
    tracer = Tracer()
    orch = build_orchestrator(tracer=tracer)

    # 事件回调：实时观察任务流转
    orch.on("on_task_complete", lambda task: print(f"   ✅ 完成: {task.description[:24]}"))

    workflow = orch.create_workflow(f"演示-{mode.value}", tasks=make_tasks(orch, mode), mode=mode)
    orch.run_workflow(workflow)

    summary = orch.get_workflow_summary(workflow)
    print(
        f"\n[{mode.value}] 成功率 {summary['success_rate']:.0%}，完成 {summary['completed']}/{summary['total_tasks']}"
    )
    print(f"   trace 事件数: {tracer.summary()['total_events']}，错误: {tracer.summary()['errors']}")
    return workflow


def main():
    print("=== CodeAgents 三种编排模式演示（MockLLM，无需 API Key）===\n")
    for mode in (ExecutionMode.SEQUENTIAL, ExecutionMode.PARALLEL, ExecutionMode.PIPELINE):
        run_mode(mode)
    print("\n提示：实际项目中把 MockLLM 换成 get_llm(provider=...) 即可接入真实模型。")


if __name__ == "__main__":
    main()
