"""几种数据库要一个样。平时用 SQLite，EAVEKIT_TEST_DB 指到别的库就换成那种，排队的只有那时才测得到。"""

import os
import threading
import time
from datetime import UTC, datetime

import pytest
from sqlalchemy import Column, DateTime, Integer, LargeBinary, MetaData, String, Table, Text, create_engine, func, inspect, select, text
from sqlalchemy.orm import Session

from eavekit import Kit, KitError, Plugin, fit, sql, testing
from eavekit.words import match

meta = MetaData()
count = Table("many_count", meta, Column("day", String(10), primary_key=True), Column("name", String(20), primary_key=True),
              Column("number", Integer, nullable=False), Column("note", String(5), nullable=False, default=""))
big = Table("many_big", meta, Column("id", sql.BigId, primary_key=True), Column("body", Text), Column("raw", LargeBinary),
            Column("py", Text), Column("at", DateTime(timezone=True), server_default=func.now()))


class Many(Plugin):
    name, title, protocol, metadata = "many", "很多", "0.1", meta


OTHER = os.environ.get("EAVEKIT_TEST_DB", "")


@pytest.fixture
def engine(tmp_path):
    site = testing.Site(tmp_path)
    Kit(site, [Many()]).prepare()
    site.engine().dispose()
    engine = fit(create_engine(OTHER or f"sqlite:///{tmp_path}/test.db"))
    yield engine
    engine.dispose()


def test_add_skips_what_is_there(engine):
    with Session(engine) as db:
        rows = [{"day": "1", "name": str(i), "number": i} for i in range(120)]
        assert sql.add(db, count, *rows[:60]) == 60
        assert sql.add(db, count, *rows) == 60
        assert sql.add(db, count, *rows) == 0
        assert sql.add(db, count) == 0
        assert db.scalar(select(count.c.number).where(count.c.name == "7")) == 7


def test_put_changes_only_what_it_says(engine):
    with Session(engine) as db:
        for _ in range(3):
            sql.put(db, count, {"day": "1", "name": "a", "number": 2, "note": "旧"}, plus=["number"])
        sql.put(db, count, {"day": "1", "name": "a", "number": 9, "note": "新"}, set=["note"])
        assert db.execute(select(count.c.number, count.c.note)).all() == [(6, "新")]
        with pytest.raises(ValueError, match="用 add"):
            sql.put(db, count, {"day": "1", "name": "a", "number": 9})


@pytest.mark.skipif(not OTHER, reason="SQLite 不管长短")
def test_add_does_not_cut(engine):
    with Session(engine) as db, pytest.raises(Exception):  # noqa: B017  各种数据库报的不一样
        sql.add(db, count, {"day": "1", "name": "a", "number": 1, "note": "太长了会被截断"})


def test_letters_and_long_text(engine):
    """大小写算两样，表情存得下，长的不截断。"""
    long = "长" * 100_000
    with Session(engine) as db:
        assert sql.add(db, count, {"day": "1", "name": "a", "number": 1}, {"day": "1", "name": "A", "number": 1}, {"day": "1", "name": "😀", "number": 1}) == 3
        db.execute(big.insert().values(body=long, raw=b"\0\xff" * 100_000))
        db.commit()
        assert db.execute(select(big.c.body, big.c.raw)).one() == (long, b"\0\xff" * 100_000)


def test_time_is_fine_and_utc(engine):
    """几行一起加，也分得出先后；库里给的和这边写的对得上。"""
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.execute(big.insert().values(id=1, at=now))
        db.execute(big.insert().values(id=2))
        got = {i: at if at.tzinfo else at.replace(tzinfo=UTC) for i, at in db.execute(select(big.c.id, big.c.at))}
        assert got[1] == now and abs((got[2] - now).total_seconds()) < 5
        db.execute(big.update().values(at=func.now()))


