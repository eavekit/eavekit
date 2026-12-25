"""最小的插件和站点：便签。用 SQLite，数据在内存里。

装好 eavekit、fastapi、sqlalchemy、uvicorn 后，在这个文件夹里运行：uvicorn notes:app
然后打开 http://127.0.0.1:8000/docs 试。
"""
from fastapi import APIRouter, Body, Depends, FastAPI
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, delete, func, insert, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from eavekit import Host, Kit, Migration, Permission, Plugin, Setting, Task, on_sqlite, public

meta = MetaData()
notes = Table("notes_items", meta, Column("id", Integer, primary_key=True), Column("owner", Integer, nullable=False),
              Column("text", String(200), nullable=False))


def welcome(db):
    db.execute(insert(notes).values(owner=1, text="第一条便签"))


def trim(db):
    db.execute(delete(notes).where(notes.c.text == ""))
    db.commit()


class Notes(Plugin):
    name = "notes"
    title = "便签"
    about = "记几句话，随手写随手删"
    tags = ("内容", "工具")
    version = "0.1.0"
    protocol = "0.1"
    metadata = meta
    migrations = (Migration("welcome", welcome, new_site=True),)
    permissions = (Permission("notes:edit", "写便签", "便签"),)
    settings = (Setting("notes_max", "最多几条", 100, "到了就不能再写"),)
    tasks = (Task("清理空便签", trim, minutes=60),)
    polls = ("/notes/count",)

    def routers(self):
        host = self.kit.host
        api = APIRouter(prefix="/notes")

        @api.get("/count", dependencies=[public("首页显示总数，不含内容")])
        def count(db: Session = host.db()):
            return {"count": db.scalar(select(func.count()).select_from(notes))}

        @api.post("")
        def add(text: str = Body(embed=True), user=host.user("notes:edit"), db: Session = host.db()):
            if db.scalar(select(func.count()).select_from(notes)) >= host.setting("notes_max"):
                return {"ok": False}
            db.execute(insert(notes).values(owner=user.id, text=text))
            db.commit()
            return {"ok": True}

        return [api]


class Me:
    id = 1


engine = on_sqlite(create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}))


class Site(Host):
    def engine(self):
        return engine

    def session(self):
        return Session(engine)

    def db(self):
        def get():
            with Session(engine) as db:
                yield db

        return Depends(get)

    def user(self, *perms):
        return Depends(Me)  # 真的站点在这里认人：没登录 401，没权限 403

    def can(self, user, perm):
        return True


kit = Kit(Site(), [Notes()])
kit.prepare()
app = FastAPI()
app.include_router(kit.router(), prefix="/api")
