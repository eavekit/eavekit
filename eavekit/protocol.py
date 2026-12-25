"""插件协议的版本，和公共位置、事件的名字。全文见接法说明。"""

from collections.abc import Collection

from .errors import KitError
from .plugin import Plugin

PROTOCOL = (0, 1)  # 0.x 还没稳定，小版本不同就当不兼容；1.0 起大版本变了才不兼容
SLOTS = frozenset({"approvals.pending", "approvals.mine", "approvals.history", "project.tab", "monitor.queue", "monitor.checks"})
EVENTS = frozenset({"file.text", "file.replaced", "file.derived", "file.purged"})
AFTER: frozenset[str] = frozenset()  # 提交以后才发的事件，还没有公用的
HOST_ONLY = frozenset({"machine", "step_up", "people", "storage"})  # 直接用 host 上的函数，插件还不能替站点提供
SITE = "site."  # 只在一个站点里用的位置和事件以它开头，不核对


def known(kind: str, names: frozenset[str], name: str, own: Collection[str] = ()) -> None:
    """取位置、发事件的一方把名字写错也要报错，不然登记的人都收不到，又没有提示。own 是装着的插件，它们能用「插件名.动作」。"""
    if name not in names and not name.startswith(SITE) and name.split(".")[0] not in own:
        raise KitError(f"不认识的{kind} {name}")


def check(p: Plugin) -> None:
    """版本对不上、位置或事件的名字写错，装上时就报错。没写版本的是旧插件，不查。"""
    if f"{p.name}." == SITE:
        raise KitError("插件不能叫 site，以它开头的名字是留给站点自己的")
    if both := sorted(HOST_ONLY & set(p.provides)):
        raise KitError(f"插件 {p.name} 不能提供 {'、'.join(both)}，这几样只能由站点提供")
    if not p.protocol:
        return
    try:
        major, minor = map(int, p.protocol.split("."))
    except ValueError:
        raise KitError(f"插件 {p.name} 的 protocol 要写成 0.1 这样，现在是 {p.protocol}") from None
    if major != PROTOCOL[0] or minor > PROTOCOL[1] or major == 0 and minor != PROTOCOL[1]:
        raise KitError(f"插件 {p.name} 要插件协议 {p.protocol}，框架现在是 {PROTOCOL[0]}.{PROTOCOL[1]}")
    for kind, used, known in (("位置", p.slots, SLOTS), ("事件", p.on, EVENTS), ("提交后的事件", p.after, AFTER)):
        own = (SITE, f"{p.name}.") if used is p.after else (SITE,)
        if wrong := [n for n in used if n not in known and not n.startswith(own)]:
            raise KitError(f"插件 {p.name} 用了不认识的{kind} {'、'.join(wrong)}")
    if wrong := [s.key for s in p.settings if not isinstance(s.default, bool | int | float | str)]:
        raise KitError(f"插件 {p.name} 的设置 {'、'.join(wrong)} 没有写默认值，或类型不对")
