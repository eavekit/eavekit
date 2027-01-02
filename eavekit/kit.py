"""把宿主和插件接在一起：检查依赖、合并接口、建表、迁移、定时任务、启停。"""

import contextvars
import logging
import re
import time
from collections.abc import Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, replace
from typing import Any

from fastapi import APIRouter, Depends
from fastapi import params as _params
from fastapi.dependencies.models import Dependant
from sqlalchemy import MetaData
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection
from starlette.routing import compile_path

from . import after as _after
from . import i18n, merge, protocol, report, settings, sql, tables, wants
from .cache import Memory
from .errors import KitError, Refuse
from .host import Host
from .jobs import Jobs, Line, TaskState
from .plugin import Permission, Plugin, Setting, Shown, Task

log = logging.getLogger("eavekit")
T = i18n.of("eavekit")

_MISSING: Any = object()
_CLEANUP = (".purged", ".disabled")
_BLANK = re.compile(r"\{[^}]*\}")  # 地址里的参数，叫什么名字都算一样
_PARAM = re.compile(r"\{[^}:]*(?::([a-z]+))?\}")
# 试着填进参数里的，要没人会拿来当地址，不然会碰巧和别人写死的那一段一样
_TRY = {"int": "918273645", "float": "918273645", "uuid": "9e1f3c52-7b0d-4c6a-8f24-d3a5b1e60798"}
_CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def public(why: str) -> Any:
    """标明这个接口不用登录谁都能调：@api.get("/x", dependencies=[public("给公开网站用")])。

    没有这个标记、又没有用 host.user() 之类认人的接口，装上时就报错，免得漏写就公开了。"""
    if not why:
        raise KitError(T("kit.public.why"))

    def mark() -> None:
        return None

    mark.why = why  # type: ignore[attr-defined]
    return _params.Depends(mark)


class _Tracked:
    """记住站点给过哪些认人的依赖，装接口时据此看出哪个接口没有认人。其余原样交给站点。"""

    def __init__(self, host: Host) -> None:
        self._host = host
        self.guards: set[Any] = set()
        self.service: Any = None  # 接好以后是 kit.service
        self.declared: dict[str, Setting] = {}
        self._warned: set[tuple[str, str]] = set()

    def setting(self, key: str, default: Any = _MISSING) -> Any:
        """不给默认值就用声明里的。站点把设置存成文字时，按声明的默认值转类型。"""
        d = self.declared.get(key)
        if default is _MISSING:
            if d is None:
                raise KitError(T("kit.setting.undeclared", key=key))
            default = d.default
        got = self._host.setting(key, default)
        if d is None:
            return got
        try:
            return settings.read(d, got)
        except (KeyError, ValueError):
            instead = settings.fallback(d)
            if (key, str(got)) not in self._warned:  # 设置每个请求都读，同一个值只记一次
                self._warned.add((key, str(got)))
                log.warning("设置 %s 的值 %s 无法识别或不符合要求，已改用 %r", key, "（保密）" if d.secret else repr(got), instead)
            return instead

    def _notify(self, db: Session, user_ids: Iterable[int], kind: str, title: str, body: str = "", link: str = "") -> None:
        """能换语言的通知，按每个人选的语言分开发。普通文字原样交给站点。"""
        send, have = self._host.notify, self._host.languages
        if not isinstance(title, i18n.Text) and not isinstance(body, i18n.Text):
            return send(db, user_ids, kind, title, body, link)
        ids, groups = list(dict.fromkeys(user_ids)), dict[str, list[int]]()
        chosen = self._host.languages_of(db, ids)
        for i in ids:
            groups.setdefault(i18n.near(chosen.get(i) or "", have) or have[0], []).append(i)
        for lang, some in groups.items():
            send(db, some, kind, i18n.local(title, lang), i18n.local(body, lang), link)

    def __getattr__(self, name: str) -> Any:
        got = getattr(self._host, name)
        if name == "audit" and type(self._host).audit is Host.audit and self.service:  # 站点没写，装了防护插件的就由它记
            return getattr(self.service("safety"), "audit", None) or got
        if name == "notify" and tuple(self._host.languages) not in ((), (i18n.SOURCE,)):  # 只开英文的也要换
            return self._notify
        if name not in ("user", "short_user", "machine"):
            return got

        def guard(*args: Any) -> Any:
            try:
                dep = _checked(got(*args)) if name == "machine" else got(*args)
            except Exception as e:
                e.eavekit_site = True  # type: ignore[attr-defined]  # 站点自己的函数坏了，不能怪正在合接口的插件
                raise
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
            raise KitError(T("kit.machine.unchecked"))

    return _params.Depends(machine)


def _calls(d: Dependant) -> list[Any]:
    return [c for x in d.dependencies for c in (x.call, *_calls(x))]


class _NoNotify:
    """没装通知时顶上：什么也不做，返回 0，用的一方不用每次先判断装没装。"""

    def send(self, *_: Any, **__: Any) -> int:
        return 0

    def withdraw(self, *_: Any, **__: Any) -> tuple[int, int]:
        return 0, 0


