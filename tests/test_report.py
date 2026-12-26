import os

import pytest
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, text

from eavekit import Kit, Migration, Plugin, report, sql, testing
from eavekit.report import Database

OTHER = os.environ.get("EAVEKIT_TEST_DB", "")


def test_who_has_what(tmp_path):
    m = MetaData()
    t = Table("box_things", m, Column("id", Integer, primary_key=True), Column("name", String(20)))

    class Box(Plugin):
        name, title, protocol, metadata = "box", "箱子", "0.1", m
        migrations = (Migration("one", lambda db: None),)

    site = testing.Site(tmp_path)
    kit = Kit(site, [Box()])
    assert "缺表 box_things" in kit.database().pending
    kit.prepare()
    with site.engine().begin() as c:
        c.execute(t.insert(), [{"name": str(i)} for i in range(50)])
        c.execute(text("CREATE TABLE left_over (id INTEGER)"))
        if site.engine().dialect.name == "mysql":
            c.execute(text("ANALYZE TABLE box_things"))
        elif site.engine().dialect.name == "postgresql":
            c.execute(text("ANALYZE box_things"))
    got = kit.database()
    assert got.kind in ("SQLite", "PostgreSQL", "MySQL", "MariaDB") and got.version[0].isdigit() and got.size > 0
    whose = {t.name: t.plugin for t in got.tables}
    assert whose.pop("plugin_locks", "eavekit") == whose.pop(sql.MARK, "eavekit") == "eavekit"
    assert whose == {"plugin_migrations": "eavekit", "box_things": "box", "left_over": ""}
    assert next(t.rows for t in got.tables if t.plugin == "box") == 50
    assert got.done == {"box": ["one"]} and got.pending == []
    if got.kind == "SQLite":
        assert got.used is None and not got.tight
    else:
        assert 1 <= got.used < got.most
    site.engine().dispose()


@pytest.mark.skipif(not OTHER.startswith("postgresql"), reason="只有 PostgreSQL 的普通账号看不全别人的连接")
def test_plain_account_counts_everyone():
    """站点平时用的不是管理员，也要数得到别人占着的连接。"""
    boss = create_engine(OTHER, pool_size=6)
    with boss.begin() as c:
        c.execute(text("DROP ROLE IF EXISTS eavekit_plain"))
        c.execute(text("CREATE ROLE eavekit_plain LOGIN PASSWORD 'plain'"))
    plain, held = create_engine(boss.url.set(username="eavekit_plain", password="plain")), [boss.connect() for _ in range(5)]
    try:
        for c in held:
            c.execute(text("SELECT 1"))
        with plain.connect() as c:
            _, _, _, used, most = report.about(c)
        assert 6 <= used < most
    finally:
        for c in held:
            c.close()
        plain.dispose()
        with boss.begin() as c:
            c.execute(text("DROP ROLE eavekit_plain"))
        boss.dispose()


def test_tight():
    def at(used, most):
        return Database("PostgreSQL", "16", 1, [], {}, [], used, most).tight

    assert at(16, 20) and not at(15, 20) and not at(None, None)
