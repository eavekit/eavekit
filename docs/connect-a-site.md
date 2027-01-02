# 站点怎么接

简体中文 | [English](en/connect-a-site.md)

已经有后台的站点不用重来，填几个函数，插件就能住进来。

下面从头接一个有两个人的站点：掌柜什么都能做，伙计只能看。每段都能跑，拼起来就是一个完整的站点。只有自己用的，照抄 [`examples/mysite.py`](../examples/mysite.py) 更省事。

## 1. 先把包拿进来

从插件仓库的 Releases 下载安装包，和框架的一起放进站点的 `vendor/`，核对哈希再装：

```bash
cd vendor && sha256sum -c SHA256SUMS && cd ..
pip install vendor/*.whl
```

几个仓库都有 `SHA256SUMS`，把里面的行合到一个文件里。整个 `vendor/` 提交进站点仓库，服务器上就不用另外的账号。这些包不在 PyPI 和 npm 上，不要写 `pip install eavekit-notes`，那边同名的包不是我们的。

## 2. 写一个 Host

```python
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import Body, Depends, FastAPI, Header, HTTPException
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select
from sqlalchemy.orm import Session

from eavekit import Host, Kit, fit, i18n

log = logging.getLogger(__name__)
engine = fit(create_engine("sqlite:///shop.db"))
mine = MetaData()
accounts = Table("accounts", mine, Column("id", Integer, primary_key=True), Column("key", String(40), unique=True),
                 Column("perms", String(200), nullable=False, server_default=""))
stored = Table("site_settings", mine, Column("key", String(80), primary_key=True), Column("value", String(400)))
settings: dict[str, str] = {}


def one_db():
    with Session(engine) as db:
        yield db


def one_user(x_key: str = Header(""), db: Session = Depends(one_db)):
    me = db.execute(select(accounts).where(accounts.c.key == x_key)).one_or_none()
    if me is None:
        raise HTTPException(401, "请先登录")
    return me


class Shop(Host):
    def engine(self):
        return engine

    def session(self):
        return Session(engine)

    def db(self):
        return Depends(one_db)

    def user(self, *perms):
        def allowed(me=Depends(one_user)):
            if not all(self.can(me, p) for p in perms):
                raise HTTPException(403, "这个你不能做")
            return me

        return Depends(allowed)

    def can(self, user, perm):
        return user.perms == "*" or perm in user.perms.split()

    def setting(self, key, default=None):
        return settings.get(key, default)
```

真的站点把 `one_user` 换成自己的登录，请求头里放一个口令只是为了好懂。

- `db()` 和 `user()` 要用**同一个**取会话的函数，这里都是 `one_db`。不然一个请求占两个连接，人一多就互相等。
- `user()` 给出的对象要有 `id`，是不会变的整数。其余的插件不碰，原样传回 `can`。
- `setting()` 只读内存。它随时会被调，不能在里面连数据库。
- `create_engine` 外面包一层 `fit`，不然 SQLite 做到一半的事撤不干净，MySQL 不让启动。
- 用 MySQL、MariaDB 的，建库时写 `CHARACTER SET utf8mb4 COLLATE utf8mb4_bin`，地址写成 `mysql+pymysql://用户:密码@地址/库名?charset=utf8mb4`，要装 `pymysql`。
- 前面有反向代理的，改写 `client_ip`，不然所有人看起来都从同一个地址来。
- 服务器时区和站点不同的，改写 `now`，不然「每天早上八点」会跑在别的钟点。

