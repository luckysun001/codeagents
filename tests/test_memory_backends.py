"""记忆系统可插拔后端与语义检索测试。"""

import tempfile
from pathlib import Path

import pytest

from codeagents import InMemoryBackend, JSONBackend, Memory, SQLiteBackend


class TestBackends:
    def test_in_memory_backend_default(self):
        mem = Memory()
        assert isinstance(mem.backend, InMemoryBackend)
        mem.remember("k", "v")
        assert mem.recall("k") == "v"

    def test_json_backend_backward_compatible(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mem1 = Memory(storage_path=tmpdir)
            assert isinstance(mem1.backend, JSONBackend)
            mem1.remember("k", "v")
            mem1.add_conversation("c1", [{"role": "user", "content": "hi"}])

            mem2 = Memory(storage_path=tmpdir)
            assert mem2.recall("k") == "v"
            assert mem2.get_conversation("c1") is not None

    def test_json_backend_explicit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mem = Memory(backend=JSONBackend(tmpdir))
            mem.remember("k", {"a": 1})
            assert Memory(backend=JSONBackend(tmpdir)).recall("k") == {"a": 1}

    def test_sqlite_backend_persistence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = str(Path(tmpdir) / "memory.db")
            mem1 = Memory(backend=SQLiteBackend(db))
            mem1.remember("risk", "信贷风险", importance=0.9, metadata={"src": "audit"})
            mem1.add_conversation("c1", [{"role": "user", "content": "check"}])
            assert Path(db).exists()

            mem2 = Memory(backend=SQLiteBackend(db))
            assert mem2.recall("risk") == "信贷风险"
            item = mem2.search_knowledge("risk")[0]
            assert item.importance == 0.9
            assert item.metadata == {"src": "audit"}
            assert mem2.get_conversation("c1") is not None

    def test_sqlite_backend_forget_persists(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = str(Path(tmpdir) / "memory.db")
            mem = Memory(backend=SQLiteBackend(db))
            mem.remember("k", "v")
            assert mem.forget("k")
            assert Memory(backend=SQLiteBackend(db)).recall("k") is None

    def test_custom_backend(self):
        from codeagents import MemoryBackend

        class DictBackend(MemoryBackend):
            def __init__(self):
                self.data = ({}, {})

            def load(self):
                return self.data

            def save(self, conversations, knowledge):
                self.data = (dict(conversations), dict(knowledge))

        backend = DictBackend()
        mem = Memory(backend=backend)
        mem.remember("k", "v")
        assert Memory(backend=backend).recall("k") == "v"


class TestSemanticSearch:
    def test_semantic_search_ranks_by_cosine(self):
        mem = Memory()

        # 用极简词袋向量：命中关键词的维度为 1
        def embed(text):
            return [float("风险" in text), float("信贷" in text), float("美食" in text)]

        mem.remember("credit_risk", "信贷风险", importance=0.5)
        mem.remember("food", "美食推荐", importance=0.5)

        results = mem.semantic_search("信贷风险", embed)
        assert len(results) == 2
        # 查询向量 = [1,1,0]，与 credit_risk 向量 [1,1,0] 相似度 1，与 food [0,0,1] 相似度 0
        assert results[0][0].key == "credit_risk"
        assert results[0][1] == pytest.approx(1.0)
        assert results[1][1] == pytest.approx(0.0)

    def test_min_score_filters(self):
        mem = Memory()
        mem.remember("foo_key", "foo value")

        def embed(text):
            return [float("foo" in text), float("bar" in text)]

        # "foo_key foo value" 的向量 [1,0]，与查询 "foo" 的 [1,0] 相似度 1
        results = mem.semantic_search("foo", embed, min_score=0.5)
        assert len(results) == 1
        results = mem.semantic_search("foo", embed, min_score=1.1)
        assert len(results) == 0

    def test_zero_vector_returns_zero_score(self):
        mem = Memory()
        mem.remember("k", "v")
        results = mem.semantic_search("anything", lambda t: [0.0, 0.0])
        assert results[0][1] == 0.0
