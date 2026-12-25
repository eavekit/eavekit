"""把宿主和插件接在一起：检查依赖、合并接口、建表、迁移、定时任务、启停。"""

import contextvars
import logging
import math
import threading
import time
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

from fastapi import APIRouter
from fastapi import params as _params
from fastapi.dependencies.models import Dependant
from sqlalchemy import Column, DateTime, MetaData, String, Table, func, insert, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateColumn

from . import after as _after
from . import protocol
from .errors import KitError
from .host import Host
from .plugin import Permission, Plugin, Setting, Task

log = logging.getLogger("eavekit")

_meta = MetaData()
# 表名和框架叫什么无关，框架改名不用动它
_done = Table("plugin_migrations", _meta, Column("key", String(128), primary_key=True),
              Column("at", DateTime(timezone=True), server_default=func.now()))
_MISSING: Any = object()
_WORDS = {"true": True, "1": True, "on": True, "yes": True, "是": True,
          "false": False, "0": False, "off": False, "no": False, "否": False, "": False}


def public(why: str) -> Any:
    """标明这个接口不用登录谁都能调：@api.get("/x", dependencies=[public("给公开网站用")])。

    没有这个标记、又没有用 host.user() 之类认人的接口，装上时就报错，免得漏写就公开了。"""
    if not why:
        raise KitError("public 要写为什么公开")

    def mark() -> None:
        return None

    mark.why = why  # type: ignore[attr-defined]
    return _params.Depends(mark)


class _Tracked:
    """记住站点给过哪些认人的依赖，装接口时据此看出哪个接口没有认人。其余原样交给站点。"""

    def __init__(self, host: Host) -> None:
        self._host = host
        self.guards: set[Any] = set()
        self.declared: dict[str, Setting] = {}
        self._warned: set[tuple[str, str]] = set()

    def setting(self, key: str, default: Any = _MISSING) -> Any:
        """不给默认值就用声明里的。站点把设置存成文字时，按声明的默认值转类型。"""
        d = self.declared.get(key)
        if default is _MISSING:
            if d is None:
                raise KitError(f"设置 {key} 没有声明")
            default = d.default
        got = self._host.setting(key, default)
        if d is None or not isinstance(got, str):
            return got
        try:
            return _typed(d.default, got)
        except (KeyError, ValueError):
            if (key, got) not in self._warned:  # 设置每个请求都读，同一个值只记一次
                self._warned.add((key, got))
                log.warning("设置 %s 的值 %r 看不懂，用默认值", key, got)
            return d.default

    def __getattr__(self, name: str) -> Any:
        got = getattr(self._host, name)
        if name not in ("user", "short_user", "machine"):
            return got

        def guard(*args: Any) -> Any:
            dep = _checked(got(*args)) if name == "machine" else got(*args)
            self.guards.add(dep.dependency)
            return dep

        return guard


def _checked(site: Any) -> Any:
    """接口顺利跑完却没有核对过节点就报错，免得只写了参数、忘了调用。"""

    def machine(check: Any = site) -> Any:
        called = []

        def once(*args: Any, **kw: Any) -> Any:
            called.append(True)
            return check(*args, **kw)

        yield once
        if not called:
            raise KitError("节点接口没有调用 check，不知道来的是不是登记过的节点")

    return _params.Depends(machine)


def _typed(default: Any, got: str) -> Any:
    """文字转成和默认值一样的类型，看不懂就抛 KeyError 或 ValueError。"""
    if default is None or isinstance(default, str):
        return got
    word = got.strip().lower()
    if isinstance(default, bool):
        return _WORDS[word]
    if not word:
        return default  # 清空了就是没填
    n = float(word)
    if not math.isfinite(n) or isinstance(default, int) and n != int(n):
        raise ValueError(got)
    return int(n) if isinstance(default, int) else n


def _calls(d: Dependant) -> list[Any]:
    return [c for x in d.dependencies for c in (x.call, *_calls(x))]


class _NoNotify:
    """没装通知时顶上：什么也不做，返回 0，用的一方不用每次先判断装没装。"""

    def send(self, *_: Any, **__: Any) -> int:
        return 0

    def withdraw(self, *_: Any, **__: Any) -> tuple[int, int]:
        return 0, 0


