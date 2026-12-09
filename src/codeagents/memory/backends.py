"""记忆存储后端：可插拔的 InMemory / JSON / SQLite 实现。

后端只负责把 ``conversations`` 与 ``knowledge`` 两组数据在内存对象与
持久化介质之间转换；``Memory`` 类仍以内存 dict 为主数据源，因此新增后端
不改变任何既有 API 行为。

自定义后端：继承 ``MemoryBackend``，实现 ``load()`` 与 ``save()`` 即可：
- ``load()`` 返回 ``(conversations_dict, knowledge_dict)``；
- ``save(conversations, knowledge)`` 接收两个 dict。
"""

import json
import logging
import os
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, Tuple

from .memory import Conversation, MemoryItem

logger = logging.getLogger(__name__)


def _conv_to_dict(conv: Conversation) -> Dict[str, Any]:
    return {
        "messages": conv.messages,
        "metadata": conv.metadata,
        "created_at": conv.created_at.isoformat(),
        "updated_at": conv.updated_at.isoformat(),
    }


def _conv_from_dict(cid: str, data: Dict[str, Any]) -> Conversation:
    return Conversation(
        conversation_id=cid,
        messages=data["messages"],
        metadata=data.get("metadata", {}),
        created_at=datetime.fromisoformat(data["created_at"]),
        updated_at=datetime.fromisoformat(data["updated_at"]),
    )


def _item_to_dict(item: MemoryItem) -> Dict[str, Any]:
    return {
        "value": item.value,
        "importance": item.importance,
        "metadata": item.metadata,
        "created_at": item.created_at.isoformat(),
    }


def _item_from_dict(key: str, data: Dict[str, Any]) -> MemoryItem:
    return MemoryItem(
        key=key,
        value=data["value"],
        importance=data.get("importance", 0.5),
        metadata=data.get("metadata", {}),
        created_at=datetime.fromisoformat(data["created_at"]),
    )


class MemoryBackend(ABC):
    """记忆存储后端抽象基类"""

    @abstractmethod
    def load(self) -> Tuple[Dict[str, Conversation], Dict[str, MemoryItem]]:
        """加载数据，返回 (conversations, knowledge)"""

    @abstractmethod
    def save(self, conversations: Dict[str, Conversation], knowledge: Dict[str, MemoryItem]) -> None:
        """保存数据"""


class InMemoryBackend(MemoryBackend):
    """纯内存后端：不做持久化（默认，无副作用）"""

    def load(self):
        return {}, {}

    def save(self, conversations, knowledge):
        pass


class JSONBackend(MemoryBackend):
    """JSON 文件后端：与历史 ``storage_path`` 行为完全一致。"""

    def __init__(self, storage_path: str):
        self.storage_path = storage_path

    def load(self):
        conversations: Dict[str, Conversation] = {}
        knowledge: Dict[str, MemoryItem] = {}
        if not self.storage_path or not os.path.exists(self.storage_path):
            return conversations, knowledge
        try:
            conv_path = os.path.join(self.storage_path, "conversations.json")
            if os.path.exists(conv_path):
                with open(conv_path, "r", encoding="utf-8") as f:
                    for cid, data in json.load(f).items():
                        conversations[cid] = _conv_from_dict(cid, data)
            know_path = os.path.join(self.storage_path, "knowledge.json")
            if os.path.exists(know_path):
                with open(know_path, "r", encoding="utf-8") as f:
                    for key, data in json.load(f).items():
                        knowledge[key] = _item_from_dict(key, data)
        except Exception as e:
            # 加载失败会返回空记忆——等同于静默丢数据，必须留痕（原先只 print）
            logger.warning(
                "JSON 记忆加载失败，返回空记忆: %s (path=%s)",
                e,
                self.storage_path,
                exc_info=True,
            )
        return conversations, knowledge

    def save(self, conversations, knowledge):
        os.makedirs(self.storage_path, exist_ok=True)
        conv_data = {cid: _conv_to_dict(conv) for cid, conv in conversations.items()}
        with open(os.path.join(self.storage_path, "conversations.json"), "w", encoding="utf-8") as f:
            json.dump(conv_data, f, indent=2, ensure_ascii=False)
        know_data = {key: _item_to_dict(item) for key, item in knowledge.items()}
        with open(os.path.join(self.storage_path, "knowledge.json"), "w", encoding="utf-8") as f:
            json.dump(know_data, f, indent=2, ensure_ascii=False)


class SQLiteBackend(MemoryBackend):
    """SQLite 后端：单文件持久化，支持并发读、事务写入。

    Args:
        db_path: SQLite 数据库文件路径（如 ``./memory.db``）。
    """

    def __init__(self, db_path: str):
        self.db_path = db_path

    def _connect(self):
        parent = os.path.dirname(os.path.abspath(self.db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.execute("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS knowledge (key TEXT PRIMARY KEY, data TEXT NOT NULL)")
        conn.commit()
        return conn

    def load(self):
        conversations: Dict[str, Conversation] = {}
        knowledge: Dict[str, MemoryItem] = {}
        try:
            with self._connect() as conn:
                for cid, raw in conn.execute("SELECT id, data FROM conversations"):
                    conversations[cid] = _conv_from_dict(cid, json.loads(raw))
                for key, raw in conn.execute("SELECT key, data FROM knowledge"):
                    knowledge[key] = _item_from_dict(key, json.loads(raw))
        except Exception as e:
            logger.warning(
                "SQLite 记忆加载失败，返回空记忆: %s (db=%s)",
                e,
                self.db_path,
                exc_info=True,
            )
        return conversations, knowledge

    def save(self, conversations, knowledge):
        with self._connect() as conn:
            conn.execute("DELETE FROM conversations")
            conn.executemany(
                "INSERT INTO conversations (id, data) VALUES (?, ?)",
                [(cid, json.dumps(_conv_to_dict(conv), ensure_ascii=False)) for cid, conv in conversations.items()],
            )
            conn.execute("DELETE FROM knowledge")
            conn.executemany(
                "INSERT INTO knowledge (key, data) VALUES (?, ?)",
                [(key, json.dumps(_item_to_dict(item), ensure_ascii=False)) for key, item in knowledge.items()],
            )
