# 怎么写一个插件

简体中文 | [English](en/write-a-plugin.md)

盖一间「茶水间」：谁喝了几杯，记一笔。规矩以[协议](../PROTOCOL.md)为准，这里走一遍先后，指出容易绊脚的地方。

## 1. 想清楚再动土

拿掉它，剩下的还能正常用吗？它有自己的数据或页面吗？会不会有别的站点要用，或者需要单独开关？两个以上答「是」，就值得单独盖一间。

先把[说明](plugin-readme.md)里的「做什么」「依赖」「数据表」写出来。写不清楚，多半是没拆对。

## 2. 从模板搬砖

打开[插件模板](https://github.com/eavekit/eavekit-plugin-template)，点 **Use this template**，仓库叫 `eavekit-plugin-drinks`，克隆下来：

```bash
python rename.py drinks 茶水间
pip install vendor/*.whl
pip install --find-links vendor -e '.[dev]'
pytest && (cd web && node --test)
```

短名 `drinks` 会写进权限、设置、表名和接口地址，发布后不能改，想好再起。

```text
README.md       介绍和说明，打开仓库就看见
eavekit_drinks/
  __init__.py   插件的类，只放声明和接线
  store.py      表和升级步骤
  service.py    真正做事的函数，不认识 HTTP，不提交
  icon.svg      图标，可以没有
tests/          每个插件都要过的几条，已经写好
web/            前端一半
docs/           头图和长文
vendor/         框架的安装包
```

以后别的插件要用你的小对象，再加一个 `api.py`，它是唯一允许别人引用的文件。

## 3. 打地基：表

```python
# eavekit_drinks/store.py
from sqlalchemy import Column, Date, Integer, MetaData, String, Table

meta = MetaData()
cups = Table(
    "drinks_cups",
    meta,
    Column("id", Integer, primary_key=True),
    Column("owner", Integer, nullable=False, index=True),
    Column("day", Date, nullable=False),
    Column("what", String(40), nullable=False),
)
```

- 用自己的 `MetaData()`，表名以短名开头。
- 指着别人的东西只存编号，不建外键，这样搬到哪个站点都能住。
- 第一版不用写升级步骤，框架照着定义建表。以后要改表，看[怎么升级](upgrade.md)。

## 4. 砌墙：做事的函数

```python
# eavekit_drinks/service.py
from datetime import date

from eavekit import Refuse
from sqlalchemy import delete, func, insert, select

from .store import cups


def drink(db, owner: int, what: str, most: int) -> int:
    had = db.scalar(select(func.count()).select_from(cups).where(cups.c.owner == owner, cups.c.day == date.today()))
    if had >= most:
        raise Refuse(f"今天喝了 {had} 杯了，歇歇吧", 409)
    db.execute(insert(cups).values(owner=owner, day=date.today(), what=what[:40]))
    return had + 1


def wash(db) -> None:
    db.execute(delete(cups).where(cups.c.day < date.today()))
```

业务上做不成就抛 `Refuse`，那句话会原样给人看。这里不提交，由接口和定时任务提交，别的插件才能放心地在自己的事务里调它。

## 5. 上梁：声明和接口

```python
# eavekit_drinks/__init__.py
from eavekit import Permission, Plugin, Setting, Task
from fastapi import APIRouter, Body

from . import service, store


class Drinks(Plugin):
    name = "drinks"
    title = "茶水间"
    about = "记今天喝了几杯，喝多了劝一句"
    tags = ("生活",)
    version = "0.1.0"
    protocol = "0.1"
    metadata = store.meta
    permissions = (Permission("drinks:pour", "倒一杯", "茶水间"),)
    settings = (Setting("drinks_max", "一天最多几杯", 3, "到了就劝你歇歇"),)
    tasks = (Task("洗杯子", "wash", minutes=60),)

    def wash(self, db):
        service.wash(db)
        db.commit()

    def routers(self):
        host = self.kit.host
        api = APIRouter(prefix="/drinks")

        @api.post("")
        def pour(what: str = Body(embed=True), me=host.user("drinks:pour"), db=host.db()):
            cups = service.drink(db, me.id, what, host.setting("drinks_max"))
            db.commit()
            return {"cups": cups}

        return [api]
```

`tasks` 里写方法的名字就行，框架用的时候会接好 `self`。服务一启动就会先跑一遍，所以洗的是昨天的杯子，不是所有杯子。全部能声明什么，见[速查](api.md#plugin)。

## 6. 住进去试试

```python
from eavekit import Kit
from eavekit_drinks import Drinks
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mysite import Site

kit = Kit(Site(), [Drinks()])
kit.prepare()
app = FastAPI()
app.include_router(kit.router())
owner = TestClient(app, headers={"x-key": "owner"})

tea = {"what": "龙井"}
assert [owner.post("/drinks", json=tea).json() for _ in range(3)] == [{"cups": 1}, {"cups": 2}, {"cups": 3}]
assert owner.post("/drinks", json={"what": "咖啡"}).json() == {"detail": "今天喝了 3 杯了，歇歇吧"}
assert TestClient(app).post("/drinks", json=tea).status_code == 401
```

`mysite` 是 [`examples/mysite.py`](../examples/mysite.py)，一个只有一位站长的小站点。

## 容易绊脚的地方

| 忘了 | 会怎样 |
|---|---|
| `db.commit()` | 接口说成功，数据没存上 |
| `host.user()` 或 `public("原因")` | 启动时报错，说哪个接口没有认人 |
| 只查了能不能进，没查这一条是不是他的 | 别人改得了他的东西。框架看不出来，要靠测试 |
| 正文放进请求体，例如 `Body(embed=True)` | 写在网址里的内容会进访问日志 |
| 等外部服务之前 `host.release(db)` | 连接占着不还，人多时大家一起等 |
| 用了 `host.db()` 又开 `host.session()` | 一个请求占两个连接，会互相等死 |
| 新加的列可空，或带 `server_default` | 老站点升级时报错 |

## 找邻居帮忙

不要直接引用别的插件的代码，说「我要什么」就好：

| 想 | 用 |
|---|---|
| 用别人的功能，例如寄信、存文件 | [能力](cookbook.md#用别人的功能) |
| 把自己的东西放进别人的页面 | [位置](cookbook.md#往公共位置放东西) |
| 别人那边发生了什么，跟着做 | [事件](cookbook.md#跟着别人做) |
| 提交成功以后再做，例如刷新页面 | [`kit.after`](cookbook.md#提交成功以后再做) |
| 只有这个站点知道的事 | 先用设置和能力；实在不行，做成插件类的参数 |

## 前端一半

只给逻辑，不带样式。页面由站点写，所以同一个插件住进哪家，就长成哪家的样子。

```js
import { definePlugin } from 'eavekit-web'

export const drinksPlugin = ({ blocks = [] } = {}) => definePlugin({ name: 'drinks', protocol: '0.1', blocks })

export const createDrinks = ({ api }) => ({
  pour: async what => (await api.post('/drinks', { what })).cups
})
```

除了单独一页，还能在侧边栏、首页、弹窗、顶栏这些地方放一块，见[让一块能放在几个地方](cookbook.md#前端让一块能放在几个地方)。

## 交房之前

1. [说明](plugin-readme.md)写好，图标照[画法](icons.md)来一个。
2. [测试](test-a-plugin.md)写够：谁能进，谁进不来，装上、升级、停了再开。
3. 要和别的插件一起装的，写 `project`、`depends` 和 `suggests`，见[协议第 3 节](../protocol/plugin.md#依赖别的插件试用)。
4. 想能在后台里点一下就装，照[协议第 14 节](../protocol/package.md#想能在后台安装插件要这样写试用)写。`pyproject.toml` 里要有入口点，模板已经写好：

   ```toml
   [project.entry-points."eavekit.plugins"]
   drinks = "eavekit_drinks:Drinks"
   ```

5. [发版](release.md)。
