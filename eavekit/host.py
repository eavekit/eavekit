"""宿主要实现的接口。插件只通过它用登录、权限、数据库和设置，不知道宿主是哪个站点。"""

import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import TextClause, TextualSelect, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import FromStatement, Session

log = logging.getLogger("eavekit")
_WROTE = "eavekit.wrote"
_NOTE = re.compile(r"\s+|--[^\n]*(\n|$)|/\*.*?\*/|\(", re.S)  # 开头的空白、注释和括号
_READS = re.compile(r"(select|show|values|pragma|set)\b", re.I)
_MAYBE = re.compile(r"(with|explain)\b(?!.*\b(insert|update|delete|merge)\b)", re.I | re.S)


def _writes(statement: Any) -> bool:
    while isinstance(statement, FromStatement | TextualSelect):
        statement = statement.element
    if not isinstance(statement, TextClause):
        return bool(getattr(statement, "is_dml", False) or getattr(statement, "is_ddl", False))
    text = statement.text
    while m := _NOTE.match(text):
        text = text[m.end():]
    return not (_READS.match(text) or _MAYBE.match(text))


@event.listens_for(Session, "do_orm_execute")
def _executed(state: Any) -> None:
    """db.execute(insert(...)) 这样写的，db.new 里看不见，要自己记。"""
    if _writes(state.statement):
        state.session.info[_WROTE] = True


@event.listens_for(Session, "after_flush")
def _flushed(db: Session, _: Any) -> None:
    db.info[_WROTE] = True


@event.listens_for(Session, "after_transaction_end")
def _over(db: Session, transaction: Any) -> None:
    if transaction.parent is None:
        db.info.pop(_WROTE, None)


def unsaved(db: Session) -> bool:
    """这次事务里写过东西，还没提交。认不出的 SQL 文字算写过。"""
    return bool(db.new or db.dirty or db.deleted or db.info.get(_WROTE))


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
    languages: Sequence[str] = ("zh-CN",)  # 开着哪些语言，第一种是默认的。写法是 zh-CN、en 这样
    strict = False  # 测试的假站点是真：正式站点里只记日志的错，在那里报错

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
        """这个人有没有这个权限。一个请求里会调很多次，不要在这里连数据库，认人的时候就把权限读好放在他身上。

        只有一个人用的站点直接返回 True。"""
        raise NotImplementedError

    def setting(self, key: str, default: Any = None) -> Any:
        """读一项设置的当前值。

        插件随时会调，也可能正开着事务，所以要从内存里读，不能在这里连数据库。"""
        return default

    def now(self) -> datetime:
        """站点所在时区的现在，带时区。写了固定钟点的任务按它算；服务器时区和站点不一样时要改写。"""
        return datetime.now().astimezone()

    def client_ip(self, request: Any) -> str:
        return request.client.host if request.client else ""

    def audit(self, db: Session, user: Any, action: str, target: str = "", detail: str = "", request: Any = None) -> None:
        """记一条操作记录，跟着调用方的事务一起提交。站点没有操作记录就什么也不做。"""

    def notify(self, db: Session, user_ids: Iterable[int], kind: str, title: str, body: str = "", link: str = "") -> None:
        """给人发通知，跟着调用方的事务一起提交。站点没有通知就什么也不做。"""

    def languages_of(self, db: Session, ids: Iterable[int]) -> Mapping[int, str]:
        """这几个人各选了哪种语言，{编号: 语言}，发通知用。没选的不用给，按默认的发。"""
        return {}

    def step_up(self, db: Session, request: Any, user: Any, what: str) -> None:
        """敏感操作前调用：最近验证过就放行，否则抛异常让前端先验证。用到的插件必须在 needs 里写 step_up。"""
        raise NotImplementedError

    def people(self, db: Session, ids: Iterable[int]) -> dict[int, Person]:
        raise NotImplementedError

    def everyone(self, db: Session, find: str = "", skip: int = 0, limit: int = 50) -> list[Person] | None:
        """一页用户，给分配权限这类要挑人的页面用。站点没有写就是空，用的一方改成按编号填。

        find 是搜索的文字，空的就是全部；先后要固定，不然翻页会漏；停用的也给，active 写成假。"""
        return None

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
        """站点里一个页面的完整网址，给邮件和推送用。path 以 / 开头，不含站点加的前缀。

        站点没配网址时返回空文字，用的一方就不带链接。"""
        return ""

    def api(self, path: str) -> str:
        """插件自己一个接口的完整网址，例如 /notes/3。前缀由站点补上。"""
        raise NotImplementedError

    def data_dir(self, plugin: str) -> Path:
        """这个插件专用的目录，已经建好。"""
        raise NotImplementedError

    def release(self, db: Session) -> None:
        """要等很久的外部调用之前，把数据库连接还回去。这次事务里写过东西的不还，也不替你提交，记一条警告。

        bulk_insert_mappings、bulk_save_objects 和直接在 db.connection() 上写的看不出来，会被一起提交，先自己提交。"""
        if not db.in_transaction():
            return
        if unsaved(db):
            log.warning("还有没提交的改动，数据库连接没有还回去：先提交，再等外面", stack_info=True)
            return
        db.commit()

