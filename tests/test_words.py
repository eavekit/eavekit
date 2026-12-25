"""切词和拼音。"""

import random
import re
import time

import pytest
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select
from sqlalchemy.orm import Session

from eavekit.words import content, match, pinyin, terms


@pytest.mark.parametrize("q", ["环境", "huanjing", "hjjc", "huanjjc", "环境jc", "监测", "环镜监侧"])
def test_ways_to_type_a_name(q):
    assert match.score(q, match.keys("环境监测报告")) >= match.PINYIN


def test_order_and_typos():
    names = ["报告模板", "环境监测", "环境监测报告", "食堂菜单"]
    got = match.rank(names, "环境监测", match.keys)
    assert got == ["环境监测", "环境监测报告"]
    assert match.rank(names, "hjbg", match.keys) == ["环境监测报告"]  # 跳字
    assert match.rank(names, "huanjingjainche", match.keys)[:1] == ["环境监测"]  # 打错字母
    assert match.rank(names, "没有的", match.keys) == [] and match.score("", match.keys("环境")) == 0


def test_words():
    assert terms.query_terms("环境监测 PDF") == ["环境", "境监", "监测", "pdf"] and terms.query_terms("！") == []
    assert {"环", "环境", "abc"} <= set(terms.index_text("环境", None, "ＡＢＣ").split())
    have = set(content.content_terms("在环境监测站取水").split())
    assert set(content.content_query("huanjing监测")) <= have and set(content.content_query("hjjc")) <= have
    assert content.content_query("环境") is None
    assert ["zeng", "yi"] in pinyin.person_keys("曾一") and ["ceng", "yi"] in pinyin.person_keys("曾一")


def test_walking_gives_the_same_as_the_pattern():
    """按字往前推的，和给 PostgreSQL 的正则结果一样。"""
    r = random.Random(7)
    names, seen = ["".join(r.choices("太湖采样安按昂岸a1n ，", k=r.randrange(1, 9))) for _ in range(150)], {True: 0, False: 0}
    for _ in range(150):
        q = "".join(r.choices("太湖采样安按昂an1taihucg", k=r.randrange(1, 8)))
        for name in names:
            py = match.encode(name)[0]
            for gaps in (False, True):
                want = bool((p := match.pattern(q, gaps)) and re.search(p, py))
                assert match.sounds(q, py, gaps) is want, (q, name, gaps)
                seen[want] += 1
    assert min(seen.values()) > 100


REPEATS = [("a " * 100, "a" * 10 + "b"), ("1" * 200, "1" * 16 + "x"), ("啊" * 200, "a" * 23 + "b"), ("安昂" * 100, "ang" * 7 + "x"), ("啊" * 200, "啊" * 20 + "哦")]


@pytest.mark.parametrize("name,q", REPEATS)
def test_repeats_do_not_hang(name, q):
    began = time.monotonic()
    assert match.score(q, match.Keys(name), typo=False) == 0 and time.monotonic() - began < 1


def test_asking_the_database():
    eng, t = create_engine("sqlite://"), Table("t", MetaData(), Column("id", Integer, primary_key=True), Column("py", String))
    t.metadata.create_all(eng)
    with Session(eng) as db:
        db.execute(insert(t), [{"py": match.encode(n)[0]} for n in ("环境监测报告", "食堂菜单", *(n for n, _ in REPEATS))] + [{"py": None}])
        db.commit()
        ask = lambda q, gaps=False: db.scalars(select(t.c.id).where(match.sounds_like(db, t.c.py, q, gaps))).all()
        assert ask("huanjing") == [1] and ask("hjbg") == [] and ask("hjbg", True) == [1]
        assert match.sounds_like(db, t.c.py, "一") is None
        began = time.monotonic()
        assert not any(ask(q, True) for _, q in REPEATS) and time.monotonic() - began < 2
        db.rollback()
        assert ask("stcd") == [2]
