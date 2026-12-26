"""几种数据库写法不一样的地方，框架统一管，插件不用自己认数据库：SQLite、PostgreSQL、MySQL、MariaDB。

    from eavekit import sql

    sql.lock(db, f"draft {id}")                                      # 同一个名字的排队，提交或撤回时放开
    sql.add(db, seen, {"day": day, "tag": tag})                      # 没有才加，返回真加了几行
    sql.put(db, count, {"day": day, "number": 3}, plus=["number"])   # 没有就加，有就往上累加
"""

import hashlib
from collections.abc import Collection, Mapping, Sequence
from itertools import batched
from typing import Any

from sqlalchemy import BigInteger, Column, Integer, MetaData, Table, event, func, inspect, select, text
from sqlalchemy.dialects import mysql, postgresql, sqlite
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from .errors import KitError

BigId = BigInteger().with_variant(Integer, "sqlite")  # 会自己编号的长整数主键。SQLite 只有 INTEGER 的主键会编号
SLOTS = 4096  # MySQL 的锁分到这么多格，表最多这么多行
MARK = "eavekit_test"  # 有这张表的才是测试用的库，wipe 才肯清
SAME = 1062  # MySQL 的“已经有了”

locks_meta = MetaData()  # 只有 MySQL、MariaDB 才建
locks = Table("plugin_locks", locks_meta, Column("slot", Integer, primary_key=True, autoincrement=False))


def is_mysql(where: Any) -> bool:
    """MySQL 或 MariaDB。where 是会话、连接或 engine。"""
    return _dialect(where) in ("mysql", "mariadb")


def _dialect(where: Any) -> str:
    return (where.get_bind() if isinstance(where, Session) else where).dialect.name


# ---------------- 建好 engine 先包一层 ----------------


class _Roomy:
    """MySQL 的 TEXT、BLOB 只有 64 KB，时间只到秒，建表时换成装得下的、到微秒的，和别的数据库一样。写明了长度的不动。"""

    def visit_DATETIME(self, type_: Any, **kw: Any) -> str:  # noqa: N802
        return super().visit_DATETIME(type_, **kw) if getattr(type_, "fsp", None) is not None else "DATETIME(6)"  # type: ignore[misc]

    def visit_TEXT(self, type_: Any, **kw: Any) -> str:  # noqa: N802
        return super().visit_TEXT(type_, **kw) if type_.length else self.visit_LONGTEXT(mysql.LONGTEXT(), **kw)  # type: ignore[misc]

    def visit_large_binary(self, type_: Any, **kw: Any) -> str:
        return super().visit_large_binary(type_, **kw) if type_.length else self.visit_LONGBLOB(mysql.LONGBLOB(), **kw)  # type: ignore[misc]


class _Fine:
    """func.now() 也要到微秒，不然当默认值时和列对不上。"""

    def visit_now_func(self, *_: Any, **__: Any) -> str:
        return "CURRENT_TIMESTAMP(6)"


def fit(engine: Engine) -> Engine:
    """建好 engine 马上包一次：engine = fit(create_engine(...))。哪种数据库都能包，PostgreSQL 原样返回。

    SQLite：Python 自带的驱动不先开事务就建保存点，不接上的话，kit.ask、kit.slot 里写过的，外面整个撤回以后还在。
    MySQL、MariaDB：每次读到的都是别人已经提交的，时间按世界时、到微秒，长文字不止 64 KB，都和 PostgreSQL 一样。"""
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def connect(conn: Any, _: Any) -> None:
            conn.isolation_level = None  # 不让驱动自己决定什么时候开事务

        @event.listens_for(engine, "begin")
        def begin(conn: Connection) -> None:
            conn.exec_driver_sql("BEGIN")
    elif is_mysql(engine) and not isinstance(engine.dialect.type_compiler_instance, _Roomy):
        kind = engine.dialect
        kind.type_compiler_instance = type("Roomy", (_Roomy, type(kind.type_compiler_instance)), {})(kind)
        kind.statement_compiler = type("Fine", (_Fine, kind.statement_compiler), {})

        @event.listens_for(engine, "connect")
        def same(conn: Any, _: Any) -> None:
            cur = conn.cursor()
            cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
            cur.execute("SET SESSION time_zone = '+00:00'")
            cur.close()
    return engine


def ready(engine: Engine) -> None:
    """MySQL 建库时没选对的，启动时就说，不留到存了东西才发现。别的数据库不用查。"""
    if not is_mysql(engine):
        return
    if not isinstance(engine.dialect.type_compiler_instance, _Roomy):
        raise KitError("用 MySQL、MariaDB 的站点，建 engine 时要写成 fit(create_engine(...))")
    with engine.connect() as conn:
        letters, order = conn.execute(text("SELECT @@character_set_database, @@collation_database")).one()
    if letters != "utf8mb4" or "_ci" in order:
        raise KitError(f"数据库的文字规则是 {letters}、{order}，存不全或者分不清大小写，建库时要写 CHARACTER SET utf8mb4 COLLATE utf8mb4_bin")


