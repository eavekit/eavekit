"""框架和插件的表：看一眼库里现在有什么，缺什么补什么，做没做过的步骤。

看一眼只查一次库，不是每张表查一次：插件多、数据库在另一台机器上时，启动快慢主要看查了几次。"""

import logging
from collections.abc import Callable, Collection, Container, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Column, DateTime, MetaData, String, Table, func, insert, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateColumn

from . import i18n, sql
from .errors import KitError
from .plugin import Migration, Plugin

on_sqlite = sql.fit  # 老名字，有的站点从这里引

log = logging.getLogger("eavekit")
T = i18n.of("eavekit")
YEAR = 31536000  # 秒
LOCK = 0x65617665  # 升级时拿的锁，换了数就挡不住还在用旧版框架的进程

# 插件管理靠开头这几个字认出没做的步骤，已经发布的也这么认：中文只能这样写
UNDONE = "没做步骤 "

meta = MetaData()
# 表名和框架叫什么无关，框架改名不用动它
done = Table("plugin_migrations", meta, Column("key", String(128), primary_key=True),
             Column("at", DateTime(timezone=True), server_default=func.now()))
clock_meta = MetaData()  # 有写了固定钟点的任务才建
clock = Table("plugin_tasks", clock_meta, Column("name", String(128), primary_key=True), Column("day", String(10), nullable=False))


@dataclass
class Now:
    """库里现在的样子：有哪些表，我们管的表各有哪些列，做过哪些步骤。"""

    tables: set[str]
    columns: dict[str, set[str]]
    done: set[str]


def look(engine: Engine, plugins: Sequence[Plugin], extra: Collection[MetaData] = ()) -> Now:
    with engine.connect() as conn:
        insp = inspect(conn)
        tables = set(insp.get_table_names())
        ours = {t.name for m in (meta, *extra, *(p.metadata for p in plugins if p.metadata is not None)) for t in m.tables.values()} & tables
        columns = {name: {c["name"] for c in cols} for (_, name), cols in insp.get_multi_columns(filter_names=sorted(ours)).items()} if ours else {}
        steps = set(conn.scalars(select(done.c.key))) if done.name in tables else set()
    return Now(tables, columns, steps)


def lacking(now: Now, metadata: MetaData | None) -> tuple[list[Table], list[Column]]:
    """缺哪些表，和在的表缺哪些列。"""
    tables = metadata.sorted_tables if metadata is not None else []
    return ([t for t in tables if t.name not in now.tables],
            [c for t in tables if t.name in now.tables for c in t.columns if c.name not in now.columns.get(t.name, ())])


def is_new(now: Now, p: Plugin) -> bool:
    """新装：表一张都不在，也没有记录。"""
    return bool(p.metadata is not None and p.metadata.tables and not now.tables & set(p.metadata.tables)
                and not any(k.startswith(f"{p.name}:") for k in now.done))


def steps(now: Now, p: Plugin, start: bool = True) -> tuple[list[Migration], list[Migration]]:
    """要做的步骤，和要留到启动时的。"""
    fresh = is_new(now, p)
    todo = [m for m in p.migrations if f"{p.name}:{m.key}" not in now.done and (m.new_site or not fresh)]
    cut = next((i for i, m in enumerate(todo) if m.when == "start" and not start), len(todo))
    return todo[:cut], todo[cut:]  # 后面的可能要在它之后做，一起留到启动时


def plan(now: Now, plugins: Sequence[Plugin], extra: Collection[MetaData], start: bool) -> list[str]:
    out = [f"建表 {t.name}" for m in (meta, *extra) for t in m.sorted_tables if t.name not in now.tables]
    for p in plugins:
        tables, columns = lacking(now, p.metadata)
        out += [f"建表 {t.name}" for t in tables] + [f"加列 {c.table.name}.{c.name}" for c in columns]
    for p in plugins:
        todo, later = steps(now, p, start)
        out += [f"做步骤 {p.name}:{m.key}" for m in todo] + [f"留到启动时 {p.name}:{m.key}" for m in later]
    return out


def pending(now: Now, plugins: Sequence[Plugin], extra: Collection[MetaData]) -> list[str]:
    out: list[str] = [T("kit.lack.table", name=t.name) for m in extra for t in m.sorted_tables if t.name not in now.tables]
    for p in plugins:
        for table in p.metadata.sorted_tables if p.metadata is not None else ():
            if table.name not in now.tables:
                out.append(T("kit.lack.table", name=table.name))
            else:
                out += [T("kit.lack.column", name=f"{table.name}.{c.name}") for c in table.columns if c.name not in now.columns.get(table.name, ())]
    return out + [T("kit.lack.step", name=k) for p in plugins for m in p.migrations if (k := f"{p.name}:{m.key}") not in now.done]


def _warn_sqlite(engine: Engine) -> None:
    if engine.dialect.name == "sqlite":
        with engine.begin() as conn:
            if not getattr(conn.connection.dbapi_connection, "in_transaction", True):
                log.warning("SQLite 没有接上事务，保存点撤不干净。建 engine 时写成 fit(create_engine(...))，正式用的站点建议用 PostgreSQL")


