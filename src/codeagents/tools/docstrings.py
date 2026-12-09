"""从 docstring 里提取参数说明。

``@tool`` 自动生成的参数描述原本是 ``"Parameter: <name>"`` 这种占位文本，
模型和外部 MCP 客户端只能看到参数名，用途全靠猜。这里按 Google 风格的
``Args:`` 段解析真实说明。

为什么不在装饰器里另外手写一份参数表：参数说明本身就是函数文档的一部分，
写在签名旁边能同时被 pydoc / IDE 提示复用，也不会和参数名重复维护两份。

解析不到不是错误——拿不到说明时由调用方继续用占位文本，保证向后兼容
（第三方注册的函数很可能没有规范 docstring）。
"""

import re
from typing import Dict, List, Optional

#: 参数段标题。Google 风格用 ``Args:``，另两种写法常见于存量代码
_SECTION_RE = re.compile(r"^\s*(?:Args|Arguments|Parameters)\s*:\s*$")

#: 单条参数：``name: 说明`` 或 ``name (类型): 说明``，兼容 ``*args`` / ``**kwargs``
_ENTRY_RE = re.compile(r"^(?P<name>\*{0,2}[A-Za-z_]\w*)\s*(?:\([^)]*\))?\s*:\s*(?P<desc>.*)$")


def _indent_of(line: str) -> int:
    """返回一行的缩进宽度（制表符已按 4 空格展开）。"""
    return len(line) - len(line.lstrip())


def parse_param_descriptions(doc: Optional[str]) -> Dict[str, str]:
    """解析 docstring 的 ``Args:`` 段，返回 ``{参数名: 说明}``。

    解析约定：

    - 只认第一个参数段标题，之后缩进更深的行才算参数条目；
    - 缩进回退到标题层级的行视为段落结束（``Returns:`` / ``Raises:`` 等）；
    - 参数说明允许换行，续行会以单个空格拼接；
    - 说明为空的参数直接丢弃，由调用方回退到占位文本。

    Args:
        doc: 已经过 ``inspect.getdoc`` 归一化的 docstring；``None`` 或空串返回空表。

    Returns:
        参数名到说明的映射；没有参数段时返回空字典。
    """
    if not doc:
        return {}

    lines = doc.expandtabs().splitlines()

    section_index = None
    for index, line in enumerate(lines):
        if _SECTION_RE.match(line):
            section_index = index
            break
    if section_index is None:
        return {}

    header_indent = _indent_of(lines[section_index])
    descriptions: Dict[str, str] = {}
    current: Optional[str] = None
    buffer: List[str] = []

    def flush() -> None:
        if current is not None and buffer:
            descriptions[current] = " ".join(" ".join(buffer).split())

    for raw in lines[section_index + 1 :]:
        if not raw.strip():
            continue
        if _indent_of(raw) <= header_indent:
            break

        entry = _ENTRY_RE.match(raw.strip())
        if entry:
            flush()
            current = entry.group("name")
            buffer = [entry.group("desc")] if entry.group("desc") else []
        elif current is not None:
            buffer.append(raw.strip())

    flush()
    return {name: text for name, text in descriptions.items() if text}