# ---------------- 排队 ----------------


def lock(db: Session, name: str) -> None:
    """拿到这个名字的锁再往下走，别人拿着就等。这次事务提交或撤回时自己放开，同一个事务里再拿一次不会卡住。

    先拿锁再读，读到的才是最新的。一次事务要拿几把的，先后要一致。SQLite 本来就只有一个能写，什么也不做。"""
    if _dialect(db) == "postgresql":
        db.connection().execute(select(func.pg_advisory_xact_lock(func.hashtextextended(name, 0))))
    elif is_mysql(db):  # 它自带的锁不跟着事务走，换成占住表里的一行。名字分到同一格的会一起排队，只是多等一会儿
        slot = int.from_bytes(hashlib.blake2b(name.encode(), digest_size=4).digest()) % SLOTS
        db.connection().execute(mysql.insert(locks).values(slot=slot).on_duplicate_key_update(slot=slot))  # 走连接，不算在会话里写过东西


# ---------------- 有就更新，没有才加 ----------------


def add(db: Session, table: Table, *rows: Mapping[str, Any]) -> int:
    """加这几行，主键或唯一的列撞上的跳过，返回真加了几行。各行写的列要一样。"""
    kind, new = _dialect(db), 0
    if kind in ("postgresql", "sqlite"):
        insert, mark = (postgresql if kind == "postgresql" else sqlite).insert, list(table.primary_key.columns)
        for some in batched(rows, 500):
            new += len(db.execute(insert(table).values([dict(r) for r in some]).on_conflict_do_nothing().returning(*mark)).all())
        return new
    for some in batched(rows, 50):  # 一次多了，警告会记不全
        got = db.execute(mysql.insert(table).prefix_with("IGNORE").values([dict(r) for r in some]), execution_options={"preserve_rowcount": True})
        new += got.rowcount
        # IGNORE 连太长、缺列这些错也不报，会存进半截的东西，所以自己看一遍
        if wrong := [w for w in db.execute(text("SHOW WARNINGS")).all() if w[1] != SAME]:
            raise ValueError(f"{table.name} 有一行存不进去：{wrong[0][2]}")
    return new


def put(db: Session, table: Table, row: Mapping[str, Any], set: Collection[str] = (), plus: Collection[str] = (), key: Sequence[str] = ()) -> None:
    """没有这一行就加，有就改：set 里的列换成新的，plus 里的列往上累加，别的列不动。

    key 是靠哪几列认是不是同一行，不写就是主键。MySQL 认不了指定的，撞上哪个唯一都算，所以一张表最好只有一处会撞。"""
    if not set and not plus:
        raise ValueError("要写明有的时候改哪几列，只加不改用 add")
    if is_mysql(db):
        go = mysql.insert(table).values(dict(row))
        new, end = go.inserted, go.on_duplicate_key_update
    else:
        go = (postgresql if _dialect(db) == "postgresql" else sqlite).insert(table).values(dict(row))
        same = list(key) or [c.name for c in table.primary_key.columns]
        new, end = go.excluded, lambda what: go.on_conflict_do_update(index_elements=same, set_=what)
    db.execute(end({**{c: new[c] for c in set}, **{c: table.c[c] + new[c] for c in plus}}))


# ---------------- 测试用 ----------------


def wipe(engine: Engine) -> None:
    """把这个库清空，只给测试用。SQLite 换个文件就行，不用它。

    清过的库留一张记号表。下次来，库是空的或者有这张表才清，不然报错：地址写错一个字，正式的库也不会被清掉。"""
    if engine.dialect.name != "postgresql" and not is_mysql(engine):
        return
    with engine.begin() as c:
        look, schema = inspect(c), "public" if engine.dialect.name == "postgresql" else None
        have = [*look.get_table_names(schema), *look.get_view_names(schema)]
        if have and MARK not in have:
            raise KitError(f"测试要清空数据库 {engine.url.database}，可里面有 {len(have)} 张不是测试建的表，没有动它。检查 EAVEKIT_TEST_DB 是不是写错了，要指到专门测试用的空库")
        if engine.dialect.name == "postgresql":
            c.execute(text("DROP SCHEMA public CASCADE"))
            c.execute(text("CREATE SCHEMA public"))
            c.execute(text(f"CREATE TABLE public.{MARK} (id INTEGER)"))
            return
        # 建表删表撤不回来，所以记号先放上、一直留着，断在半路下次也认得
        c.execute(text(f"CREATE TABLE IF NOT EXISTS {MARK} (id INTEGER)"))
        quote = engine.dialect.identifier_preparer.quote
        c.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for name in look.get_table_names():
            if name != MARK:
                c.execute(text(f"DROP TABLE {quote(name)}"))
        c.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
