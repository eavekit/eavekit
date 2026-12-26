from sqlalchemy import Column, Integer, MetaData, String, Table, text

from eavekit import Kit, Migration, Plugin, testing
from eavekit.report import Database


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
    assert whose.pop("plugin_locks", "eavekit") == "eavekit"
    assert whose == {"plugin_migrations": "eavekit", "box_things": "box", "left_over": ""}
    assert next(t.rows for t in got.tables if t.plugin == "box") == 50
    assert got.done == {"box": ["one"]} and got.pending == []
    if got.kind == "SQLite":
        assert got.used is None and not got.tight
    else:
        assert 1 <= got.used < got.most
    site.engine().dispose()


def test_tight():
    def at(used, most):
        return Database("PostgreSQL", "16", 1, [], {}, [], used, most).tight

    assert at(16, 20) and not at(15, 20) and not at(None, None)
