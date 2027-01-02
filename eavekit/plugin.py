"""插件的写法：继承 Plugin，声明自己有什么，框架负责接上。"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from fastapi import APIRouter
from sqlalchemy import MetaData
from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from .kit import Kit


@dataclass(frozen=True)
class Permission:
    key: str
    name: str
    group: str = ""


@dataclass(frozen=True)
class Setting:
    """插件用 host.setting(key) 读。default 必须写，类型由它决定，只能是布尔、数字或文字。

    存着的值不合 choices、least、most 时，读到的是默认值；设置页存之前用 kit.clean_setting 核对。"""

    key: str
    name: str
    default: Any = None
    help: str = ""
    unit: str = ""  # 单位，只用来显示，例如「天」
    group: str = ""  # 建议放在设置页的哪一组
    choices: Sequence[Any] = ()  # 只能是这几个
    least: float | None = None
    most: float | None = None
    many: bool = False  # 用逗号隔开的多项。存的仍是一串文字，host.setting 读到的是拆好的列表
    secret: bool = False  # 保密的：页面上只显示填没填，不进日志和接口，由站点用 vault 加密存
    careful: Sequence[Any] | bool = ()  # 改成这里面的值要重新验证身份，True 是怎么改都要
    labels: Mapping[Any, str] = field(default_factory=dict, hash=False)  # choices 里的值显示成什么，没写的显示值本身。只管显示，存的、读到的都还是值


@dataclass(frozen=True)
class Migration:
    """改已有数据的一次性步骤，做过的记在 plugin_migrations 表里不再做。同一个插件的按书写顺序做。

    when="start" 的步骤旧版服务受不了，要等旧版停了再做，prepare(start=False) 会跳过它；prepare() 全都做。
    新装的站点表已经是最新结构，步骤直接记成做过；新装也要做的，例如填初始数据、从站点老表搬数据，写 new_site=True。
    run 不用自己提交：步骤和记录在同一个事务里，失败一起撤回。"""

    key: str
    run: Callable[[Session], object]
    when: Literal["migrate", "start"] = "migrate"
    new_site: bool = False


@dataclass(frozen=True)
class Task:
    """定时任务，至少隔 minutes 分钟跑一次，自己提交。名字全站唯一。"""

    name: str
    run: Callable[[Session], object] | str
    minutes: float = 1
    last: bool = False  # 排在同一轮的最后，给要等别的任务写完再发送的用
    at: str = ""  # 每天的钟点，例如 "08:00"，按 host.now() 的时间算。写了它就不看 minutes
    title: str = ""  # 给人看的名字，可以用 T() 换语言。name 存在库里，不能翻译，也不能改


@dataclass(frozen=True)
class Shown:
    """一个对象给人看的样子。gone 是取不到：对方停用了，或者出了错。"""

    title: str
    link: str = ""
    gone: bool = False


@dataclass(frozen=True)
class Kind:
    """插件有的一种对象，别的插件可以指着它，例如评论指着任务 12。键全站唯一，会存进数据库，发布后不改。

    look(db, user, 编号们) -> {编号: Shown}，只返回这个人看得到的。"""

    key: str
    name: str
    look: Callable[[Session, Any, Collection[int]], Mapping[int, Shown]] | str


@dataclass(frozen=True)
class Command:
    """命令行里的一个动作，站点把它挂成「插件名 动作」。run(args) 返回空或 0 是成功。

    options(parser) 往里加参数，parser 是 argparse 的。"""

    name: str
    help: str
    run: Callable[[Any], int | None] | str
    options: Callable[[Any], object] | str | None = None


class Plugin:
    name: str = ""  # 英文短名，全站唯一，也用作迁移记录的前缀
    title: str = ""
    about: str = ""  # 一两句简介，给人看。不写就用安装包的 description
    tags: Sequence[str] = ()  # 给人看的标签，例如 ("安全", "通知")，最多五个
    version: str = ""  # 插件自己的版本，例如 "1.2.0"
    protocol: str = ""  # 最少要哪一版插件协议，例如 "0.1"，必须写
    project: str = ""  # 自己的仓库，例如 "eavekit/eavekit-plugin-notes"，别的插件靠它认出你
    depends: Sequence[str] = ()  # 必须一起装的插件，写项目名加版本范围："eavekit/eavekit-plugin-mail >=0.2,<0.3"
    suggests: Sequence[str] = ()  # 装了更好的，写法一样，没装只提醒
    needs: Sequence[str] = ()  # 必须有的能力，站点给的见 Host.capabilities，别的插件给的见它的 provides
    uses: Sequence[str] = ()  # 有就用的能力，没有也能跑。用时现取 kit.service()，不要在 setup 里存下来
    provides: Sequence[str] = ()  # 给别人用的能力，在 setup 里 kit.provide()
    # 自己的表。不要对宿主的表建外键，只存编号，这样插件搬到别的站点也能建表
    metadata: MetaData | None = None
    permissions: Sequence[Permission] = ()
    settings: Sequence[Setting] = ()
    migrations: Sequence[Migration] = ()
    tasks: Sequence[Task] = ()
    kinds: Sequence[Kind] = ()  # 别人可以指着的对象
    commands: Sequence[Command] = ()  # 命令行里的动作
    # 往公共位置放东西：位置名 → 函数。参数由放这个位置的一方约定，例如审批页的待办、项目页的页签、监控的队列数
    # 这里和 on、after、tasks、kinds、commands 里的函数，都可以写成自己方法的名字，这样能用到 self，不用模块级的状态
    slots: Mapping[str, Callable[..., Any] | str] = {}

    # 别的插件发生了什么就跟着做：事件名 → 函数。和发出的一方在同一个事务里，出错会让对方也失败
    on: Mapping[str, Callable[..., Any] | str] = {}
    # 别的插件那边提交成功以后跟着做：事件名 → 函数。函数收到新开的会话和参数，自己提交，出错只记日志
    after: Mapping[str, Callable[..., Any] | str] = {}
    # 自己会发的事件，写成「插件名.动作」。两种都写在这里，别的插件听错名字时能查出来
    emits: Sequence[str] = ()
    # 隔几秒就来一次或挂很久的接口：成功的可以抽样或不记，出错的站点必须记。写完整地址，不能带路径参数
    polls: Sequence[str] = ()
    # 请求体特别大的接口：(方法, 地址)，上限由插件自己管
    large_bodies: Sequence[tuple[str, str]] = ()

    # 自己用 vault 封着的列：(表, 列, 用途)。站点换主密钥、换版本前，靠它把每处密文都核对一遍
    sealed: Sequence[tuple[str, str, str]] = ()
    # 它起不来就不能让后台照常开门，例如登录。站点允许跳过坏插件时才有区别，它必须依赖的跟着算
    essential: bool = False

    kit: Kit

    def setup(self, kit: Kit) -> None:
        """接上框架时调用一次，依赖的插件已经接好。要留给别的插件用的东西在这里 kit.provide。"""
        self.kit = kit

    def routers(self) -> Sequence[APIRouter]:
        return ()

    def start(self) -> None:
        """服务启动，表已经建好。"""

    def stop(self) -> None:
        """服务关闭。"""
