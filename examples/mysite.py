"""最小的站点，插件从安装包来。不知道有哪些插件，只看环境变量里的清单。

pip install --find-links vendor eavekit-notes uvicorn
EAVE_PLUGINS=eavekit_notes:Notes uvicorn mysite:app

登录是假的：请求头 x-key 写 owner 就算站长。真的站点见 docs/connect-a-site.md。
"""

import importlib
import os

from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from eavekit import Host, Kit

engine = create_engine(os.environ.get("EAVE_DB", "sqlite:///site.db"))


class Me:
    id = 1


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
        def who(x_key: str = Header("")):
            if x_key != "owner":
                raise HTTPException(401, "请先登录")
            return Me()

        return Depends(who)

    def can(self, user, perm):
        return True


def load(line: str):
    module, _, name = line.strip().partition(":")
    return getattr(importlib.import_module(module), name)()


kit = Kit(Site(), [load(x) for x in os.environ.get("EAVE_PLUGINS", "").split(",") if x.strip()])
kit.prepare()
app = FastAPI()
app.include_router(kit.router(), prefix="/api")
