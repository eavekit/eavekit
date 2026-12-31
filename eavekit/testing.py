"""测试用的假站点，插件不用各抄一份。只在测试里引用，要另外装 httpx。

    from eavekit import testing

    @pytest.fixture
    def lab(tmp_path):
        with testing.lab(tmp_path, Notes()) as it:
            yield it

    def test_who_can_write(lab):
        assert lab.client().post("/notes").status_code == 401
        assert lab.client("").post("/notes").status_code == 403
        assert lab.client("notes:edit").post("/notes", json={"text": "x"}).status_code == 200

默认用 SQLite；环境变量 EAVEKIT_TEST_DB 指到 PostgreSQL、MySQL 或 MariaDB 的空库就换成它，会清空那个库。
自己建 engine 的测试，开头调 wipe(engine) 清空。
"""

import os
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from .errors import KitError
from .host import Host, Person, unsaved
from .kit import Kit
from .plugin import Plugin
from .sql import fit, wipe


@dataclass(frozen=True)
class Me:
    """登录的人：请求头 x-can 写着有哪些权限，x-id 是编号。"""

    id: int = 1
    perms: frozenset[str] = frozenset()


class Site(Host):
    """只有一条数据库连接：一个请求占了两条就会卡住，测试里马上能发现。"""

    strict = True  # 正式站点里只记日志的，这里报错

    def __init__(self, folder: Path, capabilities: Iterable[str] = ()) -> None:
        self.capabilities = frozenset(capabilities)
        self.folder = Path(folder)
        self.stored: dict[str, Any] = {}  # 设置的值
        self.persons: dict[int, Person] = {1: Person(1, "站长")}
        self.grants: dict[int, set[str]] = {}  # who_can 和 person 用：谁有哪些权限
        self.audits: list[tuple[int | None, str, str, str]] = []  # (谁, 做什么, 对象, 细节)
        self.notices: list[tuple[list[int], str, str]] = []  # (给谁, 种类, 标题)
        self.verified = True  # 改成假，step_up 就不放行
        self.clock: datetime | None = None  # 写上就停在这个时候，要带时区
        url = os.environ.get("EAVEKIT_TEST_DB") or f"sqlite:///{self.folder / 'test.db'}"
        self._engine = fit(create_engine(url, poolclass=QueuePool, pool_size=1, max_overflow=0, pool_timeout=3))
        wipe(self._engine)

    def engine(self) -> Engine:
        return self._engine

    def session(self) -> Session:
        return Session(self._engine)

    def db(self) -> Any:
        def get() -> Iterator[Session]:
            with self.session() as db:
                yield db

        return Depends(get)

    def user(self, *perms: str) -> Any:
        def who(x_can: str | None = Header(None), x_id: int = Header(1)) -> Me:
            if x_can is None:
                raise HTTPException(401, "请先登录")
            me = Me(x_id, frozenset(x_can.split()))
            if set(perms) - me.perms:
                raise HTTPException(403, "没有权限")
            return me

        return Depends(who)

    def machine(self) -> Any:
        def get(x_machine: str = Header("")) -> Any:
            def check(name: str) -> None:
                if not name or name != x_machine:
                    raise HTTPException(401, "不是登记过的节点")

            return check

        return Depends(get)

    def can(self, user: Any, perm: str) -> bool:
        return perm in user.perms

    def setting(self, key: str, default: Any = None) -> Any:
        return self.stored.get(key, default)

    def now(self) -> datetime:
        return self.clock or super().now()

    def audit(self, db: Session, user: Any, action: str, target: str = "", detail: str = "", request: Any = None) -> None:
        self.audits.append((getattr(user, "id", None), action, target, detail))

    def notify(self, db: Session, user_ids: Iterable[int], kind: str, title: str, body: str = "", link: str = "") -> None:
        self.notices.append((list(user_ids), kind, title))

    def step_up(self, db: Session, request: Any, user: Any, what: str) -> None:
        if not self.verified:
            raise HTTPException(428, "请先验证身份")

    def people(self, db: Session, ids: Iterable[int]) -> dict[int, Person]:
        return {i: self.persons[i] for i in ids if i in self.persons}

    def everyone(self, db: Session, find: str = "", skip: int = 0, limit: int = 50) -> list[Person] | None:
        return [p for _, p in sorted(self.persons.items()) if find in p.name][skip:skip + limit]

    def who_can(self, db: Session, perm: str) -> list[int]:
        return [i for i, p in self.persons.items() if p.active and perm in self.grants.get(i, ())]

    def person(self, db: Session, id: int) -> Any:
        p = self.persons.get(id)
        return Me(id, frozenset(self.grants.get(id, ()))) if p and p.active else None

    def page(self, path: str) -> str:
        return f"https://site.test{path}"

    def api(self, path: str) -> str:
        return f"https://site.test/api{path}"

    def data_dir(self, plugin: str) -> Path:
        here = self.folder / "data" / plugin
        here.mkdir(parents=True, exist_ok=True)
        return here

    def release(self, db: Session) -> None:
        if unsaved(db):
            raise KitError("还有没提交的改动就去等外面：先 db.commit()，再 host.release(db)")
        super().release(db)


@dataclass
class Lab:
    site: Site
    kit: Kit
    app: FastAPI = field(default_factory=FastAPI)

    def client(self, can: str | None = None, id: int = 1, **headers: str) -> Any:
        """can 是空格隔开的权限；不写就是没登录，空文字是登录了但什么权限也没有。"""
        from fastapi.testclient import TestClient

        return TestClient(self.app, headers={**({} if can is None else {"x-can": can, "x-id": str(id)}), **headers})


@contextmanager
def lab(folder: Path, *plugins: Plugin, capabilities: Iterable[str] = (), provide: Mapping[str, Any] | None = None,
        site: Site | None = None) -> Iterator[Lab]:
    """装上插件、建好表、开起来，用完关掉。要改假站点的，自己写一个 Site 的子类传进来。"""
    here = site or Site(folder, capabilities)
    try:
        kit = Kit(here, plugins, provide)
        kit.prepare()
        out = Lab(here, kit)
        out.app.include_router(kit.router())
        kit.start()
        try:
            yield out
        finally:
            kit.stop()
    finally:
        here.engine().dispose()
