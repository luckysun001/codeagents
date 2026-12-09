"""代码执行工具"""

import importlib.util
import logging
import shlex
import subprocess
import sys

from ..tools.registry import ToolRegistry, tool

logger = logging.getLogger(__name__)


def _python_executable() -> str:
    """返回当前解释器路径。

    不能用裸 ``"python"``：只提供 ``python3`` 的系统（多数 Linux 镜像、部分 macOS）
    上它直接不存在，``subprocess`` 会抛 FileNotFoundError。
    """
    return sys.executable or "python"


def _module_available(module: str) -> bool:
    """模块能否被当前解释器加载。

    既然子进程用的就是当前解释器（见 :func:`_python_executable`），这里查到的
    结果就是子进程的事实，不必先启动一个注定失败的进程再靠报错文本猜。
    """
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        # 父包缺失（"a.b" 形式）或 __spec__ 为 None 时 find_spec 会抛，按不可用处理
        return False


def _missing_dependency(module: str) -> str:
    """依赖缺失时的统一提示文本。"""
    return f"Warning: {module} not installed. Install with: pip install {module}"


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
    if not _module_available("pytest"):
        # pytest 缺失时 python -m pytest 的返回码也是 1，不先拦会被误读成"测试失败"
        return _missing_dependency("pytest")

    try:
        cmd = [_python_executable(), "-m", "pytest", path, *shlex.split(args)]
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
    if not _module_available("flake8"):
        return _missing_dependency("flake8")

    try:
        result = subprocess.run(
            [_python_executable(), "-m", "flake8", path, "--max-line-length=120"],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0:
            return "PEP8 check passed! No issues found."
        else:
            return f"PEP8 issues found:\n{result.stdout}\n{result.stderr}"
    except Exception as e:
        logger.warning("check_pep8 failed: %s (path=%s)", e, path, exc_info=True)
        return f"Error checking PEP8: {e}"


@tool(name="check_type_hints", description="检查类型注解", category="code")
def check_type_hints(path: str) -> str:
    """用 mypy 检查类型注解（忽略缺失的第三方存根）。

    Args:
        path: 要检查的文件或目录，可传单个 .py 文件。
    """
    if not _module_available("mypy"):
        return _missing_dependency("mypy")

    try:
        result = subprocess.run(
            [_python_executable(), "-m", "mypy", path, "--ignore-missing-imports"],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0:
            return "Type check passed! No type errors found."
        else:
            return f"Type errors found:\n{result.stdout}\n{result.stderr}"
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