def test_sounds_like_is_the_same(engine):
    names = ["环境监测报告.pdf", "会议纪要", "<>怪的", ""]
    with Session(engine) as db:
        db.execute(big.insert(), [{"py": match.encode(n)[0]} for n in names] + [{"py": None}])
        for word, gaps in (("huanjing", False), ("hjjc", False), ("hjbg", True), ("hjbg", False), ("jiyao", False)):
            got = db.scalars(select(big.c.py).where(match.sounds_like(db, big.c.py, word, gaps)))
            assert set(got) == {p for n in names if match.sounds(word, p := match.encode(n)[0], gaps)}, word


def test_lock_twice_and_not_a_write(tmp_path):
    with testing.lab(tmp_path, Many()) as lab, lab.site.session() as db:
        sql.lock(db, "甲")
        sql.lock(db, "甲")
        lab.kit.host.release(db)  # 只拿了锁，不算写过


@pytest.mark.skipif(not OTHER, reason="SQLite 本来就只有一个能写")
def test_lock_makes_them_queue(engine):
    """拿锁、读、加一、写回去，八个一起来，一次也不能丢；先读过别的也一样。"""
    def one():
        for _ in range(10):
            with Session(engine) as db:
                db.scalar(select(count.c.number))
                sql.lock(db, "计数")
                n = db.scalar(select(count.c.number).where(count.c.name == "a"))
                db.execute(count.update().values(number=n + 1) if n is not None else count.insert().values(day="1", name="a", number=1))
                db.commit()

    threads = [threading.Thread(target=one) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    with Session(engine) as db:
        assert db.scalar(select(count.c.number)) == 80


@pytest.mark.skipif(not OTHER, reason="SQLite 没有升级锁")
def test_only_one_upgrades(engine):
    from eavekit import tables

    order = []

    def second():
        with tables._alone(engine):
            order.append("后")

    with tables._alone(engine):
        t = threading.Thread(target=second)
        t.start()
        time.sleep(0.5)
        order.append("先")
    t.join(10)
    assert order == ["先", "后"]


@pytest.mark.skipif("mysql" not in OTHER and "mariadb" not in OTHER, reason="只有 MySQL、MariaDB 要查")
def test_wrong_mysql_is_told(tmp_path, engine):
    with pytest.raises(KitError, match="fit"):
        sql.ready(create_engine(OTHER))
    name = engine.url.database
    with engine.connect() as c:
        order = c.scalar(text("SELECT @@collation_database"))
        c.execute(text(f"ALTER DATABASE {name} COLLATE utf8mb4_general_ci"))
    try:
        with pytest.raises(KitError, match="utf8mb4_bin"):
            sql.ready(engine)
    finally:
        with engine.connect() as c:
            c.execute(text(f"ALTER DATABASE {name} COLLATE {order}"))


def test_old_names_still_work():
    """插件管理和一些站点从 eavekit.tables 引 on_sqlite，换框架不能让它们起不来。"""
    from eavekit import fit, on_sqlite, tables

    assert on_sqlite is fit and tables.on_sqlite is fit


@pytest.mark.skipif(not OTHER, reason="SQLite 换个文件就行，不用清")
def test_wipe_only_what_tests_made(engine, tmp_path):
    """地址写错一个字，也不能把正式的库清掉。"""
    with engine.begin() as c:
        c.execute(text(f"DROP TABLE {sql.MARK}"))
        c.execute(text("CREATE TABLE users_real (id INTEGER)"))
    try:
        with pytest.raises(KitError, match=f"{engine.url.database}，可里面有 .* 张"):
            sql.wipe(engine)
        with pytest.raises(KitError, match="没有动它"):
            testing.Site(tmp_path)
        assert {"users_real", count.name} <= set(inspect(engine).get_table_names())
    finally:
        with engine.begin() as c:
            c.execute(text(f"CREATE TABLE {sql.MARK} (id INTEGER)"))
    sql.wipe(engine)
    sql.wipe(engine)
    assert inspect(engine).get_table_names() == [sql.MARK]