_STAND_INS: dict[str, Any] = {"notify": _NoNotify()}


def _ordered(plugins: Iterable[Plugin]) -> list[Plugin]:
    by_name: dict[str, Plugin] = {}
    for p in plugins:
        if not p.name:
            raise KitError(f"{type(p).__name__} 没有写 name")
        if p.name in by_name:
            raise KitError(f"插件 {p.name} 装了两次")
        by_name[p.name] = p
    giver: dict[str, Plugin] = {}
    for p in by_name.values():
        for what in p.provides:
            if other := giver.setdefault(what, p):
                if other is not p:
                    raise KitError(f"插件 {other.name} 和 {p.name} 都提供 {what}，只能装一个")
    out: list[Plugin] = []
    state: dict[str, int] = {}

    def visit(p: Plugin) -> None:
        if state.get(p.name) == 2:
            return
        if state.get(p.name) == 1:
            raise KitError(f"插件 {p.name} 的依赖绕成了圈")
        state[p.name] = 1
        for r in p.requires:
            if r not in by_name:
                raise KitError(f"插件 {p.name} 依赖 {r}，但没有装")
            visit(by_name[r])
        for n in p.needs:
            if n in giver and giver[n] is not p:
                visit(giver[n])
        state[p.name] = 2
        out.append(p)

    for p in by_name.values():
        visit(p)
    return out


