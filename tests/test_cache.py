import pytest

from eavekit import Kit, Plugin, testing
from eavekit.cache import Memory


def test_forgets_in_time_and_when_full():
    now = [0.0]
    c = Memory(most=10_000, clock=lambda: now[0])
    c.put("a.x", "k", "值", minutes=1)
    assert c.get("a.x", "k") == "值" and c.get("b.x", "k") is None
    now[0] = 60
    assert c.get("a.x", "k") is None and c.size == 0
    for i in range(20):
        c.put("a.x", str(i), b"0" * 600, minutes=1)
        c.get("a.x", "0")  # 一直在用的留着
    assert c.size <= c.most and c.get("a.x", "0") and c.get("a.x", "1") is None and c.get("a.x", "19")
    c.put("a.x", "0", b"0" * 2000, minutes=1)  # 太大的不存，旧的也不能留着冒充新的
    assert c.get("a.x", "0") is None
    c.put("b.x", "k", 1, minutes=1)
    c.drop("a.x")
    assert c.get("a.x", "19") is None and c.get("b.x", "k") == 1
    with pytest.raises(TypeError, match="json"):
        c.put("a.x", "k", {"a": 1}, minutes=1)


def test_there_without_a_plugin_and_drops_after_commit(tmp_path):
    kit = Kit(testing.Site(tmp_path))
    cache = kit.service("cache")
    assert cache is kit.service("cache") and cache is not Kit(testing.Site(tmp_path)).service("cache")
    cache.put("a.x", "k", "旧", minutes=1)
    with kit.host.session() as db:
        cache.drop("a.x", "k", db=db)
        db.rollback()
        assert cache.get("a.x", "k") == "旧"
        cache.drop("a.x", "k", db=db)
        assert cache.get("a.x", "k") == "旧"
        db.commit()
        assert cache.get("a.x", "k") is None


def test_a_plugin_may_take_over(tmp_path):
    class Redis(Plugin):
        name, protocol, provides = "redis", "0.1", ("cache",)
        mine = Memory()

        def setup(self, kit):
            super().setup(kit)
            kit.provide("cache", self.mine)

    assert Kit(testing.Site(tmp_path), [Redis()]).service("cache") is Redis.mine