_STAND_INS: dict[str, Any] = {"notify": _NoNotify()}


def _ordered(plugins: Iterable[Plugin], replace: Mapping[str, str], forced: Collection[str], waived: set[str]) -> list[Plugin]:
    plugins = list(plugins)
    by_name: dict[str, Plugin] = {}
    for p in plugins:
        if not p.name:
            raise KitError(T("kit.name.none", type=type(p).__name__))
        if p.name in by_name:
            raise KitError(T("kit.name.twice", name=p.name))
        by_name[p.name] = p
    giver: dict[str, Plugin] = {}
    for p in by_name.values():
        for what in p.provides:
            if other := giver.setdefault(what, p):
                if other is not p:
                    raise KitError(T("kit.provides.both", a=other.name, b=p.name, what=what))
    depends = wants.check(plugins, replace, forced, waived)
    out: list[Plugin] = []
    state: dict[str, int] = {}

    def visit(p: Plugin) -> None:
        if state.get(p.name) == 2:
            return
        if state.get(p.name) == 1:
            raise KitError(T("kit.depends.circle", name=p.name), p.name)
        state[p.name] = 1
        for r in depends[p.name]:
            visit(by_name[r])
        for n in p.needs:
            if n in giver and giver[n] is not p:
                visit(giver[n])
        state[p.name] = 2
        out.append(p)

    for p in by_name.values():
        visit(p)
    return out


@dataclass(frozen=True)
class Broken:
    """没启动的插件。why 能给人看；because 是因为哪个插件没启动才连带的。"""

    plugin: Plugin
    why: str
    because: str = ""


def _meant(e: BaseException) -> str:
    """启动和升级时抛的，特意用 T() 写给人看的原因才照着显示。别的话里可能带着连接地址，只写类型。"""
    return e.why if isinstance(e, KitError) and isinstance(e.why, i18n.Text) else ""


GUARDS = frozenset({"login", "safety", "access"})  # 守门的能力：提供它们的坏了，后台不能照常开门，也不许强制加载


def _vital(plugins: list[Plugin], replace: Mapping[str, str], skippable: Collection[str]) -> set[str]:
    """不能跳过的，和它们必须依赖的。"""
    by, giver = {p.name: p for p in plugins}, {what: p.name for p in plugins for what in p.provides}
    projects = {p.project: p.name for p in plugins if p.project}
    for name in skippable:
        if name in by and (kept := GUARDS & set(by[name].provides)):
            raise KitError(T("kit.guard.skip", name=name, what=sorted(kept)))
    out, todo = set[str](), [p.name for p in plugins if p.name not in skippable and (p.essential or GUARDS & set(p.provides))]
    while todo:
        if (name := todo.pop()) in out or name not in by:
            continue
        out.add(name)
        p = by[name]
        todo += [giver.get(n, "") for n in p.needs]
        try:
            todo += [projects.get(replace.get(w.project, w.project), "") for w in wants.of(p, "depends")]
        except KitError:
            pass  # 写错了，接的时候会报
    return out