class Kit:
    def __init__(self, host: Host, plugins: Iterable[Plugin] = (), provide: Mapping[str, Any] | None = None) -> None:
        """provide 是站点自己给的能力。功能还没拆成插件时先由站点顶着，拆完换成插件，用的一方不用改。"""
        self.host: Any = _Tracked(host)
        self.public_routes: list[tuple[str, str, str]] = []  # 接口合并后才有：(方法, 地址, 为什么公开)
        self.plugins = _ordered(plugins)
        self._services: dict[str, Any] = dict(provide or {})
        self._worker: ThreadPoolExecutor | None = None
        self._worker_lock = threading.Lock()
        self._waiting = 0  # 提交后的事，还有几件没做完
        self._closed = False
        self._ran: dict[str, float] = {}
        seen: dict[str, str] = {}
        given = {what for p in self.plugins for what in p.provides}
        here = set(host.capabilities) | set(self._services)
        if both := given & here:
            raise KitError(f"{'、'.join(sorted(both))} 站点和插件都提供了，去掉一边")
        for p in self.plugins:
            if lack := [n for n in p.needs if n not in here and n not in given]:
                raise KitError(f"插件 {p.name} 要用 {'、'.join(lack)}，这个站点没有提供，也没有插件提供")
            names = [("权限", x.key) for x in p.permissions] + [("设置", x.key) for x in p.settings]
            names += [("定时任务", x.name) for x in p.tasks]
            names += [("表", t) for t in (p.metadata.tables if p.metadata is not None else ())]
            for kind, key in names:
                other = seen.setdefault(f"{kind} {key}", p.name)
                if other != p.name:
                    raise KitError(f"插件 {other} 和 {p.name} 都声明了{kind} {key}")
            if len({x.name for x in p.tasks}) != len(p.tasks):
                raise KitError(f"插件 {p.name} 有两个定时任务重名")
            protocol.check(p)
            if nobody := [n for n in p.uses if n not in here and n not in given]:
                log.info("插件 %s 有就用的 %s 没有人提供，对应的功能不会有", p.name, "、".join(nobody))
        protocol.heard(self.plugins)
        if old := [p.name for p in self.plugins if not p.protocol]:
            log.warning("插件 %s 没写协议版本，按旧写法对待", "、".join(old))
        self.host.declared = {x.key: x for x in self.settings}
        for p in self.plugins:
            before = set(self._services)
            p.setup(self)
            now = set(self._services) - before
            if p.protocol and (now != set(p.provides)):
                raise KitError(f"插件 {p.name} 声明提供 {'、'.join(p.provides) or '没有'}，实际给了 {'、'.join(sorted(now)) or '没有'}")
            for where, fn in (*p.slots.items(), *p.on.items(), *p.after.items(), *((x.name, x.run) for x in p.tasks)):
                _method(p, fn, where)  # 名字写错了，启动时就说

    # ---------------- 汇总 ----------------

    @property
    def permissions(self) -> list[Permission]:
        return [x for p in self.plugins for x in p.permissions]

    @property
    def settings(self) -> list[Setting]:
        return [x for p in self.plugins for x in p.settings]

    @property
    def tasks(self) -> list[Task]:
        return sorted((replace(x, run=_method(p, x.run, x.name)) for p in self.plugins for x in p.tasks), key=lambda x: x.last)

    @property
    def tables(self) -> list[str]:
        """框架和插件管着的表。站点自己另用 Alembic 之类的工具时，比对结构要跳过这些。"""
        return [_done.name, *(t for p in self.plugins if p.metadata is not None for t in p.metadata.tables)]

    @property
    def polls(self) -> list[str]:
        """成功的可以抽样或不记、出错的必须记的接口，也不当成慢请求。"""
        return [x for p in self.plugins for x in p.polls]

    @property
    def large_bodies(self) -> list[tuple[str, str]]:
        return [x for p in self.plugins for x in p.large_bodies]

    def router(self) -> APIRouter:
        """所有插件的接口。每个都要认人，或者用 public() 标明公开。"""
        out = APIRouter()
        self.public_routes = []
        for p in self.plugins:
            for r in p.routers():
                for route in r.routes:
                    self._check_route(p, route)
                out.include_router(r)
        return out

    def _check_route(self, p: Plugin, route: Any) -> None:
        d = getattr(route, "dependant", None)
        if d is None:
            raise KitError(f"插件 {p.name} 的 {getattr(route, 'path', route)} 看不出要不要登录，请直接写成接口")
        calls = _calls(d)
        whys = [c.why for c in calls if hasattr(c, "why")]
        if any(c in self.host.guards for c in calls):
            if whys:
                raise KitError(f"插件 {p.name} 的 {route.path} 既标了公开又要登录")
            return
        if not whys:
            raise KitError(f"插件 {p.name} 的 {route.path} 没有认人，要公开就加上 public(\"原因\")")
        for m in sorted(getattr(route, "methods", None) or ["WEBSOCKET"]):
            self.public_routes.append((m, route.path, whys[0]))

    # ---------------- 插件之间 ----------------

    def provide(self, name: str, service: Any) -> None:
        if name in self._services:
            raise KitError(f"{name} 已经有人提供了")
        self._services[name] = service

    def service(self, name: str) -> Any | None:
        """别的插件提供的能力，没装就是 None，用的一方自己决定没有时怎么办。通知是例外，没装时给一个什么也不做的。

        用时现取，不要存下来。被调用的一方不提交，由接口或定时任务提交。"""
        return self._services[name] if name in self._services else _STAND_INS.get(name)

    def has(self, name: str) -> bool:
        """这种能力装没装，站点给的也算。"""
        return name in self._services or name in self.host.capabilities

    def slot(self, name: str, *args: Any, **kw: Any) -> list[tuple[str, Any]]:
        """问一遍所有往这个位置放东西的插件，返回 [(插件名, 结果)]。一个出错只记日志，不影响别的。"""
        protocol.known("位置", protocol.SLOTS, name)
        out = []
        for p in self.plugins:
            if fn := _heard(p, "slots", name):
                try:
                    out.append((p.name, fn(*args, **kw)))
                except Exception:  # noqa: BLE001
                    log.exception("插件 %s 的 %s 出错", p.name, name)
        return out

    def ask(self, db: Session, name: str, *args: Any) -> tuple[list[tuple[str, Any]], list[str]]:
        """和 slot 一样问一遍，另外告诉你哪些插件出错了：([(插件名, 结果)], [出错的插件名])。分得清「没有」和「没取到」。

        每个插件收到 (db, 参数...)，各在一个保存点里，出错的撤回自己那段，不影响别的。"""
        protocol.known("位置", protocol.SLOTS, name)
        out, failed = [], []
        for p in self.plugins:
            if fn := _heard(p, "slots", name):
                try:
                    with db.begin_nested():
                        got = fn(db, *args)
                    out.append((p.name, got))
                except Exception:  # noqa: BLE001
                    log.exception("插件 %s 的 %s 出错", p.name, name)
                    failed.append(p.name)
        return out, failed

    def emit(self, event: str, *args: Any) -> None:
        """告诉别的插件发生了什么，例如文件的正文变了。按安装顺序调用，出错直接抛给调用方。"""
        protocol.known("事件", protocol.EVENTS, event, self.plugins)
        for p in self.plugins:
            if fn := _heard(p, "on", event):
                fn(*args)

    def after(self, db: Session, event: str, *args: Any, wait: bool = False) -> None:
        """这次事务提交成功以后才告诉别人，例如刷新页面。跟着保存点走，保存点撤回就作废。

        每个听的函数收到新开的会话，自己提交；出错只记日志，不影响别的。参数只能是数字、文字、布尔和空，不能是表对象。
        默认另找时间做，不拖慢这次回应。wait=True 在提交那一刻做完再往下走，用于「说撤下了就要真的撤下」。
        同一次提交里，同样的事件和参数只做一次。
        进程中途退出，没做的就丢了。不能丢的，在自己的表里记下还没做，由定时任务补。"""
        protocol.known("提交后的事件", protocol.AFTER, event, self.plugins)
        if bad := [a for a in args if a is not None and not isinstance(a, bool | int | float | str)]:
            raise TypeError(f"提交后的事件只能带数字、文字、布尔和空，不能带 {type(bad[0]).__name__}，传它的编号")

        def tell() -> None:
            for p in self.plugins:
                if fn := _heard(p, "after", event):
                    try:
                        with self.host.background() as mine:
                            fn(mine, *args)
                    except Exception:  # noqa: BLE001
                        log.exception("插件 %s 处理 %s 出错", p.name, event)

        around = contextvars.copy_context()  # 换了线程也知道是谁、哪个请求引起的
        _after.later(db, (event, wait, *((type(a), a) for a in args)), tell if wait else lambda: self._later(lambda: around.run(tell)))

    def _later(self, run: Any) -> None:
        def one() -> None:
            try:
                run()
            finally:
                with self._worker_lock:
                    self._waiting -= 1

        with self._worker_lock:
            if self._closed:
                log.warning("服务正在关闭，提交后的一件事没有做")
                return
            if self._worker is None:
                self._worker = ThreadPoolExecutor(1, thread_name_prefix="eavekit-after")  # 一个线程，保住先后
            self._waiting += 1
            self._worker.submit(one)

    def settle(self) -> None:
        """等提交后的事都做完，包括做的过程中又冒出来的。关闭时用，测试里也用。"""
        while True:
            with self._worker_lock:
                worker, waiting = self._worker, self._waiting
            if worker is None or not waiting:
                return
            worker.submit(lambda: None).result()

    # ---------------- 表和迁移 ----------------

    def prepare(self, start: bool = True, engine: Engine | None = None) -> None:
        """建表、补列、做迁移。可以在服务启动时做，也可以只在命令行做，服务启动时改用 check()。

        engine 给有权改表结构的另一个账号的连接，不给就用站点平时的。
        start=False 跳过 when="start" 的步骤，用在旧版服务还没停、新版就先升级的时候。"""
        eng = engine or self.host.engine()
        have = set(inspect(eng).get_table_names())
        _meta.create_all(eng)
        for p in self.plugins:
            _install(eng, p, have)
            if p.metadata is not None:
                p.metadata.create_all(eng)
                add_columns(eng, p.metadata)
        with Session(eng) as db:
            done = set(db.scalars(select(_done.c.key)))
            for p in self.plugins:
                for m in p.migrations:
                    key = f"{p.name}:{m.key}"
                    if key in done:
                        continue
                    if m.when == "start" and not start:
                        break  # 后面的可能要在它之后做，一起留到启动时
                    try:
                        m.run(db)
                        db.execute(insert(_done).values(key=key))
                        db.commit()
                    except Exception:
                        db.rollback()
                        raise
                    log.info("迁移 %s 完成", key)

    def pending(self) -> list[str]:
        """还差哪些升级，空的就是都做完了。只读，不改库。"""
        eng = self.host.engine()
        insp = inspect(eng)
        have = set(insp.get_table_names())
        out = []
        for p in self.plugins:
            for table in p.metadata.sorted_tables if p.metadata is not None else ():
                if table.name not in have:
                    out.append(f"缺表 {table.name}")
                    continue
                cols = {c["name"] for c in insp.get_columns(table.name)}
                out += [f"缺列 {table.name}.{c.name}" for c in table.columns if c.name not in cols]
        done: set[str] = set()
        if _done.name in have:
            with eng.connect() as conn:
                done = set(conn.scalars(select(_done.c.key)))
        return out + [f"没做步骤 {k}" for p in self.plugins for m in p.migrations if (k := f"{p.name}:{m.key}") not in done]

    def check(self) -> None:
        """服务启动时核对库升级过没有，没有就报错，不去改库。"""
        if lack := self.pending():
            raise KitError("数据库还没升级，先运行升级命令：" + "，".join(lack))

    # ---------------- 运行 ----------------

    def start(self) -> None:
        self._closed = False
        for p in self.plugins:
            p.start()

    def stop(self) -> None:
        self.settle()  # 先做完再停，听的一方还开着
        for p in reversed(self.plugins):
            try:
                p.stop()
            except Exception:  # noqa: BLE001
                log.exception("插件 %s 停止时出错", p.name)
        self.settle()  # 停的时候又冒出来的
        with self._worker_lock:
            worker, self._worker, self._closed = self._worker, None, True
        if worker:
            worker.shutdown(wait=True)

    def due(self, t: Task) -> bool:
        """离上次跑够不够久；够了就算这次跑过。"""
        now = time.monotonic()
        last = self._ran.get(t.name)
        if last is not None and now - last < t.minutes * 60 - 1:
            return False
        self._ran[t.name] = now
        return True

    def run_tasks(self, db: Session) -> None:
        """到点的定时任务在当前线程里用这个会话逐个跑完。站点在自己的定时线程里调，一分钟一次。

        任务自己提交。出错由这里回滚并记日志，接着跑下一个；没提交的改动不会带到下一个任务。"""
        for t in self.tasks:
            if self.due(t):
                try:
                    t.run(db)
                except Exception:  # noqa: BLE001
                    log.exception("定时任务 %s 失败", t.name)
                finally:
                    db.rollback()


