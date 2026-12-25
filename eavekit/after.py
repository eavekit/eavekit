"""提交成功以后才做的事。跟着事务走：整个撤回就都不做；保存点撤回，里面登记的一起作废。"""

from collections.abc import Callable, Hashable
from typing import Any

from sqlalchemy import event
from sqlalchemy.orm import Session

_KEY = "eavekit.after"


def _entries(db: Session) -> list[list[Any]]:
    return db.info.setdefault(_KEY, [])


def later(db: Session, key: Hashable, run: Callable[[], None]) -> None:
    """这次事务真的提交了，并且连接已经还掉以后，调用 run。同一次提交里按登记的先后，key 一样的只做头一个。"""
    if not event.contains(db, "after_transaction_end", _ended):
        event.listen(db, "after_commit", _committed)
        event.listen(db, "after_transaction_end", _ended)
    if not db.in_transaction():
        db.begin()
    _entries(db).append([db.get_nested_transaction() or db.get_transaction(), run, False, key])


def _committed(db: Session) -> None:
    """保存点和整个事务提交时都会来。保存点的并到外一层，等外面真的提交。"""
    now = db.get_nested_transaction() or db.get_transaction()
    outer = now.parent if now is not None and now.nested else None
    while outer is not None and outer.parent is not None and not outer.nested:
        outer = outer.parent
    for e in _entries(db):
        if e[0] is now:
            if outer is not None:
                e[0] = outer
            else:
                e[2] = True


def _ended(db: Session, transaction: Any) -> None:
    """这一层结束，连接已经还掉。还留在这一层、又没提交的，就是撤回了的，丢掉。"""
    mine = [e for e in _entries(db) if e[0] is transaction]
    db.info[_KEY] = [e for e in _entries(db) if e[0] is not transaction]
    done = set()  # 到这时才去重：保存点里登记过又作废的，不能把外面同样的一件也挡掉
    for _, run, committed, key in mine:
        if committed and key not in done:
            done.add(key)
            run()