class Kit:
    task_threads = 2  # kit.tick() 同时最多跑几个定时任务，每个占一条数据库连接

    def __init__(self, host: Host, plugins: Iterable[Plugin] = (), provide: Mapping[str, Any] | None = None, replace: Mapping[str, str] | None = None,
                 *, tolerate: bool = False, skippable: Collection[str] = (), force: Mapping[str, str] | None = None) -> None:
        """provide 是站点自己给的能力。功能还没拆成插件时先由站点顶着，拆完换成插件，用的一方不用改。

        replace 是站点指定用别的插件顶替某个依赖：{项目名: 另一个项目名}，自己用 provide 给的写 "site"。
        tolerate 为真时，坏了的插件跳过，写在 broken 里，依赖它的一起不启动；essential 的和它依赖的照样报错。
        skippable 是站点说了可以跳过的 essential 插件。force 是强制加载：{插件名: "插件版本@框架版本"}，只放过版本对不上。"""
        self.tolerate = tolerate
        self.broken: dict[str, Broken] = {}  # 没启动的插件，按发现的先后
        self._given, self.forced = dict(provide or {}), set[str]()
        self.replace, self._force = dict(replace or {}), dict(force or {})
        every, vital = list(plugins), set[str]()
        if tolerate:
            vital = _vital(every, self.replace, skippable)
        self._essential = vital
        self._stand_ins = {**_STAND_INS, "cache": Memory()}
        while True:
            try:
                return self._assemble(host, [p for p in every if p.name not in self.broken])
            except KitError as e:
                p = next((p for p in every if p.name == e.plugin), None)
                if not tolerate or p is None or p.name in vital or p.name in self.broken:
                    raise
                if p.name in self._begun:  # setup 做到一半的，把开了的关掉
                    self._quietly_stop(p)
                self.broken[p.name] = Broken(p, e.why, self._because(e.lacks))
                log.error("插件 %s 没有启动，跳过：%s", p.name, e, exc_info=e.__cause__)
                if len(self.broken) == len(every):
                    raise KitError(T("kit.none.started", why=e.why)) from e

    def _because(self, lacks: str) -> str:
        """缺的这样东西，是不是哪个没启动的插件给的。"""
        return next((b.plugin.name for b in self.broken.values() if lacks and lacks in (b.plugin.name, b.plugin.project, *b.plugin.provides)), "")

    @contextmanager
    def _blame(self, p: Plugin, what: str) -> Iterator[None]:
        """这一段里出的错算在它头上。允许跳过时，别的异常也换成 KitError，给人看的只有类型，细节在日志里。"""
        try:
            yield
        except KitError as e:
            e.plugin = "" if e.clash or hasattr(e, "eavekit_site") else p.name
            raise
        except Exception as e:
            if not self.tolerate or hasattr(e, "eavekit_site"):
                raise
            raise KitError(T("kit.failed", name=p.name, what=what, error=type(e).__name__), p.name) from e

    def _is_forced(self, p: Plugin) -> bool:
        if p.name in self._force and (kept := GUARDS & set(p.provides)):
            raise KitError(T("kit.guard.force", name=p.name, what=sorted(kept)))
        return self._force.get(p.name) == f"{p.version}@{protocol.VERSION}"

    def _assemble(self, host: Host, plugins: list[Plugin]) -> None:
        self.host: Any = _Tracked(host)
        self.host.service = self.service
        self.public_routes: list[tuple[str, str, str]] = []  # 接口合并后才有：(方法, 地址, 为什么公开)
        self.forced, self._begun = set(), set[str]()
        self.plugins = _ordered(plugins, self.replace, [p.name for p in plugins if self._is_forced(p)], self.forced)
        self._services: dict[str, Any] = dict(self._given)
        self._owners: dict[str, Plugin] = {}
        self._sent: dict[str, str] = {}  # 事件 → 头一次是怎么发的，发错了边的提醒过没有也看它
        self._stopped = False  # 已经停过了，再停就不再叫插件
        self._setting_up: Plugin | None = None  # 正在接上的那个
        self._line, self._jobs = Line(), Jobs(self)
        self._handed: dict[str, list[tuple[APIRouter, list[Any]]]] = {}  # 插件 → 它交来的，和当时里面有哪些
        self._paths: dict[tuple[str, str], tuple[str, str]] = {}  # (方法, 去掉参数名的地址) → (插件, 原来的地址)
        seen: dict[str, str] = {}
        given = {what for p in self.plugins for what in p.provides}
        here = set(host.capabilities) | set(self._services)
        if both := given & here:
            raise KitError(T("kit.provides.site", what=sorted(both)))
        for p in self.plugins:
            with self._blame(p, "check"):
                if lack := [n for n in p.needs if n not in here and n not in given]:
                    raise KitError(T("kit.needs.none", name=p.name, what=lack), p.name, lack[0])
                names = [(T("kit.kind.permission"), x.key) for x in p.permissions] + [(T("kit.kind.setting"), x.key) for x in p.settings]
                names += [(T("kit.kind.task"), x.name) for x in p.tasks]
                names += [(T("kit.kind.object"), x.key) for x in p.kinds]
                names += [(T("kit.kind.table"), t) for t in (p.metadata.tables if p.metadata is not None else ())]
                for kind, key in names:
                    other = seen.setdefault(f"{kind} {key}", p.name)
                    if other != p.name:
                        raise KitError(T("kit.declared.both", a=other, b=p.name, kind=kind, key=key), clash=True)
                for table, column, _ in p.sealed:
                    if p.metadata is None or table not in p.metadata.tables or column not in p.metadata.tables[table].c:
                        raise KitError(T("kit.sealed.column", name=p.name, table=table, column=column))
                if p.sealed and "vault" not in p.needs:
                    raise KitError(T("kit.sealed.vault", name=p.name))
                if len({x.name for x in p.tasks}) != len(p.tasks):
                    raise KitError(T("kit.task.twice", name=p.name))
                if bad := [x.at for x in p.tasks if x.at and not _CLOCK.fullmatch(x.at)]:
                    raise KitError(T("kit.task.clock", name=p.name, at=bad[0]))
                for x in p.settings:
                    settings.check(p.name, x)
                    if x.secret and "vault" not in here | given:
                        raise KitError(T("kit.setting.vault", name=p.name, key=x.key), p.name, "vault")
                if protocol.check(p, self._is_forced(p)):
                    self.forced.add(p.name)
                if nobody := [n for n in p.uses if n not in here and n not in given and n != "cache"]:
                    log.info("插件 %s 有就用的 %s 没有人提供，对应的功能不会有", p.name, "、".join(nobody))
                if lost := wants.lacking(p, self.plugins, self.replace):
                    log.info("插件 %s 建议一起装的：%s。不装也能用", p.name, "；".join(lost))
        protocol.heard(self.plugins)
        self.host.declared = {x.key: x for x in self.settings}
        for p in self.plugins:
            self._begun.add(p.name)
            with self._blame(p, "setup"):
                before = set(self._services)
                self._setting_up = p
                p.setup(self)
                self._setting_up = None
                now = set(self._services) - before
                if now != set(p.provides):
                    raise KitError(T("kit.provides.other", name=p.name, said=list(p.provides) or T("kit.nothing"), given=sorted(now) or T("kit.nothing")))
                for where, fn in (*p.slots.items(), *p.on.items(), *p.after.items(), *((x.name, x.run) for x in p.tasks), *((x.key, x.look) for x in p.kinds),
                                  *((x.name, f) for x in p.commands for f in (x.run, x.options) if f)):
                    _method(p, fn, where)  # 名字写错了，启动时就说
        if self.forced:
            log.warning("强制加载着 %s，版本并没有对上", "、".join(sorted(self.forced)))

    # ---------------- 汇总 ----------------

    @property
    def permissions(self) -> list[Permission]:
        return [x for p in self.plugins for x in p.permissions]

    @property
    def settings(self) -> list[Setting]:
        return [x for p in self.plugins for x in p.settings]

    @property
    def tasks(self) -> list[Task]:
        return self._tasks(self.plugins)

    def _tasks(self, plugins: Iterable[Plugin]) -> list[Task]:
        return sorted((replace(x, run=_method(p, x.run, x.name)) for p in plugins for x in p.tasks), key=lambda x: x.last)

    @property
    def _every(self) -> list[Plugin]:
        """接上的，和没接上的。没接上的，表和数据都还在。"""
        return [*self.plugins, *(b.plugin for b in self.broken.values() if b.plugin not in self.plugins)]

    @property
    def tables(self) -> list[str]:
        """框架和插件管着的表。站点自己另用 Alembic 之类的工具时，比对结构要跳过这些。"""
        ours = [tables.meta, *([sql.locks_meta] if sql.is_mysql(self.host.engine()) else []), *self._extra]
        return [t for m in ours for t in m.tables] + [t for p in self._every if p.metadata is not None for t in p.metadata.tables]

    @property
    def _extra(self) -> list[MetaData]:
        """有写了固定钟点的任务，才要记它做到哪天的表。"""
        return [tables.clock_meta] if any(t.at for p in self.plugins for t in p.tasks) else []

    @property
    def sealed(self) -> list[tuple[str, str, str]]:
        """插件用 vault 封着的列：(表, 列, 用途)，没接上的插件也在内。"""
        return [x for p in self._every for x in p.sealed]

    @property
    def polls(self) -> list[str]:
        """成功的可以抽样或不记、出错的必须记的接口，也不当成慢请求。"""
        return [x for p in self.plugins for x in p.polls]

    @property
    def large_bodies(self) -> list[tuple[str, str]]:
        return [x for p in self.plugins for x in p.large_bodies]

    def router(self) -> APIRouter:
        """所有插件的接口。每个都要认人，或者用 public() 标明公开。没启动的插件，接口回 503。

        只合这时候已经有的。插件以后再往自己的 APIRouter 里加，不会打得开，启动时还会报错。"""
        # 站点的 user() 可能要问登录插件，所以等 Kit 建好、站点来要的时候才合
        def gate(name: str) -> Any:
            def closed() -> None:
                if name in self.broken:
                    raise Refuse(T("plugin.stopped"), 503)

            return Depends(closed)

        async def speak(asked: HTTPConnection) -> None:  # 要写成 async，同步的在别的线程里跑，定下的语言带不回来
            i18n.use(i18n.pick(asked.headers.get("accept-language", ""), self.host.languages))

        out = APIRouter(dependencies=[Depends(speak)])
        self.public_routes = []
        for p in self.plugins:
            before = dict(self._paths), list(self.public_routes)
            try:
                with self._blame(p, "routes"):
                    given = list(p.routers())
                    self._handed[p.name] = [(r, merge.held(r)) for r in given]
                    mine = [merge.frozen(r) for r in given]
                    for r in mine:
                        if any(merge.aside(x) for x in merge.every(r)):
                            raise KitError(T("kit.route.frontend", name=p.name))
                        for route in merge.flat(r):
                            self._check_route(p, route)
            except KitError as e:
                if not self.tolerate or not e.plugin:
                    raise
                self._paths, self.public_routes = before
                if p.name not in self.broken:  # 早就坏了的，接口合不出来就算了，合得出来的回 503
                    self._break(p, e.why, e.__cause__)
                continue
            for r in mine:
                out.include_router(r, dependencies=[gate(p.name)] if self.tolerate else [])
        self._check_hidden()
        here = {path for _, path in self._paths.values()}
        for p in self.live():
            if lost := sorted({*p.polls, *(path for _, path in p.large_bodies)} - here):
                log.warning("插件 %s 的 polls 或 large_bodies 写了没有的地址 %s，日志和大小限制不会照它做", p.name, "、".join(lost))
        return out

    def _late(self, p: Plugin) -> KitError | None:
        """合完以后又加的没核对过，也打不开。不报错的话，插件的人会以为加上了。"""
        for r, had in self._handed.get(p.name, []):
            if late := [x for x in merge.held(r) if not any(x is y for y in had)]:
                where = getattr(late[0], "path", None) or T("kit.page")
                return KitError(T("kit.route.late", name=p.name, where=where), p.name)
        return None

    def _check_hidden(self) -> None:
        """前面的插件地址写得太宽，会把后面插件的接口接走。"""
        before: dict[str, list[tuple[str, str, Any]]] = {}
        for (method, _), (name, path) in self._paths.items():
            asked = _PARAM.sub(lambda m: _TRY.get(m[1], "~eave~"), path)  # 随便填一个参数，看谁来接
            wide = before.setdefault(method, [])
            for other, theirs, rule in wide:
                if other != name and rule.match(asked):
                    raise KitError(T("kit.route.wide", a=other, wide=theirs, b=name, path=path), clash=True)
            if "{" in path:
                wide.append((name, path, compile_path(path)[0]))

    def _check_route(self, p: Plugin, route: Any) -> None:
        d = getattr(route, "dependant", None)
        if d is None:
            raise KitError(T("kit.route.unclear", name=p.name, path=getattr(route, "path", route)))
        for m in getattr(route, "methods", None) or ["WEBSOCKET"]:
            owner, _ = self._paths.setdefault((m, _BLANK.sub("{}", route.path)), (p.name, route.path))
            if owner != p.name:
                raise KitError(T("kit.route.both", a=owner, b=p.name, method=m, path=route.path), clash=True)
        calls = _calls(d)
        whys = [c.why for c in calls if hasattr(c, "why")]
        if any(c in self.host.guards for c in calls):
            if whys:
                raise KitError(T("kit.route.mixed", name=p.name, path=route.path))
            return
        if not whys:
            raise KitError(T("kit.route.open", name=p.name, path=route.path))
        for m in sorted(getattr(route, "methods", None) or ["WEBSOCKET"]):
            self.public_routes.append((m, route.path, whys[0]))

    # ---------------- 现在开着哪些 ----------------
    # 能随时开关插件的站点，改写下面两个就行。用的时候才问，不存下来

    def live(self) -> list[Plugin]:
        """现在开着的插件，默认就是全部。位置、事件、定时任务、对象种类、收声明和命令行只找它们；
        权限、设置、表、升级、核对和接口仍然管全部的。

        停用的插件，接口照样能调，框架不拦，站点要自己回 503。
        开关的那一刻，站点自己调它的 start 或 stop；服务启动和关闭时，框架只管当时开着的。"""
        return [p for p in self.plugins if p.name not in self.broken] if self.broken else self.plugins

    def gives(self, name: str) -> bool:
        """这种能力现在有没有。谁提供的问 self.owner(name)。"""
        who = self.owner(name)
        return (name in self._services or name in self.host.capabilities) and (who is None or who.name not in self.broken)

    def owner(self, name: str) -> Plugin | None:
        """这种能力是哪个插件给的，站点给的和没有的是空。"""
        return self._owners.get(name)

    # ---------------- 插件之间 ----------------

    def provide(self, name: str, service: Any) -> None:
        if name in self._services:
            raise KitError(T("kit.provided", what=name))
        self._services[name] = service
        if self._setting_up is not None:
            self._owners[name] = self._setting_up

    def service(self, name: str) -> Any | None:
        """别的插件提供的能力，没装就是 None，用的一方自己决定没有时怎么办。例外有两样：没装通知给一个什么也不做的，没装缓存给一个放在内存里的。

        用时现取，不要存下来。被调用的一方不提交，由接口或定时任务提交。"""
        return self._services[name] if name in self._services and self.gives(name) else self._stand_ins.get(name)

    def has(self, name: str) -> bool:
        """这种能力装没装，站点给的也算。"""
        return self.gives(name)

    def slot(self, name: str, *args: Any, **kw: Any) -> list[tuple[str, Any]]:
        """问一遍所有往这个位置放东西的插件，返回 [(插件名, 结果)]。一个出错只记日志，不影响别的。

        第一个参数是数据库会话时，每个插件各在一个保存点里，出错的撤回自己那段。"""
        protocol.known(T("kit.kind.slot"), protocol.SLOTS, name)
        db = args[0] if args and isinstance(args[0], Session) else None
        out = []
        for p in self.live():
            if fn := _heard(p, "slots", name):
                try:
                    with db.begin_nested() if db is not None else nullcontext():
                        got = fn(*args, **kw)
                    out.append((p.name, got))
                except Exception:  # noqa: BLE001
                    log.exception("插件 %s 的 %s 出错", p.name, name)
        return out

    def ask(self, db: Session, name: str, *args: Any) -> tuple[list[tuple[str, Any]], list[str]]:
        """和 slot 一样问一遍，另外告诉你哪些插件出错了：([(插件名, 结果)], [出错的插件名])。分得清「没有」和「没取到」。

        每个插件收到 (db, 参数...)，各在一个保存点里，出错的撤回自己那段，不影响别的。"""
        protocol.known(T("kit.kind.slot"), protocol.SLOTS, name)
        out, failed = [], []
        for p in self.live():
            if fn := _heard(p, "slots", name):
                try:
                    with db.begin_nested():
                        got = fn(db, *args)
                    out.append((p.name, got))
                except Exception:  # noqa: BLE001
                    log.exception("插件 %s 的 %s 出错", p.name, name)
                    failed.append(p.name)
        if name == "monitor.checks" and self.broken:  # 有插件没启动，不能只在插件页等人看到
            out.append(("eavekit", {f"eavekit {n}"[:80]: b.why for n, b in self.broken.items()}))
        return out, failed

    def look(self, db: Session, user: Any, kind: str, ids: Iterable[int]) -> dict[int, Shown]:
        """问这种对象的几个编号给这个人看是什么样，返回 {编号: Shown}。看不到的不在里面。

        对方没装或停用了，给「已停用的内容」；它出了错，给「暂时取不到」。两种的 gone 都是真，不影响你这边的页面。"""
        ids = list(dict.fromkeys(ids))
        for p in self.live():
            for k in p.kinds:
                if k.key == kind:
                    if not ids:
                        return {}
                    try:
                        with db.begin_nested():
                            return i18n.local({i: x for i, x in _method(p, k.look, kind)(db, user, ids).items() if i in ids})
                    except Exception:  # noqa: BLE001
                        log.exception("插件 %s 看 %s 出错", p.name, kind)
                        return dict.fromkeys(ids, Shown(i18n.local(T("shown.failed")), gone=True))
        return dict.fromkeys(ids, Shown(i18n.local(T("shown.off")), gone=True))

    def collect(self, name: str) -> list[tuple[Plugin, Any]]:
        """收各个插件在同名属性里声明的东西，例如 collect("notices")，返回 [(插件, 一项)]，没写的跳过。

        有 key 的，两项一样就报错。里面写成方法名的函数，用 kit.method(插件, 名字) 换。"""
        out: list[tuple[Plugin, Any]] = []
        seen: dict[str, str] = {}
        for p in self.live():
            for x in getattr(p, name, None) or ():
                if key := getattr(x, "key", None):
                    if key in seen:
                        raise KitError(T("kit.collect.both", a=seen[key], b=p.name, what=name, key=key))
                    seen[key] = p.name
                out.append((p, x))
        return out

    def method(self, p: Plugin, fn: Any) -> Any:
        """声明里写成方法名的，换成接好 self 的方法；本来就是函数的原样返回。"""
        return _method(p, fn, T("kit.declared"))

    def _hint_side(self, event: str, how: str) -> None:
        """登记错了边的永远收不到，两种都发的说不清算哪种。

        发的时候才知道，这时报错会让发的一方也做不成，所以正式的站点只记一次日志，测试的假站点里报错。"""
        def say(e: KitError) -> None:
            if self.host.strict:
                raise e
            log.warning("%s", e)

        if self._sent.get(event) in (how, "both"):
            return
        both, self._sent[event] = event in self._sent, "both" if event in self._sent else how
        if both:
            return say(KitError(T("kit.event.both", event=event)))
        right, wrong = ("on", "after") if how == "emit" else ("after", "on")
        if deaf := [p.name for p in self.plugins if event in getattr(p, wrong) and event not in getattr(p, right)]:
            say(KitError(T("kit.event.side", event=event, how=how, names=deaf, wrong=wrong, right=right)))

    def emit(self, event: str, *args: Any) -> None:
        """告诉别的插件发生了什么，例如文件的正文变了。按安装顺序调用，出错直接抛给调用方。

        清理类的，名字以 .purged、.disabled 结尾，停用的插件也要听，不然重新打开时会留着失效的编号。"""
        protocol.known(T("kit.kind.event"), protocol.EVENTS, event, self.plugins)
        self._hint_side(event, "emit")
        for p in (p for p in self.plugins if p.name not in self.broken) if event.endswith(_CLEANUP) else self.live():
            if fn := _heard(p, "on", event):
                fn(*args)

    def after(self, db: Session, event: str, *args: Any, wait: bool = False) -> None:
        """这次事务提交成功以后才告诉别人，例如刷新页面。跟着保存点走，保存点撤回就作废。

        每个听的函数收到新开的会话，自己提交；出错只记日志，不影响别的。参数只能是数字、文字、布尔和空，不能是表对象。
        默认另找时间做，不拖慢这次回应。wait=True 在提交那一刻做完再往下走，用于「说撤下了就要真的撤下」。
        同一次提交里，同样的事件和参数只做一次。
        进程中途退出，没做的就丢了。不能丢的，在自己的表里记下还没做，由定时任务补。"""
        protocol.known(T("kit.kind.after"), protocol.AFTER, event, self.plugins)
        if bad := [a for a in args if a is not None and not isinstance(a, bool | int | float | str)]:
            raise TypeError(f"提交后的事件只能带数字、文字、布尔和空，不能带 {type(bad[0]).__name__}，传它的编号")
        self._hint_side(event, "after")

        def tell() -> None:
            for p in self.live():
                if fn := _heard(p, "after", event):
                    try:
                        with self.host.background() as mine:
                            fn(mine, *args)
                    except Exception:  # noqa: BLE001
                        log.exception("插件 %s 处理 %s 出错", p.name, event)

        around = contextvars.copy_context()  # 换了线程也知道是谁、哪个请求引起的
        _after.later(db, (event, wait, *((type(a), a) for a in args)), tell if wait else lambda: self._line.add(event, lambda: around.run(tell)))

    def settle(self) -> None:
        """等提交后的事都做完，包括做的过程中又冒出来的。关闭时用，测试里也用。"""
        self._line.settle()

    # ---------------- 表和迁移 ----------------

    def prepare(self, start: bool = True, engine: Engine | None = None) -> None:
        """建表、补列、做迁移。可以在服务启动时做，也可以只在命令行做，服务启动时改用 check()。

        engine 给有权改表结构的另一个账号的连接，不给就用站点平时的。
        start=False 跳过 when="start" 的步骤，用在旧版服务还没停、新版就先升级的时候。

        允许跳过坏插件时，一个没升成也接着升别的，必须依赖它的不升，做完再抛 KitError。"""
        bad: list[str] = []

        def failed(p: Plugin, e: Exception) -> None:
            self._break(p, _meant(e) or T("kit.failed.upgrade", name=p.name, error=type(e).__name__), e)
            bad.append(p.name)

        tables.upgrade(engine or self.host.engine(), self.plugins, self._extra, start, failed if self.tolerate else None, self.broken)
        if bad:  # 别的都升好了，但升级命令要让人和脚本看得出没有全成
            raise KitError(T("kit.upgrade.part", names=bad))

    def _break(self, p: Plugin, why: str, cause: BaseException | None = None) -> None:
        """接好以后才坏的：不拆，只当它没开着，依赖它的也一起。不能跳过的照样抛错。"""
        if p.name in self._essential:
            raise KitError(T("kit.essential", name=p.name, why=why), p.name) from cause
        log.error("插件 %s 没有启动，跳过：%s", p.name, why, exc_info=cause)
        self.broken[p.name] = Broken(p, why)
        for other in self.plugins:
            if other.name not in self.broken and self._leans_on(other, p):
                self._break(other, T("kit.failed.along", name=other.name, other=p.name))
                self.broken[other.name] = replace(self.broken[other.name], because=p.name)

    def _leans_on(self, p: Plugin, other: Plugin) -> bool:
        """p 没有 other 就不能工作。"""
        asked = {self.replace.get(w.project, w.project) for w in wants.of(p, "depends")}
        return bool(other.project) and other.project in asked or any(self.owner(n) is other for n in p.needs)

    def plan(self, start: bool = True) -> list[str]:
        """prepare 会做什么，按先后列出来，空的就是没有要做的。只读，不改库。升级前先看一眼用。"""
        return tables.plan(tables.look(self.host.engine(), self.plugins, self._extra), self.plugins, self._extra, start)

    def pending(self) -> list[str]:
        """还差哪些升级，空的就是都做完了。只读，不改库。"""
        return tables.pending(tables.look(self.host.engine(), self.plugins, self._extra), self.plugins, self._extra)

    def database(self) -> report.Database:
        """数据库现在的样子：每个插件的表多大、升级到哪、连接够不够。只读。给后台页面和告警用，别每个请求都调。"""
        engine = self.host.engine()
        now = tables.look(engine, self.plugins, self._extra)
        whose = {t: "eavekit" for m in (tables.meta, sql.locks_meta, tables.clock_meta) for t in m.tables} | {sql.MARK: "eavekit"}
        whose |= {t: p.name for p in self._every if p.metadata is not None for t in p.metadata.tables}
        with engine.connect() as conn:
            kind, version, size, used, most = report.about(conn)
            have = [report.TableSize(n, whose.get(n, ""), s, r) for n, (s, r) in report.sizes(conn).items()]
        done: dict[str, list[str]] = {}
        for name, _, step in (k.partition(":") for k in sorted(now.done)):
            done.setdefault(name, []).append(step)
        if size is None:
            size = sum(t.size or 0 for t in have)
        have.sort(key=lambda t: (-(t.size or 0), t.name))
        return report.Database(kind, version, size, have, done, tables.pending(now, self.plugins, self._extra), used, most)

    def check(self) -> None:
        """服务启动时核对库升级过没有，没有就报错，不去改库。"""
        sql.ready(self.host.engine())
        now = tables.look(self.host.engine(), self.plugins, self._extra)
        for p in self.plugins if self.tolerate else ():
            if p.name not in self.broken and (lack := tables.pending(now, [p], [])):
                self._break(p, T("kit.failed.pending", name=p.name, steps=lack))
        if lack := tables.pending(now, [] if self.tolerate else self.plugins, self._extra):
            raise KitError(T("kit.pending", steps=lack))

    # ---------------- 运行 ----------------

    def start(self) -> None:
        """有一个起不来，就把已经开了的倒着停掉，再抛错。"""
        self._stopped = False
        self._line.open()
        self._jobs.open()
        up = []
        try:
            for p in self.live():
                if p.name in self.broken:  # 刚才前面的坏了，连带它
                    continue
                up.append(p)
                late = None
                try:
                    p.start()
                    if late := self._late(p):
                        raise late
                except Exception as e:
                    if not self.tolerate:
                        raise
                    up.remove(p)
                    self._quietly_stop(p)
                    self._break(p, late.why if late and e is late else _meant(e) or T("kit.failed.start", name=p.name, error=type(e).__name__), e)
        except Exception:
            self._stop(up, 5)
            raise

    def stop(self, patience: float = 30) -> None:
        """先做完手上的再停插件。提交后的事和定时任务加起来最多等 patience 秒，不会被卡住的一件拖着不关。

        容器多半只给 10 秒就强行关掉，要么把 patience 写小一点，要么把容器的时限放长。停过了再停，不再叫插件。"""
        plugins: list[Plugin] = []
        if not self._stopped:
            try:
                plugins = self.live()
            except Exception:  # noqa: BLE001
                log.exception("看不出哪些插件开着，全部停掉")
                plugins = self.plugins
        self._stop(plugins, patience)

    def _stop(self, plugins: list[Plugin], patience: float) -> None:
        until = time.monotonic() + patience
        self._stopped = True
        self._jobs.close(until)
        self._line.settle(until)  # 先做完再停，听的一方还开着
        for p in reversed(plugins):
            self._quietly_stop(p)
        self._line.settle(until)  # 停的时候又冒出来的
        self._line.close()

    def _quietly_stop(self, p: Plugin) -> None:
        try:
            p.stop()
        except Exception:  # noqa: BLE001
            log.exception("插件 %s 停止时出错", p.name)

    def due(self, t: Task) -> bool:
        """离上次跑够不够久，写了钟点的看今天跑过没有；够了就算这次跑过。"""
        on = self.live()
        if any(x.name == t.name for p in self.plugins if p not in on for x in p.tasks):
            return False  # 停用的插件的任务
        return self._jobs.due(t)

    def run_tasks(self, db: Session) -> None:
        """到点的定时任务在当前线程里用这个会话逐个跑完。站点在自己的定时线程里调，一分钟一次。

        任务自己提交。出错由这里回滚并记日志，接着跑下一个；没提交的改动不会带到下一个任务。"""
        self._jobs.run_all(db)

    def tick(self, patience: float = 30) -> None:
        """和 run_tasks 一样一分钟调一次，但每个任务在自己的线程里用自己的会话，慢的不耽误别的，上次没跑完的这次跳过。

        等这一轮跑完再返回，最多等 patience 秒，没跑完的留在后台接着跑。last=True 的在别的跑完或等够以后才开始。"""
        self._jobs.tick(patience)

    def wake(self, name: str) -> None:
        """马上在后台跑一次这个定时任务，不等到点，也不等它跑完。正在跑的，跑完再来一次。

        提交以后再调，不然它看不到你刚写的。停用的插件的任务不跑。"""
        self._jobs.wake(name)

    @property
    def task_states(self) -> list[TaskState]:
        """每个定时任务最近什么时候跑的、多久、出没出错，给监控页用。"""
        return self._jobs.states()

    # ---------------- 给站点用的 ----------------

    def clean_setting(self, key: str, value: Any) -> tuple[Any, bool]:
        """设置页存之前调用：返回（该存的值，要不要先重新验证身份）。不合要求就抛 Refuse，原因能直接给人看。"""
        if key not in self.host.declared:
            raise Refuse(T("setting.none", key=key), 404)
        s = self.host.declared[key]
        got = settings.clean(s, value)
        return got, settings.is_careful(s, got)

    def add_commands(self, parsers: Any) -> None:
        """把各插件的命令行动作挂上去。parsers 是站点的 parser.add_subparsers() 给的。

        挂好以后写「插件名 动作」，args.run(args) 就是去做，返回空或 0 是成功。"""
        for p in self.live():
            if p.commands:
                mine = parsers.add_parser(p.name, help=p.title).add_subparsers(required=True, metavar="动作")
                for c in p.commands:
                    one = mine.add_parser(c.name, help=c.help)
                    if c.options:
                        _method(p, c.options, c.name)(one)
                    one.set_defaults(run=_method(p, c.run, c.name))


def _method(p: Plugin, fn: Any, where: str) -> Any:
    """声明里写成方法名的，换成接好 self 的方法。用的时候才换，不改插件自己的东西，所以声明也可以写成属性。"""
    if not isinstance(fn, str):
        return fn
    got = getattr(p, fn, None)
    if not callable(got):
        raise KitError(T("kit.method.none", name=p.name, where=where, fn=fn))
    return got


def _heard(p: Plugin, kind: str, name: str) -> Any:
    """插件在 slots、on、after 里给这个名字登记的函数，没有就是空。"""
    return _method(p, getattr(p, kind).get(name), name)