def _method(p: Plugin, fn: Any, where: str) -> Any:
    """声明里写成方法名的，换成接好 self 的方法。用的时候才换，不改插件自己的东西，所以声明也可以写成属性。"""
    if not isinstance(fn, str):
        return fn
    got = getattr(p, fn, None)
    if not callable(got):
        raise KitError(f"插件 {p.name} 的 {where} 写了方法 {fn}，但没有这个方法")
    return got


def _heard(p: Plugin, kind: str, name: str) -> Any:
    """插件在 slots、on、after 里给这个名字登记的函数，没有就是空。"""
    return _method(p, getattr(p, kind).get(name), name)


def _install(engine: Engine, p: Plugin, have: set[str]) -> None:
    """新装的插件，表一张都不在也没有记录：先把步骤记成做过，再按最新结构建表，免得把历史步骤重做一遍。"""
    if p.metadata is None or not p.metadata.tables or have & set(p.metadata.tables):
        return
    with engine.begin() as conn:
        if any(k.startswith(f"{p.name}:") for k in conn.scalars(select(_done.c.key))):
            return
        # 先记再建：SQLite 建表不一定能撤回，建到一半断了，下次照样只缺表
        for m in p.migrations:
            if not m.new_site:
                conn.execute(insert(_done).values(key=f"{p.name}:{m.key}"))
        p.metadata.create_all(conn)


def add_columns(engine: Engine, metadata: MetaData) -> list[str]:
    """老库补上新加的列。新列必须可空或带 server_default，改类型、改名用 Migration 写。"""
    insp, added = inspect(engine), []
    prep = engine.dialect.identifier_preparer
    for table in metadata.sorted_tables:
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in have:
                continue
            if not col.nullable and col.server_default is None:
                raise KitError(f"{table.name}.{col.name} 是后加的列，要可空或带 server_default")
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {prep.format_table(table)} ADD COLUMN "
                                  f"{CreateColumn(col).compile(dialect=engine.dialect)}"))
            added.append(f"{table.name}.{col.name}")
    return added

