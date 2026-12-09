"""文件操作工具"""

import logging
import os

from ..tools.registry import ToolRegistry, tool

logger = logging.getLogger(__name__)


@tool(name="read_file", description="读取文件内容", category="file")
def read_file(path: str, encoding: str = "utf-8") -> str:
    """读取整个文本文件，返回带文件头的正文。

    Args:
        path: 文件路径，绝对路径或相对当前工作目录的路径。
        encoding: 文件编码，默认 utf-8；读 GBK 等非 UTF-8 文件必须显式指定，否则会解码失败。
    """
    if not os.path.exists(path):
        return f"Error: File not found: {path}"

    try:
        with open(path, "r", encoding=encoding) as f:
            content = f.read()
        return f"=== File: {path} ===\n{content}"
    except Exception as e:
        logger.warning("read_file failed: %s (path=%s)", e, path, exc_info=True)
        return f"Error reading file: {e}"


@tool(name="write_file", description="写入文件内容", category="file")
def write_file(path: str, content: str, encoding: str = "utf-8") -> str:
    """把文本写入文件，整文件覆盖。

    Args:
        path: 目标文件路径；父目录不存在时会自动创建。
        content: 要写入的完整文本，会覆盖文件原有内容（不是追加）。
        encoding: 写入编码，默认 utf-8。
    """
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding=encoding) as f:
            f.write(content)
        return f"Successfully wrote to {path} ({len(content)} bytes)"
    except Exception as e:
        logger.warning("write_file failed: %s (path=%s)", e, path, exc_info=True)
        return f"Error writing file: {e}"


@tool(name="list_dir", description="列出目录内容", category="file")
def list_dir(path: str = ".", show_hidden: bool = False) -> str:
    """列出目录下的直接子项，不递归。

    Args:
        path: 要列出的目录路径，默认当前目录。
        show_hidden: 是否包含以点开头的隐藏文件与目录，默认 False。
    """
    if not os.path.exists(path):
        return f"Error: Directory not found: {path}"

    try:
        entries = []
        for entry in sorted(os.listdir(path)):
            if not show_hidden and entry.startswith("."):
                continue

            full_path = os.path.join(path, entry)
            if os.path.isdir(full_path):
                entries.append(f"[DIR]  {entry}/")
            else:
                size = os.path.getsize(full_path)
                entries.append(f"[FILE] {entry} ({size} bytes)")

        return f"=== Directory: {path} ===\n" + "\n".join(entries)
    except Exception as e:
        logger.warning("list_dir failed: %s (path=%s)", e, path, exc_info=True)
        return f"Error listing directory: {e}"


@tool(name="file_exists", description="检查文件是否存在", category="file")
def file_exists(path: str) -> str:
    """检查路径是否存在，并区分文件与目录。

    Args:
        path: 要检查的路径，文件或目录均可；不存在时不报错，只在结果里说明。
    """
    exists = os.path.exists(path)
    is_dir = os.path.isdir(path) if exists else False
    return f"Path: {path}\nExists: {exists}\nIs Directory: {is_dir}"


@tool(name="search_files", description="在目录中搜索文件", category="file")
def search_files(path: str = ".", pattern: str = "*.py") -> str:
    """按 glob 通配符递归查找文件。

    Args:
        path: 搜索起始目录，默认当前目录，会连同子目录一起搜索。
        pattern: glob 通配符，如 `*.py`、`test_*.txt`；支持 `**` 递归展开。
    """
    import glob

    try:
        files = glob.glob(os.path.join(path, "**", pattern), recursive=True)
        if not files:
            return f"No files found matching pattern: {pattern}"
        return f"Found {len(files)} files:\n" + "\n".join(files[:50])
    except Exception as e:
        logger.warning("search_files failed: %s (path=%s, pattern=%s)", e, path, pattern, exc_info=True)
        return f"Error searching files: {e}"


@tool(name="grep_file", description="在文件中搜索内容", category="file")
def grep_file(path: str, pattern: str, ignore_case: bool = True) -> str:
    """在单个文件内按正则逐行匹配，返回命中行及行号。

    Args:
        path: 要搜索的文件路径，只支持单文件；目录请先用 search_files 展开。
        pattern: Python 正则表达式，不是字面量，特殊字符需自行转义。
        ignore_case: 是否忽略大小写，默认 True。
    """
    import re

    if not os.path.exists(path):
        return f"Error: File not found: {path}"

    try:
        flags = re.IGNORECASE if ignore_case else 0
        regex = re.compile(pattern, flags)

        matches = []
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for i, line in enumerate(f, 1):
                if regex.search(line):
                    matches.append(f"Line {i}: {line.rstrip()}")

        if not matches:
            return f"No matches found for '{pattern}' in {path}"

        return f"Found {len(matches)} matches:\n" + "\n".join(matches[:30])
    except Exception as e:
        logger.warning("grep_file failed: %s (path=%s, pattern=%s)", e, path, pattern, exc_info=True)
        return f"Error searching: {e}"


def get_file_tools() -> ToolRegistry:
    """获取文件工具注册表"""
    registry = ToolRegistry()
    registry.register(read_file)
    registry.register(write_file)
    registry.register(list_dir)
    registry.register(file_exists)
    registry.register(search_files)
    registry.register(grep_file)
    return registry
