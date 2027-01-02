"""插件协议的版本，和公共位置、事件的名字。全文见接法说明。"""

import logging
import re
from collections.abc import Collection

from . import i18n
from .errors import KitError
from .plugin import Plugin

log = logging.getLogger("eavekit")
T = i18n.of("eavekit")
VERSION = "0.1.33"  # 框架自己的版本，和 pyproject.toml 一样，测试会核对
PROTOCOL = (0, 1)  # 0.x 还没稳定，小版本不同就当不兼容；1.0 起大版本变了才不兼容
SLOTS = frozenset({"approvals.pending", "approvals.mine", "approvals.history", "project.tab", "monitor.queue", "monitor.checks", "menu.badge"})
EVENTS = frozenset({"file.text", "file.replaced", "file.derived", "file.purged"})
AFTER: frozenset[str] = frozenset()  # 提交以后才发的事件，还没有公用的
HOST_ONLY = frozenset({"machine", "step_up", "people", "storage"})  # 直接用 host 上的函数，插件还不能替站点提供
COMMON = frozenset(n.split(".")[0] for n in SLOTS | EVENTS | AFTER)  # 公用的名字开头，写错了要报错
# 协议第 8 节的能力，和给人看的说法，搜索和筛选用
CAPABILITIES = {name: T(f"capability.{name}") for name in (
    "login", "visitor", "step_up", "sso", "people", "access", "contacts", "storage", "machine", "vault", "safety", "mail", "notify", "approval", "content",
    "cache", "github", "files", "files.photos", "search", "search.passages",
)}
SITE = "site."  # 只在一个站点里用的位置和事件以它开头，不核对


def known(kind: str, names: frozenset[str], name: str, own: Collection[Plugin] = ()) -> None:
    """取位置、发事件的一方把名字写错也要报错，不然登记的人都收不到，又没有提示。own 是装着的插件，它们能用「插件名.动作」。"""
    if name in names or name.startswith(SITE):
        return
    owner = next((p for p in own if name.startswith(f"{p.name}.")), None)
    if owner is None or owner.emits and name not in owner.emits:
        raise KitError(T("kit.unknown", kind=kind, name=name))


def heard(plugins: Collection[Plugin]) -> None:
    """听别的插件发的事件，名字要对得上它说会发的。那个插件没装就不查，它不发，也就不会听到。"""
    by = {p.name: p for p in plugins}
    for p in plugins:
        for name in (*p.on, *p.after):
            head = name.split(".")[0]
            owner = by.get(head)
            if owner is None and "." in name and name not in EVENTS | AFTER and not name.startswith(SITE) and head not in COMMON:
                log.info("插件 %s 要听 %s，但插件 %s 没有装，这件事不会来", p.name, name, head)
            if owner and name not in EVENTS | AFTER and name not in owner.emits and (owner is not p or owner.emits):
                raise KitError(T("kit.event.unsaid", name=p.name, event=name, owner=owner.name), p.name)


def check(p: Plugin, forced: bool = False) -> bool:
    """版本对不上、位置或事件的名字写错、还是老写法，装上时就报错。

    forced 是站点说了要强制加载：只放过协议版本对不上，返回有没有真的放过。"""
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", p.name):
        raise KitError(T("kit.name.form", name=p.name))
    if f"{p.name}." == SITE or p.name in COMMON:
        raise KitError(T("kit.name.reserved", name=p.name))
    if both := sorted(HOST_ONLY & set(p.provides)):
        raise KitError(T("kit.provides.host", name=p.name, what=both))
    if getattr(p, "requires", ()):
        raise KitError(T("kit.requires.old", name=p.name))
    if not p.protocol:
        raise KitError(T("kit.protocol.none", name=p.name, major=PROTOCOL[0], minor=PROTOCOL[1]))
    try:
        major, minor = map(int, p.protocol.split("."))
    except ValueError:
        raise KitError(T("kit.protocol.form", name=p.name, got=p.protocol)) from None
    waived = major != PROTOCOL[0] or minor > PROTOCOL[1] or major == 0 and minor != PROTOCOL[1]
    if waived and not forced:
        raise KitError(T("kit.protocol.other", name=p.name, want=p.protocol, major=PROTOCOL[0], minor=PROTOCOL[1]))
    for kind, used, known in ((T("kit.kind.slot"), p.slots, SLOTS), (T("kit.kind.event"), p.on, EVENTS), (T("kit.kind.after"), p.after, AFTER)):
        if wrong := [n for n in used if n not in known and not n.startswith(SITE) and (used is p.slots or "." not in n or n.split(".")[0] in COMMON)]:
            raise KitError(T("kit.unknown.used", name=p.name, kind=kind, names=wrong))
    if wrong := [n for n in p.emits if not n.startswith(f"{p.name}.")]:
        raise KitError(T("kit.event.others", name=p.name, names=wrong, own=p.name))
    return waived
