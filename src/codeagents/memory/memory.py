"""记忆系统"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from .backends import MemoryBackend


@dataclass
class Conversation:
    """对话记录"""

    conversation_id: str
    messages: List[Dict[str, Any]]
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)


@dataclass
class MemoryItem:
    """记忆条目"""

    key: str
    value: Any
    importance: float = 0.5  # 0.0 - 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)


class Memory:
    """短期和长期记忆系统。

    存储后端可插拔：默认仍用 ``storage_path`` 的 JSON 文件（完全向后兼容），
    也可显式传入 ``backend=SQLiteBackend(...)/JSONBackend(...)/InMemoryBackend()``。

    Args:
        storage_path: 旧参数，JSON 文件存储目录；传 backend 时忽略。
        backend: 自定义 ``MemoryBackend`` 实例；不传时按 storage_path 构造 JSONBackend，
                 storage_path 也为空时用 InMemoryBackend（纯内存）。
    """

    def __init__(self, storage_path: Optional[str] = None, backend: Optional["MemoryBackend"] = None):
        from .backends import InMemoryBackend, JSONBackend

        self.storage_path = storage_path
        self.backend = backend or (JSONBackend(storage_path) if storage_path else InMemoryBackend())
        self.conversations: Dict[str, Conversation] = {}
        self.knowledge: Dict[str, MemoryItem] = {}
        self._load()

    def _load(self):
        """从后端加载记忆"""
        conversations, knowledge = self.backend.load()
        self.conversations.update(conversations)
        self.knowledge.update(knowledge)

    def _save(self):
        """保存记忆到后端"""
        self.backend.save(self.conversations, self.knowledge)

    def add_conversation(
        self,
        conversation_id: str,
        messages: List[Dict[str, Any]],
        metadata: Optional[Dict[str, Any]] = None,
    ):
        """添加或更新对话记录"""
        if conversation_id in self.conversations:
            conv = self.conversations[conversation_id]
            conv.messages = messages
            conv.updated_at = datetime.now()
            if metadata:
                conv.metadata.update(metadata)
        else:
            self.conversations[conversation_id] = Conversation(
                conversation_id=conversation_id,
                messages=messages,
                metadata=metadata or {},
            )
        self._save()

    def get_conversation(self, conversation_id: str) -> Optional[Conversation]:
        """获取对话记录"""
        return self.conversations.get(conversation_id)

    def search_conversations(self, query: str, limit: int = 5) -> List[Conversation]:
        """搜索对话（简单关键词搜索）"""
        results = []
        query_lower = query.lower()
        for conv in self.conversations.values():
            text = json.dumps(conv.messages, ensure_ascii=False).lower()
            if query_lower in text:
                results.append(conv)
        return results[:limit]

    def remember(self, key: str, value: Any, importance: float = 0.5, metadata: Optional[Dict[str, Any]] = None):
        """添加长期记忆"""
        self.knowledge[key] = MemoryItem(
            key=key,
            value=value,
            importance=importance,
            metadata=metadata or {},
        )
        self._save()

    def recall(self, key: str) -> Optional[Any]:
        """检索长期记忆"""
        item = self.knowledge.get(key)
        return item.value if item else None

    def search_knowledge(self, query: str, limit: int = 10) -> List[MemoryItem]:
        """搜索知识库"""
        results = []
        query_lower = query.lower()
        for item in self.knowledge.values():
            text = f"{item.key} {json.dumps(item.value, ensure_ascii=False)}".lower()
            if query_lower in text:
                results.append(item)

        # 按重要性排序
        results.sort(key=lambda x: x.importance, reverse=True)
        return results[:limit]

    def forget(self, key: str) -> bool:
        """删除记忆"""
        if key in self.knowledge:
            del self.knowledge[key]
            self._save()
            return True
        return False

    def get_recent_conversations(self, limit: int = 10) -> List[Conversation]:
        """获取最近的对话"""
        convs = sorted(self.conversations.values(), key=lambda c: c.updated_at, reverse=True)
        return convs[:limit]

    def semantic_search(
        self,
        query: str,
        embed_fn: "Callable[[str], List[float]]",
        limit: int = 5,
        min_score: float = 0.0,
    ) -> List[Tuple[MemoryItem, float]]:
        """基于嵌入向量的语义检索（可选能力，零内置依赖）。

        框架不绑定任何 embedding 服务：调用方传入 ``embed_fn``（文本 → 向量），
        本方法用余弦相似度对知识库排序。

        Args:
            query: 查询文本。
            embed_fn: 文本到向量的可调用对象，如 ``lambda t: openai.embeddings(t)``。
            limit: 返回条数。
            min_score: 最低相似度阈值。

        Returns:
            ``(MemoryItem, score)`` 列表，按相似度降序。

        示例::

            def embed(text):
                return ...  # 调用你的 embedding 服务，返回 List[float]

            for item, score in memory.semantic_search("信贷风险", embed):
                print(score, item.key)
        """
        import math

        def _cosine(a: List[float], b: List[float]) -> float:
            if not a or not b or len(a) != len(b):
                return 0.0
            dot = sum(x * y for x, y in zip(a, b, strict=True))
            na = math.sqrt(sum(x * x for x in a))
            nb = math.sqrt(sum(y * y for y in b))
            return dot / (na * nb) if na and nb else 0.0

        query_vec = embed_fn(query)
        scored = []
        for item in self.knowledge.values():
            text = f"{item.key} {json.dumps(item.value, ensure_ascii=False)}"
            score = _cosine(query_vec, embed_fn(text))
            if score >= min_score:
                scored.append((item, score))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:limit]
