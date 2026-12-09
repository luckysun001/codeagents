"""Git工具"""

import logging
import subprocess
from typing import Optional

from ..tools.registry import ToolRegistry, tool

logger = logging.getLogger(__name__)


@tool(name="git_status", description="查看Git状态", category="git")
def git_status(cwd: str = ".") -> str:
    """查看工作区与暂存区状态。

    Args:
        cwd: Git 仓库目录，默认当前目录；非仓库目录会返回 git 的报错原文。
    """
    try:
        result = subprocess.run(
            ["git", "status"],
            capture_output=True,
            text=True,
            cwd=cwd,
        )
        return result.stdout + result.stderr
    except Exception as e:
        logger.warning("git_status failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error: {e}"


@tool(name="git_diff", description="查看Git差异", category="git")
def git_diff(cwd: str = ".", staged: bool = False) -> str:
    """查看改动内容。

    Args:
        cwd: Git 仓库目录，默认当前目录。
        staged: 为 True 时查看已暂存改动（`git diff --cached`），为 False 时查看工作区未暂存改动。
    """
    cmd = ["git", "diff", "--cached"] if staged else ["git", "diff"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
        output = result.stdout
        if not output:
            return "No changes found."
        return output
    except Exception as e:
        logger.warning("git_diff failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error: {e}"


@tool(name="git_log", description="查看Git提交历史", category="git")
def git_log(cwd: str = ".", max_count: int = 20) -> str:
    """查看提交历史（单行摘要格式）。

    Args:
        cwd: Git 仓库目录，默认当前目录。
        max_count: 最多返回的提交条数，默认 20；按提交时间从新到旧。
    """
    try:
        result = subprocess.run(
            ["git", "log", "--oneline", f"-n{max_count}"],
            capture_output=True,
            text=True,
            cwd=cwd,
        )
        return result.stdout or "No commits found."
    except Exception as e:
        logger.warning("git_log failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error: {e}"


@tool(name="git_add", description="添加文件到暂存区", category="git")
def git_add(path: str = ".", cwd: str = ".") -> str:
    """把文件加入暂存区。

    Args:
        path: 要暂存的路径，可为单个文件、目录或 glob；默认 `.` 表示全部改动。
        cwd: Git 仓库目录，默认当前目录。
    """
    try:
        result = subprocess.run(
            ["git", "add", path],
            capture_output=True,
            text=True,
            cwd=cwd,
        )
        if result.returncode == 0:
            return f"Added: {path}"
        return result.stderr
    except Exception as e:
        logger.warning("git_add failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error: {e}"


@tool(name="git_commit", description="提交代码", category="git")
def git_commit(message: str, cwd: str = ".") -> str:
    """提交暂存区内容。

    Args:
        message: 提交说明，作为 `-m` 参数整体传入，多行与引号都无需额外转义；空暂存区会提交失败。
        cwd: Git 仓库目录，默认当前目录。
    """
    try:
        result = subprocess.run(
            ["git", "commit", "-m", message],
            capture_output=True,
            text=True,
            cwd=cwd,
        )
        return result.stdout + result.stderr
    except Exception as e:
        logger.warning("git_commit failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error: {e}"


@tool(name="git_branch", description="创建或查看分支", category="git")
def git_branch(name: Optional[str] = None, cwd: str = ".") -> str:
    """列出分支或新建分支（不会切换）。

    Args:
        name: 要创建的分支名；留空则只列出本地已有分支，不做任何创建。
        cwd: Git 仓库目录，默认当前目录。
    """
    cmd = ["git", "branch"]
    if name:
        cmd.append(name)

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
        return result.stdout + result.stderr
    except Exception as e:
        logger.warning("git_branch failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error: {e}"


@tool(name="git_checkout", description="切换分支", category="git")
def git_checkout(branch: str, cwd: str = ".") -> str:
    """切换到指定分支或提交。

    Args:
        branch: 目标分支名，也可以是提交 SHA 或 tag 名；工作区有未提交改动时可能被 git 拒绝。
        cwd: Git 仓库目录，默认当前目录。
    """
    try:
        result = subprocess.run(
            ["git", "checkout", branch],
            capture_output=True,
            text=True,
            cwd=cwd,
        )
        return result.stdout + result.stderr
    except Exception as e:
        logger.warning("git_checkout failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error: {e}"


@tool(name="git_init", description="初始化Git仓库", category="git")
def git_init(cwd: str = ".") -> str:
    """在当前目录初始化一个新的 Git 仓库。

    Args:
        cwd: 要初始化的目录，默认当前目录；已是仓库时 git 会提示重新初始化而不破坏现有历史。
    """
    try:
        result = subprocess.run(
            ["git", "init"],
            capture_output=True,
            text=True,
            cwd=cwd,
        )
        return result.stdout + result.stderr
    except Exception as e:
        logger.warning("git_init failed: %s (cwd=%s)", e, cwd, exc_info=True)
        return f"Error: {e}"


def get_git_tools() -> ToolRegistry:
    """获取Git工具注册表"""
    registry = ToolRegistry()
    registry.register(git_status)
    registry.register(git_diff)
    registry.register(git_log)
    registry.register(git_add)
    registry.register(git_commit)
    registry.register(git_branch)
    registry.register(git_checkout)
    registry.register(git_init)
    return registry