别的函数都有默认做法，用到再写，见[速查](api.md#host)。

## 3. 列出插件

```python
from notes import Notes

kit = Kit(Shop(), [Notes()])
```

一个文件只放这份清单，请谁进来、送谁走，都只改这里。例子里的便签来自 [`examples/notes.py`](../examples/notes.py)，真的站点写 `from eavekit_notes import Notes`。

## 4. 建表

```python
mine.create_all(engine)
assert "建表 notes_items" in kit.plan()
kit.prepare()
assert kit.plan() == []
```

`kit.plan()` 只看不改，列出接下来要做什么，升级前先看一眼。

`kit.prepare()` 建表、补列、做升级步骤，做过的不再做。同一时间只让一个进程跑。

想让平时的数据库账号没有建表的权限，就在命令行里用另一个账号跑 `kit.prepare(engine=...)`，服务启动时只调 `kit.check()`。它只看不改，差什么就报错列出来。

## 5. 接口和定时

```python
def clock(done):
    while not done.wait(60):
        try:
            kit.tick()  # 每个任务各跑各的，慢的不耽误别的
        except Exception:
            log.exception("这一轮定时没有跑成")


@asynccontextmanager
async def life(_):
    kit.start()
    done = threading.Event()
    ticking = threading.Thread(target=clock, args=(done,), daemon=True)
    ticking.start()
    try:
        yield
    finally:
        done.set()
        kit.stop(patience=8)  # 容器默认只等 10 秒
        ticking.join(timeout=1)


app = FastAPI(lifespan=life)
app.include_router(kit.router(), prefix="/admin/api")
```

`clock` 里的 `try` 不能省。数据库断一下，线程就没了，以后都不跑，页面上还看不出来。

`kit.stop(patience=8)` 是等手上的活最多 8 秒。先停它，`tick` 就不再等，线程很快结束。任务常常要跑更久的，把容器的时限（Compose 里是 `stop_grace_period`）和 `patience` 一起放长。

现在只保证一个进程时是对的。开几个进程，定时任务会各跑一遍。

## 6. 设置页和权限页

不用自己抄一份清单，插件都报上来了：

```python
def shown(s):
    value = kit.host.setting(s.key)
    return ("已填" if value else "没填") if s.secret else value


def just_verified(me) -> bool:
    return True  # 真的站点在这里看，他是不是刚验证过身份


@app.get("/admin/settings")
def all_settings(me=kit.host.user("site:settings")):
    return [{"key": s.key, "name": s.name, "help": s.help, "unit": s.unit, "value": shown(s),
             "choices": [{"value": x, "name": s.labels.get(x, str(x))} for x in s.choices]} for s in i18n.local(kit.settings)]


@app.post("/admin/settings/{key}")
def save(key: str, value: str = Body(embed=True), me=kit.host.user("site:settings"), db: Session = Depends(one_db)):
    good, careful = kit.clean_setting(key, value)
    if careful and not just_verified(me):
        raise HTTPException(428, "先验证一下身份")
    if db.execute(stored.update().where(stored.c.key == key).values(value=str(good))).rowcount == 0:
        db.execute(insert(stored).values(key=key, value=str(good)))
    db.commit()
    settings[key] = str(good)
    return {"ok": True}


with Session(engine) as db:
    settings.update({r.key: r.value for r in db.execute(select(stored))})
```

- `kit.clean_setting` 核对范围和类型，不合要求的直接告诉填的人，例如「最多几条须为整数」。没有这个设置就回 404。
- 新的值放在请求体里，不放网址里。网址会进访问日志。
- 密码和钥匙只说填没填，不把内容还给页面。装带保密设置的插件，站点要有 `vault` 能力，存之前封起来，读进内存时再打开。
- 先提交，再改内存里的那份。存成文字没关系，读的时候会转回声明的类型。

权限页同样读 `kit.permissions`。人多、要分角色的，把 `can` 和 `who_can` 转给提供 `access` 能力的插件，再写一个 `everyone` 列出用户，约定见[协议第 9 节](../protocol/site.md#几个人用各有各的权限试用)。监控页想看定时任务跑得怎样，读 `kit.task_states`。

## 7. 开门

```python
from fastapi.testclient import TestClient

with Session(engine) as db:
    db.execute(insert(accounts), [{"key": "boss", "perms": "*"}, {"key": "helper", "perms": ""}])
    db.commit()

with TestClient(app) as web:
    boss, helper = {"x-key": "boss"}, {"x-key": "helper"}
    url, note = "/admin/api/notes", {"text": "hello"}
    assert web.post(url, json=note).status_code == 401
    assert web.post(url, json=note, headers=helper).status_code == 403
    assert web.post(url, json=note, headers=boss).json() == {"ok": True}

    assert web.get("/admin/settings", headers=helper).status_code == 403
    assert web.post("/admin/settings/notes_max", json={"value": "很多"}, headers=boss).json() == {"detail": "最多几条须为整数"}
    assert web.post("/admin/settings/notes_max", json={"value": "2"}, headers=boss).json() == {"ok": True}
    assert web.get("/admin/settings", headers=boss).json()[0]["value"] == 2
    assert web.post(url, json=note, headers=boss).json() == {"ok": False}
```

便签原来有一条，写了一条，最多两条，第三条就写不进去了。设置改完马上生效，不用重启。

## 8. 前端

```js
import { createKit } from 'eavekit-web'
import { notesPlugin } from 'eavekit-notes-web'
import Notes from './views/Notes.vue'

export const kit = createKit({
  host: { api, can, zone: 'Asia/Shanghai' },
  plugins: [notesPlugin({ blocks: [{ id: 'page', title: '便签', component: Notes, path: '/notes', fits: ['page'] }] })]
})
```

整页、侧边栏和首页上的小块都写在 `blocks` 里。用 `kit.arrange` 算出每一块在哪，`places` 里有 `page` 的交给站点的路由和侧栏。页面自己写，用自己的样式，见[做法](cookbook.md#前端让一块能放在几个地方)。`api` 和 `can` 要做到什么，见[协议第 10 节](../protocol/web.md#10-前端)。

插件的图标嵌进页面之前，用 `eavekit.icon.of(插件)` 取，它会按白名单过滤一遍。

## 命令行

插件自带的命令行动作，例如导入旧数据，挂到站点自己的命令行程序下：

```python
import argparse

parser = argparse.ArgumentParser(prog="shop")
kit.add_commands(parser.add_subparsers(required=True))
```

写成 `shop 插件名 动作`。取到 `args = parser.parse_args()` 以后，`args.run(args)` 就是去做，返回 0 或空是成功。便签没有命令，写法见[常用写法](cookbook.md#给命令行加个动作)。

## 和自己的升级工具一起用

每张表只归一边管。用 Alembic 的，让它跳过插件的表，不然自动比对会生成删表的语句：

```python
skip = set(kit.tables)


def include_name(name, type_, parent_names):
    return not (type_ == "table" and name in skip)


assert not include_name("notes_items", "table", {}) and include_name("accounts", "table", {})
```

卸掉的插件，表还在，要继续写在 `skip` 里。

## 搬进来以后走一圈

- 没登录调一遍所有接口，除了公开的都是 401。
- 打出 `kit.public_routes` 看一遍，公开的都该公开吗？
- 用 `kit.polls` 和 `kit.large_bodies` 调整日志和请求大小的限制。
- 把每个插件单独去掉，都能启动。
- 只给一个数据库连接，把页面点一遍，没有卡住的。
- 从备份恢复一次，插件的数据也在。
