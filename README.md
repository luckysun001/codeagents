# CodeAgents - 代码多智能体框架

**面向软件开发全流程的轻量级多智能体协作框架。**
代码生成 · 代码审查 · 任务规划 · 多 Agent 编排

[![CI](https://github.com/luckysun001/codeagents/actions/workflows/ci.yml/badge.svg)](https://github.com/luckysun001/codeagents/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

> **状态：Alpha (v0.1.0)** — 核心框架可用：6 个 Agent 角色、19 个内置工具、
> 4 个 LLM provider（OpenAI 兼容 / Anthropic / 通义千问 / 豆包）、三种编排模式均已实现。

---

## 核心特性

### 多 Agent 协作
- 6 个已实现的专业角色 Agent：CodeAgent / PlanningAgent / ReviewAgent /
  ArchitectAgent / DebuggerAgent / DocumenterAgent
- Agent 之间通过消息总线异步通信
- 支持顺序、并行、流水线三种编排模式

### 工具系统
- 装饰器 + 注册表模式，支持自动生成 function calling 格式
- 内置 19 个工具：文件操作（6 个）、代码分析（5 个）、Git 操作（8 个）
- 参数说明取自函数 docstring 的 Google 风格 `Args:` 段，同时供 pydoc、IDE 提示与
  模型调用使用；缺少 docstring 的第三方工具会退回 `Parameter: <name>` 占位文本
- 支持自定义工具注册
- **MCP 双向互通**：这 19 个工具可作为 MCP Server 被外部客户端挂载，
  也能把外部 MCP Server 的工具当作本地工具使用

自定义工具这样写，参数说明会自动进入 OpenAI function 定义与 MCP `inputSchema`：

```python
from codeagents.tools.registry import tool


@tool(name="count_lines", description="统计文件行数", category="file")
def count_lines(path: str, skip_blank: bool = True) -> str:
    """统计文本文件的行数。

    Args:
        path: 文件路径，绝对路径或相对当前工作目录。
        skip_blank: 是否跳过空行，默认 True。
    """
    ...
```

### MCP 集成
- `codeagents mcp list` — 打印可被挂载的工具清单（JSON Schema + 危险注解）
- `codeagents mcp serve` — 以 stdio 启动 MCP Server，供 Claude Code / Cursor 等客户端挂载
- `codeagents mcp serve --mount 'python -m other_mcp_server'` — 先挂载外部 MCP server 再一并导出，充当工具网关
- 每个工具带 `readOnlyHint` / `destructiveHint` / `openWorldHint` 注解，宿主可据此决定调用前是否要人类审批
- 需要 MCP 依赖：`pip install -e ".[mcp]"`（或 `pip install "mcp>=1.2,<2"`）

> 注：内置工具刻意用 `"Error..."` 字符串回报失败而不是抛异常（便于把错误文本回灌给模型）。
> MCP 层会识别这个前缀并置 `isError`，否则客户端无法区分"成功"和"降级"。

### LLM 适配
- 4 个 provider：`openai`（含任何 OpenAI 兼容服务）、`anthropic`、
  `qwen`（通义千问 DashScope）、`doubao`（豆包火山方舟）
- 统一的 `get_llm()` 工厂接口，后两者复用 OpenAI 兼容协议，
  只需配置对应的 API Key 环境变量即可（见下表）
- function calling 与工具调用解析开箱可用

| provider | `get_llm()` 名称 | 默认 Base URL | API Key 环境变量 |
|---|---|---|---|
| OpenAI | `openai` | —（官方） | `OPENAI_API_KEY` |
| Anthropic | `anthropic` | —（官方） | `ANTHROPIC_API_KEY` |
| 通义千问 | `qwen` / `dashscope` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `DASHSCOPE_API_KEY` |
| 豆包 | `doubao` / `ark` | `https://ark.cn-beijing.volces.com/api/v3` | `ARK_API_KEY` |

### 记忆系统
- 基于 JSON 文件的对话记忆和知识库存储
- 支持上下文注入和历史检索

---

## Agent 角色

| Agent | 职责 | 状态 |
|---|---|---|
| **CodeAgent** | 代码生成、功能实现、文件操作 | 已实现 |
| **PlanningAgent** | 任务拆分、步骤规划 | 已实现 |
| **ReviewAgent** | 代码审查、质量评估 | 已实现 |
| **ArchitectAgent** | 架构设计、技术选型、方案取舍 | 已实现 |
| **DebuggerAgent** | Bug 定位、根因分析、回归验证 | 已实现 |
| **DocumenterAgent** | 文档生成与维护 | 已实现 |

前三者之外，Architect / Debugger / Documenter 同样支持工具调用
（都继承自 `LLMToolAgent`，注册了工具就自动走 function calling）。

---

## 项目结构

```text
codeagents/
├── setup.py                  # 包安装配置
├── pyproject.toml            # 项目配置
├── README.md
├── LICENSE
│
├── src/codeagents/           # 源码包（src-layout）
│   ├── __init__.py           # 公开 API
│   ├── cli.py                # CLI 入口 (codeagents 命令)
│   ├── core/                 # 核心抽象
│   │   ├── agent.py          # BaseAgent 抽象基类
│   │   └── schema.py         # 数据结构（Message, ToolCall, ToolResult 等）
│   ├── agents/               # Agent 实现
│   │   ├── llm_tool_agent.py     # LLMToolAgent：带工具调用的 LLM Agent 基类
│   │   ├── code_agent.py         # CodeAgent, PlanningAgent, ReviewAgent
│   │   └── specialized_agents.py # ArchitectAgent, DebuggerAgent, DocumenterAgent
│   ├── orchestration/        # 编排层
│   │   ├── orchestrator.py   # 任务编排器（顺序/并行/流水线）
│   │   └── message_bus.py    # 消息总线（主题订阅/点对点/广播）
│   ├── memory/               # 记忆系统
│   │   └── memory.py         # JSON 文件记忆
│   ├── tools/                # 工具集（共 19 个）
│   │   ├── registry.py       # 工具注册表（装饰器模式）
│   │   ├── docstrings.py     # 从 docstring 的 Args 段提取参数说明
│   │   ├── mcp.py            # MCP 客户端与 schema 转换的统一入口
│   │   ├── mcp_schema.py     # 工具定义 ↔ MCP JSON Schema 转换、危险注解
│   │   ├── mcp_server.py     # 把内置工具导出为 MCP Server（stdio）
│   │   ├── mcp_client.py     # 挂载外部 MCP Server 的工具
│   │   ├── file_tools.py     # 文件操作（6 个）
│   │   ├── code_tools.py     # 代码分析（5 个）
│   │   └── git_tools.py      # Git 操作（8 个）
│   ├── models/               # LLM 适配层
│   │   └── llm.py            # OpenAILLM, AnthropicLLM, get_llm
│   └── examples/             # 示例代码
│       ├── 01_single_agent.py
│       ├── 02_multi_agent.py
│       └── 03_custom_tools.py
│
└── tests/                    # 单元测试
    ├── test_agent.py         # Agent 行为测试
    ├── test_llm_providers.py # LLM provider 与工厂函数测试
    ├── test_memory.py        # 记忆系统测试
    ├── test_message_bus.py   # 消息总线测试
    ├── test_orchestrator.py  # 编排器测试
    ├── test_registry.py      # 工具注册表测试
    ├── test_mcp_schema.py    # MCP schema 双向转换测试
    ├── test_mcp_server.py    # MCP Server 导出测试（SDK 内存传输）
    ├── test_mcp_client.py    # MCP 客户端挂载测试（真起 stdio 子进程）
    ├── test_specialized_agents.py # Architect/Debugger/Documenter 测试
    ├── test_docstrings.py    # docstring Args 段解析测试
    ├── test_param_descriptions.py # 内置工具参数说明完整性测试
    └── test_tools.py         # 工具系统测试
```

---

## 快速开始

### 安装

```bash
cd 02-agent-frameworks/codeagents
pip install -e .
# 需要 MCP 能力时
pip install -e ".[mcp]"
```

### 配置环境变量

```bash
# 设置 API Key
export OPENAI_API_KEY="your-api-key"
# 或使用兼容 API
export OPENAI_BASE_URL="http://localhost:8000/v1"
```

### 作为 MCP Server 使用

```bash
# 看一眼会被暴露出去的工具（JSON Schema + 危险注解）
codeagents mcp list

# 以 stdio 启动，供 MCP 客户端连接
codeagents mcp serve --name codeagents
```

挂到 Claude Code / Cursor 等客户端时，配置里写：

```json
{
  "mcpServers": {
    "codeagents": {
      "command": "codeagents",
      "args": ["mcp", "serve"]
    }
  }
}
```

也可以反向挂载外部 MCP server，把它的工具并入本次导出的工具集：

```bash
codeagents mcp serve --mount "python -m my_external_mcp_server"
```

在代码里直接使用：

```python
from codeagents import create_tool_registry
from codeagents.tools.mcp import MCPToolSource
from codeagents.tools.mcp_server import build_mcp_server

registry = create_tool_registry()          # 19 个内置工具

with MCPToolSource(command="python", args=["-m", "my_external_mcp_server"]) as src:
    src.register_into(registry)            # 名字会加 mcp__<server>__ 前缀，不覆盖内置工具
    registry.execute("mcp__python__do_thing", {"x": 1})

server = build_mcp_server(registry)        # 交给任意 MCP 客户端
```

### 示例：单个 Agent

```python
from codeagents import CodeAgent, get_llm, create_tool_registry

# 1. 初始化 LLM
llm = get_llm(provider="openai", model="gpt-4o")

# 2. 创建工具注册表
tool_registry = create_tool_registry()

# 3. 创建 Agent
agent = CodeAgent(
    agent_id="coder-1",
    name="Python Coder",
    llm=llm,
    tool_registry=tool_registry,
    max_steps=5,
)

# 4. 运行
context = agent.run("实现一个快速排序函数，写入 sorting.py")
print(f"状态: {context.status}, 步数: {context.current_step}")
```

### 示例：多 Agent 编排

```python
from codeagents import (
    CodeAgent, PlanningAgent, ReviewAgent,
    Orchestrator, get_llm, ExecutionMode,
)

llm = get_llm(provider="openai", model="gpt-4o")

# 1. 创建编排器
orchestrator = Orchestrator()

# 2. 注册 Agent
orchestrator.register_agent(PlanningAgent(agent_id="planner", llm=llm))
orchestrator.register_agent(CodeAgent(agent_id="coder", llm=llm))
orchestrator.register_agent(ReviewAgent(agent_id="reviewer", llm=llm))

# 3. 创建任务和 workflow
task1 = orchestrator.create_task("分析需求并拆分任务", assigned_agent_id="planner")
task2 = orchestrator.create_task("实现 Todo List 核心功能", assigned_agent_id="coder", dependencies=[task1.task_id])
task3 = orchestrator.create_task("审查代码质量", assigned_agent_id="reviewer", dependencies=[task2.task_id])

workflow = orchestrator.create_workflow(
    name="Todo List CLI",
    tasks=[task1, task2, task3],
    mode=ExecutionMode.PIPELINE,
)

# 4. 运行
result = orchestrator.run_workflow(workflow)
print(orchestrator.get_workflow_summary(result))
```

更多示例见 `src/codeagents/examples/` 目录：

| 示例 | 说明 | 需要 API Key |
|---|---|---|
| `01_single_agent.py` | 单 Agent + 工具调用 | 是 |
| `02_multi_agent.py` | 流水线多 Agent 协作 | 是 |
| `03_custom_tools.py` | 自定义工具注册 | 是 |
| `04_orchestration_modes.py` | **顺序 / 并行 / 流水线三种编排模式**，用 `MockLLM` 离线演示，含回调与 Tracing | **否** |

离线跑三种编排模式（无需任何 Key）：

```bash
python -m codeagents.examples.04_orchestration_modes
```

`MockLLM` 也可直接在代码里用于教学与测试：

```python
from codeagents import MockLLM

llm = MockLLM(responses=["第一步", "第二步"])  # 按顺序返回预设回复，耗尽后重复最后一条
```

---

## 记忆系统（可插拔后端）

记忆系统支持可插拔后端：默认 `Memory()` 纯内存、`Memory(storage_path=...)` JSON 文件（向后兼容），也可显式选 SQLite 或自定义后端；另提供可选的向量语义检索接口（零内置依赖，由调用方提供 embed 函数）。

```python
from codeagents import Memory, SQLiteBackend

mem = Memory(backend=SQLiteBackend("./memory.db"))
mem.remember("audit_rule", "大额风险暴露", importance=0.9)

# 语义检索：自建或接入任意 embedding 服务
def embed(text):
    return ...  # 返回 List[float]

for item, score in mem.semantic_search("风险", embed):
    print(score, item.key)
```

自定义后端只需继承 `MemoryBackend` 实现 `load()` / `save()`。

---

## 执行可观测性（Tracing）

框架内置零依赖的执行追踪：结构化事件流 + span 耗时统计，默认关闭（不传 tracer 时行为与开销不变）。

> 记录事件类型：Agent 运行起止、每步思考、每次 LLM 调用（模型/token）、每次工具调用（参数/是否出错）、任务起止/失败、工作流起止。整条链路共享同一个 `trace_id`。

```python
from codeagents import Orchestrator, Tracer, EventType

tracer = Tracer()                      # 事件收集器（线程安全）
orch = Orchestrator(tracer=tracer)
orch.register_agent(agent)             # tracer 自动注入到 agent，打通全链路
orch.run_workflow(workflow)

# 1) 订阅事件流（如打印 / 转发日志系统）
tracer.subscribe(lambda event: print(event.event_type.value, event.duration_ms))
# tracer.unsubscribe(callback)

# 2) 过滤查询
llm_calls = tracer.events(event_type=EventType.LLM_CALL)
failed = [e for e in tracer.events() if e.error]

# 3) 导出与汇总
print(tracer.summary())                # 事件计数 / 错误数 / 各类型耗时统计
json_str = tracer.to_json()            # JSON 导出
```

不依赖编排器时，Agent 也能单独追踪：`CodeAgent(..., tracer=tracer)`。`NullTracer` 为空实现，可用于显式关闭。

---

## 运行测试

```bash
pytest tests/ -v
```

### 持续集成 (CI)

所有改动都经过 GitHub Actions 自动验证（`.github/workflows/ci.yml`）：

- **触发条件**：`push` 与 `pull_request` 均覆盖 `main` 与 `dev` 分支
- **运行环境**：Ubuntu，Python 3.11 / 3.12 双版本矩阵（`fail-fast: false`）
- **验证内容**：`pip install -e ".[dev]"` 后运行 `pytest`

> **依赖说明**：本项目用 PEP 621 `pyproject.toml` 声明依赖（`requires-python >=3.11`），通过 `pip install -e ".[dev]"` 安装；当前未提交 lock 文件，依赖按 `pyproject.toml` 约束解析到兼容最新版。

---

## 🔗 相关项目

本仓库是「**通用代码 Agent 框架**」，不绑定具体行业。

如果你关心「**Agent 在垂直行业（银行审计）里怎么落地**」，推荐作者的另一个开源项目：

> ### 🏦 [银行审计多智能体平台（bank-audit-agents）](https://github.com/luckysun001/bank-audit-agents)
> 5 个审计角色 Agent + 编排器 + 三种审计流水线；配套的
> [audit-rag](https://github.com/luckysun001/audit-rag) 提供法规与合同的检索增强能力。

想系统学习多智能体背后的原理，另见 [AI-Learning-Playground](https://github.com/luckysun001/AI-Learning-Playground)。

---

## 技术栈

- Python 3.11+（CI 覆盖 3.11 / 3.12）
- openai >= 1.0.0（核心依赖）
- anthropic >= 0.18.0（可选）
- pytest / flake8 / mypy / black（开发依赖）

---

## 许可证

MIT License