@contextmanager
def _alone(engine: Engine) -> Iterator[None]:
    """同一时间只让一个进程升级，后来的等前面的做完。SQLite 没有这种锁。

    锁跟着另一条一直开着的连接走，不占站点的连接池，进程断了锁自己就没了。"""
    if engine.dialect.name != "postgresql" and not sql.is_mysql(engine):
        yield
        return
    pool = engine.pool.recreate()  # 照样子另起一个池子，连接的方式和站点的一样
    try:
        conn = pool.connect()
        try:
            cur = conn.cursor()
            now, wait = _mysql_lock(cur) if sql.is_mysql(engine) else _pg_lock(cur)
            cur.execute(now)
            if not cur.fetchone()[0]:
                log.info("另一个进程正在升级数据库，等它做完")
                cur.execute(wait)
            yield
        finally:
            conn.invalidate()  # 断开，锁跟着放掉
    finally:
        pool.dispose()


def _pg_lock(cur: Any) -> tuple[str, str]:
    """马上试一次的，和一直等的。"""
    cur.execute("BEGIN")  # engine 设成自动提交的，不写这句锁会马上放掉
    for limit in ("idle_in_transaction_session_timeout", "lock_timeout", "statement_timeout"):
        cur.execute(f"SET LOCAL {limit} = 0")  # 步骤做得再久，也不能被库断开连接、丢了锁
    return f"SELECT pg_try_advisory_xact_lock({LOCK})", f"SELECT pg_advisory_xact_lock({LOCK})"


def _mysql_lock(cur: Any) -> tuple[str, str]:
    cur.execute(f"SET SESSION wait_timeout = {YEAR}")  # 同上，闲着也不能被断开
    name = "CONCAT('eavekit ', LEFT(SHA2(DATABASE(), 256), 40))"  # 这种锁整台服务器共用，要分清是哪个库
    return f"SELECT GET_LOCK({name}, 0)", f"SELECT GET_LOCK({name}, {YEAR})"


def upgrade(engine: Engine, plugins: Sequence[Plugin], extra: Collection[MetaData], start: bool, failed: Callable[[Plugin, Exception], None] | None = None,
            skip: Container[str] = ()) -> None:
    """给了 failed，一个插件的升级没成就告诉它，接着做别的；不给就直接抛错。skip 随时可能变多，在里面的不做。"""
    _warn_sqlite(engine)
    sql.ready(engine)
    with _alone(engine):
        _upgrade(engine, plugins, extra, start, failed, skip)


def _upgrade(engine: Engine, plugins: Sequence[Plugin], extra: Collection[MetaData], start: bool, failed: Callable[[Plugin, Exception], None] | None,
             skip: Container[str]) -> None:
    now = look(engine, plugins, extra)
    for m in (meta, *([sql.locks_meta] if sql.is_mysql(engine) else []), *extra):
        if any(t.name not in now.tables for t in m.tables.values()):
            m.create_all(engine)
    bad = set[str]()

    @contextmanager
    def one(p: Plugin) -> Iterator[None]:
        try:
            yield
        except Exception as e:
            if failed is None:
                raise
            bad.add(p.name)
            failed(p, e)

    for p in plugins:
        if p.name not in skip:
            with one(p):
                _tables(engine, p, now)
    with Session(engine) as db:
        for p in plugins:
            if p.name in bad or p.name in skip:  # 它要用的那个没升成，它的步骤也不能做，更不能记成做过
                continue
            with one(p):
                _steps(db, p, now, start)


def _tables(engine: Engine, p: Plugin, now: Now) -> None:
    if p.metadata is None:
        return
    if is_new(now, p):
        return _install(engine, p, now)
    tables, columns = lacking(now, p.metadata)
    if tables or columns:  # 只加列也要走一遍：新列用到的枚举类型是这里建的
        p.metadata.create_all(engine)
        _add(engine, columns)


def _steps(db: Session, p: Plugin, now: Now, start: bool) -> None:
    for m in steps(now, p, start)[0]:
        key = f"{p.name}:{m.key}"
        try:
            m.run(db)
            db.execute(insert(done).values(key=key))
            db.commit()
        except Exception:
            db.rollback()
            raise
        log.info("迁移 %s 完成", key)


def _install(engine: Engine, p: Plugin, now: Now) -> None:
    """新装的插件：先把步骤记成做过，再按最新结构建表，免得把历史步骤重做一遍。"""
    assert p.metadata is not None
    with engine.begin() as conn:
        # 先记再建：SQLite 建表不一定能撤回，建到一半断了，下次照样只缺表
        for m in p.migrations:
            if not m.new_site:
                conn.execute(insert(done).values(key=f"{p.name}:{m.key}"))
                now.done.add(f"{p.name}:{m.key}")
        p.metadata.create_all(conn)


def add_columns(engine: Engine, metadata: MetaData) -> list[str]:
    """老库补上新加的列。新列必须可空或带 server_default，改类型、改名用 Migration 写。"""
    insp = inspect(engine)
    return _add(engine, [c for t in metadata.sorted_tables for have in [{c["name"] for c in insp.get_columns(t.name)}] for c in t.columns if c.name not in have])


def _add(engine: Engine, columns: Sequence[Column]) -> list[str]:
    prep, added = engine.dialect.identifier_preparer, []
    for col in columns:
        if not col.nullable and col.server_default is None:
            raise KitError(T("kit.column.added", table=col.table.name, column=col.name))
        if col.unique or col.index or col.foreign_keys:
            log.warning("补上了列 %s.%s，但唯一、索引和外键不会跟着补，要写一个 Migration", col.table.name, col.name)
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE {prep.format_table(col.table)} ADD COLUMN {CreateColumn(col).compile(dialect=engine.dialect)}"))
        added.append(f"{col.table.name}.{col.name}")
    return added
