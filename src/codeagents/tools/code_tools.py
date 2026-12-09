"""代码执行工具"""

import logging
import shlex
import subprocess
import sys

from ..tools.registry import ToolRegistry, tool

logger = logging.getLogger(__name__)


@tool(name="execute_python", description="执行Python代码", category="code")
def execute_python(code: str, timeout: int = 30) -> str:
    """在独立子进程里执行一段 Python 代码，返回 stdout/stderr 与返回码。

    Args:
        code: Python 源码字符串，等价于 `python -c <code>`；不保留跨次调用的变量与导入。
        timeout: 超时秒数，默认 30；超时只返回错误文本，不会强杀父进程或留下悬挂子进程。
    """
    try:
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

        output = []
        if result.stdout:
            output.append(f"STDOUT:\n{result.stdout}")
        if result.stderr:
            output.append(f"STDERR:\n{result.stderr}")
        output.append(f"Return Code: {result.returncode}")

        return "\n".join(output)
    except subprocess.TimeoutExpired:
        logger.warning("execute_python timed out after %ss", timeout)
        return f"Error: Execution timed out after {timeout} seconds"
    except Exception as e:
        logger.warning("execute_python failed: %s", e, exc_info=True)
        return f"Error executing code: {e}"


@tool(
    name="execute_command",
    description="执行Shell命令（注意：以 shell=True 运行任意命令，仅限可信/本地环境使用）",
    category="code",
)
def execute_command(command: str, cwd: str = ".", timeout: int = 60) -> str:
    """执行 Shell 命令，返回 stdout/stderr 与返回码。

    安全提示：本工具通过 `shell=True` 运行调用方提供的任意命令，存在命令注入风险，
    仅应在可信、隔离的本地环境中由 Agent 自主使用，切勿将其暴露给不可信输入或公网服务。

    Args:
        command: 要执行的命令原文，交给系统 shell 解释，可用管道、重定向与 && 等语法。
        cwd: 命令的工作目录，默认当前目录；目录不存在时会执行失败。
        timeout: 超时秒数，默认 60。
    """
    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=timeout,
        )

        output = []
        if result.stdout:
            output.append(f"STDOUT:\n{result.stdout}")
        if result.stderr:
            output.append(f"STDERR:\n{result.stderr}")
        output.append(f"Return Code: {result.returncode}")

        return "\n".join(output)
    except subprocess.TimeoutExpired:
        logger.warning("execute_command timed out after %ss (cwd=%s)", timeout, cwd)
        return f"Error: Command timed out after {timeout} seconds"
    except Exception as e:
        logger.warning("execute_command failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error executing command: {e}"


@tool(name="run_pytest", description="运行pytest测试", category="code")
def run_pytest(path: str = "tests", args: str = "-v", timeout: int = 120) -> str:
    """运行 pytest 并返回完整测试输出。

    Args:
        path: 测试文件或目录，默认 tests。
        args: 追加给 pytest 的参数字符串，按 shell 规则切分，默认 -v。
        timeout: 超时秒数，默认 120；测试套件较大时需上调，否则会拿到超时错误而非结果。
    """
    try:
        cmd = ["python", "-m", "pytest", path, *shlex.split(args)]
        result = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

        output = []
        if result.stdout:
            output.append(result.stdout)
        if result.stderr:
            output.append(result.stderr)

        return "\n".join(output)
    except Exception as e:
        logger.warning("run_pytest failed: %s (path=%s, args=%s)", e, path, args, exc_info=True)
        return f"Error running pytest: {e}"


@tool(name="check_pep8", description="检查Python代码风格", category="code")
def check_pep8(path: str) -> str:
    """用 flake8 检查代码风格（行宽上限 120）。

    Args:
        path: 要检查的文件或目录，可传单个 .py 文件。
    """
    try:
        result = subprocess.run(
            ["python", "-m", "flake8", path, "--max-line-length=120"],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0:
            return "PEP8 check passed! No issues found."
        else:
            return f"PEP8 issues found:\n{result.stdout}\n{result.stderr}"
    except FileNotFoundError:
        logger.debug("flake8 未安装，跳过 PEP8 检查")
        return "Warning: flake8 not installed. Install with: pip install flake8"
    except Exception as e:
        logger.warning("check_pep8 failed: %s (path=%s)", e, path, exc_info=True)
        return f"Error checking PEP8: {e}"


@tool(name="check_type_hints", description="检查类型注解", category="code")
def check_type_hints(path: str) -> str:
    """用 mypy 检查类型注解（忽略缺失的第三方存根）。

    Args:
        path: 要检查的文件或目录，可传单个 .py 文件。
    """
    try:
        result = subprocess.run(
            ["python", "-m", "mypy", path, "--ignore-missing-imports"],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0:
            return "Type check passed! No type errors found."
        else:
            return f"Type errors found:\n{result.stdout}\n{result.stderr}"
    except FileNotFoundError:
        logger.debug("mypy 未安装，跳过类型检查")
        return "Warning: mypy not installed. Install with: pip install mypy"
    except Exception as e:
        logger.warning("check_type_hints failed: %s (path=%s)", e, path, exc_info=True)
        return f"Error checking types: {e}"


def get_code_tools() -> ToolRegistry:
    """获取代码工具注册表"""
    registry = ToolRegistry()
    registry.register(execute_python)
    registry.register(execute_command)
    registry.register(run_pytest)
    registry.register(check_pep8)
    registry.register(check_type_hints)
    return registry
