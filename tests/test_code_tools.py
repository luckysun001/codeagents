"""代码执行工具测试

通过工具注册表执行：

- execute_python / execute_command：真实运行（确定性、无外部依赖）
- run_pytest：在临时目录跑一个会通过的最小测试套件
- run_pytest / check_pep8 / check_type_hints：统一用 sys.executable 启动子进程，
  依赖是否可用先在本进程判定，缺失时直接给安装提示而不是白起一个必然失败的进程
"""

import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

import pytest

from codeagents.tools.code_tools import _module_available, get_code_tools

REG = get_code_tools()

#: 需要外部模块的三个工具：工具名 -> (参数, 模块名, 子进程命令前缀)
MODULE_TOOLS = [
    ("run_pytest", {"path": "tests"}, "pytest", ["-m", "pytest"]),
    ("check_pep8", {"path": "x.py"}, "flake8", ["-m", "flake8"]),
    ("check_type_hints", {"path": "x.py"}, "mypy", ["-m", "mypy"]),
]


def _fake_result(returncode=0, stdout="", stderr=""):
    fake = MagicMock()
    fake.returncode = returncode
    fake.stdout = stdout
    fake.stderr = stderr
    return fake


def test_execute_python_stdout():
    out = REG.execute("execute_python", {"code": "print('hello from exec')"})
    assert "hello from exec" in out
    assert "Return Code: 0" in out


def test_execute_python_stderr_and_return_code():
    out = REG.execute("execute_python", {"code": "import sys; sys.stderr.write('boom'); sys.exit(3)"})
    assert "boom" in out
    assert "Return Code: 3" in out


def test_execute_python_timeout():
    out = REG.execute("execute_python", {"code": "import time; time.sleep(5)", "timeout": 1})
    assert "timed out" in out


def test_execute_command_success():
    out = REG.execute("execute_command", {"command": "echo cli-test-output"})
    assert "cli-test-output" in out
    assert "Return Code: 0" in out


def test_run_pytest_on_temp_tests():
    with tempfile.TemporaryDirectory() as tmp:
        test_file = os.path.join(tmp, "test_dummy.py")
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("def test_ok():\n    assert 1 + 1 == 2\n")
        out = REG.execute("run_pytest", {"path": tmp, "args": "-q"})
        assert isinstance(out, str)
        assert "passed" in out.lower()


@pytest.mark.parametrize("tool_name, arguments, _module, prefix", MODULE_TOOLS)
def test_module_tools_spawn_current_interpreter(tool_name, arguments, _module, prefix):
    """子进程必须用 sys.executable：裸 "python" 在只有 python3 的系统上并不存在。"""
    with (
        patch("codeagents.tools.code_tools._module_available", return_value=True),
        patch("codeagents.tools.code_tools.subprocess.run", return_value=_fake_result()) as run,
    ):
        REG.execute(tool_name, arguments)

    cmd = run.call_args[0][0]
    assert cmd[0] == sys.executable
    assert cmd[1 : 1 + len(prefix)] == prefix


@pytest.mark.parametrize("tool_name, arguments, module, _prefix", MODULE_TOOLS)
def test_missing_dependency_reports_install_hint(tool_name, arguments, module, _prefix):
    with (
        patch("codeagents.tools.code_tools._module_available", return_value=False),
        patch("codeagents.tools.code_tools.subprocess.run") as run,
    ):
        out = REG.execute(tool_name, arguments)

    assert f"{module} not installed" in out
    # 缺依赖时不该白起一个注定失败的子进程
    run.assert_not_called()


def test_module_available_detects_importable_module():
    assert _module_available("json") is True


def test_module_available_rejects_absent_module():
    assert _module_available("definitely_not_a_module_xyz") is False


def test_check_pep8_passed():
    with (
        patch("codeagents.tools.code_tools._module_available", return_value=True),
        patch("codeagents.tools.code_tools.subprocess.run", return_value=_fake_result()),
    ):
        out = REG.execute("check_pep8", {"path": "x.py"})
    assert "PEP8 check passed" in out


def test_check_pep8_issues():
    fake = _fake_result(returncode=1, stdout="x.py:1:1: E1 something")
    with (
        patch("codeagents.tools.code_tools._module_available", return_value=True),
        patch("codeagents.tools.code_tools.subprocess.run", return_value=fake),
    ):
        out = REG.execute("check_pep8", {"path": "x.py"})
    assert "PEP8 issues found" in out


def test_check_type_hints_passed():
    with (
        patch("codeagents.tools.code_tools._module_available", return_value=True),
        patch("codeagents.tools.code_tools.subprocess.run", return_value=_fake_result()),
    ):
        out = REG.execute("check_type_hints", {"path": "x.py"})
    assert "Type check passed" in out


def test_check_type_hints_errors():
    fake = _fake_result(returncode=1, stdout="x.py:1: error: int has no attr")
    with (
        patch("codeagents.tools.code_tools._module_available", return_value=True),
        patch("codeagents.tools.code_tools.subprocess.run", return_value=fake),
    ):
        out = REG.execute("check_type_hints", {"path": "x.py"})
    assert "Type errors found" in out


def test_get_code_tools_registry():
    names = {t.name for t in REG.list_tools()}
    expected = {
        "execute_python",
        "execute_command",
        "run_pytest",
        "check_pep8",
        "check_type_hints",
    }
    assert expected <= names
