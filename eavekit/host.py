"""宿主要实现的接口。插件只通过它用登录、权限、数据库和设置，不知道宿主是哪个站点。"""

from collections.abc import Iterable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Person:
    id: int
    name: str
    active: bool = True


class Host:
    # 站点提供了哪些可选能力，插件在 needs 里写要用哪些，缺了启动时就报错：
    #   machine  会来领活的节点，见 machine()
    #   step_up  敏感操作前重新验证身份，见 step_up()
    #   people   按编号查人、按权限找人，见 people()、who_can()、person()
    #   storage  给插件一个放文件的目录，见 data_dir()
    capabilities: frozenset[str] = frozenset()

    def engine(self) -> Engine:
        raise NotImplementedError

    def session(self) -> AbstractContextManager[Session]:
        """接口以外的地方用的会话，比如迁移。"""
        raise NotImplementedError

    def background(self) -> AbstractContextManager[Session]:
        """后台线程和长任务用的会话。站点有单独的连接池就给那个，免得和接口抢连接。"""
        return self.session()

    def db(self) -> Any:
        """接口参数的默认值，也就是 Depends(...)，给出一个会话。

        插件自己提交，提交之后可以再抛错，已提交的要留得住：不要把整个请求包在一个大事务里。
        接口结束时没提交的改动丢掉。"""
        raise NotImplementedError

    def user(self, *perms: str) -> Any:
        """接口参数的默认值：当前登录的人；写了权限时要全都有，否则回 403。

        插件只用返回对象的 id，整数且不会变，其余当成不透明的，原样传回 can、audit、step_up。"""
        raise NotImplementedError

    def short_user(self, *perms: str) -> Any:
        """和 user 一样，但查完就把数据库连接还回去，给长轮询这类挂很久的接口用。"""
        return self.user(*perms)

    def machine(self) -> Any:
        """接口参数的默认值：给出一个函数 check(name)，确认来的是登记过的节点，不是就抛 HTTPException。"""
        raise NotImplementedError

    def can(self, user: Any, perm: str) -> bool:
        """只有自己用的站点直接返回 True。"""
        raise NotImplementedError

    def setting(self, key: str, default: Any = None) -> Any:
        """读一项设置的当前值。

        插件随时会调，也可能正开着事务，所以要从内存里读，不能在这里连数据库。"""
        return default

    def client_ip(self, request: Any) -> str:
        return request.client.host if request.client else ""

    def audit(self, db: Session, user: Any, action: str, target: str = "", detail: str = "", request: Any = None) -> None:
        """记一条操作记录，跟着调用方的事务一起提交。站点没有操作记录就什么也不做。"""

    def notify(self, db: Session, user_ids: Iterable[int], kind: str, title: str, body: str = "", link: str = "") -> None:
        """给人发通知，跟着调用方的事务一起提交。站点没有通知就什么也不做。"""

    def step_up(self, db: Session, request: Any, user: Any, what: str) -> None:
        """敏感操作前调用：最近验证过就放行，否则抛异常让前端先验证。用到的插件必须在 needs 里写 step_up。"""
        raise NotImplementedError

    def people(self, db: Session, ids: Iterable[int]) -> dict[int, Person]:
        raise NotImplementedError

    def who_can(self, db: Session, perm: str) -> list[int]:
        """有这个权限、没停用的人的编号。"""
        raise NotImplementedError

    def person(self, db: Session, id: int) -> Any:
        """把编号换成和 user() 给出的一样的人，好拿去问 can。停用的、没有的返回空。

        给没有登录的入口用，例如点了邮件里签过名的按钮。只说明是谁，不说明他登录了。"""
        raise NotImplementedError

    def acting(self, user: Any) -> AbstractContextManager[None]:
        """with host.acting(user)：里面的改动和操作记录记在这个人名下，出来就恢复。没有这种记录的站点什么也不做。"""
        return nullcontext()

    def page(self, path: str) -> str:
        """站点里一个页面的完整网址，给邮件和推送用。path 以 / 开头，不含站点加的前缀。"""
        raise NotImplementedError

    def api(self, path: str) -> str:
        """插件自己一个接口的完整网址，例如 /notes/3。前缀由站点补上。"""
        raise NotImplementedError

    def data_dir(self, plugin: str) -> Path:
        """这个插件专用的目录，已经建好。"""
        raise NotImplementedError

    def release(self, db: Session) -> None:
        """要等很久的外部调用之前，把数据库连接还回去。"""
        if db.in_transaction() and not (db.new or db.dirty or db.deleted):
            db.commit()

