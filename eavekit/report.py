"""看一眼数据库：每个插件的表有多大、升级到哪、连接够不够。只读，不改库，也不执行别人给的 SQL。"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select, table, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from . import sql


@dataclass(frozen=True)
class TableSize:
    name: str
    plugin: str  # 哪个插件的。框架自己的写 eavekit，都不是的空着，多半是站点自己的，或者以前的插件留下的
    size: int | None  # 字节，含索引。空的是这种数据库看不出来
    rows: int | None  # 大约多少行


@dataclass(frozen=True)
class Database:
    kind: str  # SQLite、PostgreSQL、MySQL、MariaDB
    version: str
    size: int | None  # 整个库，字节
    tables: Sequence[TableSize]  # 大的在前
    done: dict[str, list[str]]  # 每个插件做过哪些升级步骤
    pending: list[str]  # 还差哪些升级，空的就是都做完了
    used: int | None = None  # 现在连着几条，含别的程序的。SQLite 不用数
    most: int | None = None  # 最多能连几条

    @property
    def tight(self) -> bool:
        """连接用了八成以上，再来人可能连不上。"""
        return bool(self.most and self.used is not None and self.used >= self.most * 0.8)


type Sizes = dict[str, tuple[int | None, int | None]]  # 表名: (字节, 行数)


def sizes(conn: Connection) -> Sizes:
    if conn.dialect.name == "postgresql":
        return {n: (s, r) for n, s, r in conn.execute(text(
            "SELECT c.relname, pg_total_relation_size(c.oid), GREATEST(c.reltuples, s.n_live_tup, 0)::bigint"
            " FROM pg_class c LEFT JOIN pg_stat_all_tables s ON s.relid = c.oid"
            " WHERE c.relkind IN ('r', 'p') AND c.relnamespace = current_schema()::regnamespace"))}
    if sql.is_mysql(conn):
        if not conn.dialect.is_mariadb:  # type: ignore[attr-defined]
            conn.execute(text("SET SESSION information_schema_stats_expiry = 0"))  # 不然给的是一天以内记下的
        return {n: (int(s or 0), int(r or 0)) for n, s, r in conn.execute(text(
            "SELECT table_name, data_length + index_length, table_rows FROM information_schema.tables"
            " WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'"))}
    names = conn.scalars(text("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite!_%' ESCAPE '!'")).all()
    size: dict[str, int] = {}
    try:
        with conn.begin_nested():
            size = {n: s for n, s in conn.execute(text("SELECT m.tbl_name, SUM(d.pgsize) FROM dbstat d JOIN sqlite_master m ON m.name = d.name GROUP BY m.tbl_name"))}
    except DBAPIError:
        pass  # 有的 Python 带的 SQLite 没有这张统计表
    return {n: (size.get(n), conn.scalar(select(func.count()).select_from(table(n)))) for n in names}


def about(conn: Connection) -> tuple[str, str, int | None, int | None, int | None]:
    """哪种、哪一版、整个库多大、连着几条、最多几条。平时用的账号就看得到，不用另外给权限。"""
    if conn.dialect.name == "postgresql":
        # 不从 pg_stat_activity 数：普通账号看不到别人的连接是哪一类，会数少
        version, size, used, most = conn.execute(text(
            "SELECT current_setting('server_version'), pg_database_size(current_database()),"
            " (SELECT sum(numbackends)::int FROM pg_stat_database),"
            " current_setting('max_connections')::int - current_setting('superuser_reserved_connections')::int")).one()
        # 给这个账号单独定了上限的，按它算
        mine, limit = conn.execute(text(
            "SELECT (SELECT count(*) FROM pg_stat_activity WHERE usename = current_user), rolconnlimit FROM pg_roles WHERE rolname = current_user")).one()
        if limit >= 0 and limit - mine < most - used:
            used, most = mine, limit
        return "PostgreSQL", version.split()[0], size, used, most
    if sql.is_mysql(conn):
        version, most, mine = conn.execute(text("SELECT VERSION(), @@global.max_connections, @@session.max_user_connections")).one()
        used = int(conn.execute(text("SHOW GLOBAL STATUS LIKE 'Threads_connected'")).one()[1])
        kind = "MariaDB" if "maria" in version.lower() else "MySQL"
        return kind, version.split("-")[0], None, used, min(most, mine) if mine else most
    pages, each = conn.scalar(text("PRAGMA page_count")), conn.scalar(text("PRAGMA page_size"))
    return "SQLite", conn.scalar(text("SELECT sqlite_version()")), pages * each, None, None
