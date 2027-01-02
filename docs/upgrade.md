# 怎么升级

简体中文 | [English](en/upgrade.md)

## 站点升级一个插件

1. 看这一版的更新日志：要哪一版协议，有没有升级步骤，能不能退回。
2. 备份数据库，并且真的恢复过一次。
3. 换掉 `vendor/` 里的安装包和哈希，在测试环境跑一遍。
4. `kit.plan()` 看一眼会做什么，停旧版，`kit.prepare()`，启动。`kit.check()` 不报错才算好。

不想停太久的：没有 `when="start"` 的步骤时，旧版还在跑就可以先 `kit.prepare(start=False)`，再换新版。有的话，它会留着那几步，停了旧版再跑一次 `kit.prepare()`。

**失败了**：没成的那一步已经撤回，前面成的留着，改好再跑一次，会从没成的那步接着做。SQLite 要先用 `fit(engine)` 包过才撤得回，没包的从备份恢复再来。**MySQL、MariaDB 改过的表结构撤不回来**，所以这两种升级前一定先备份。

**要退回**：只加了表和列的，直接换回旧版。删过列、改过名的，退不回去，只能从备份恢复。

## 插件作者改表

| 想改的 | 怎么写 |
|---|---|
| 加表 | 直接加进定义 |
| 加列 | 加进定义，可空或带 `server_default` |
| 加索引、改类型、搬数据 | 写一个 `Migration` |
| 删列、改名 | 分两版：先让代码不再用它，下一版再写 `Migration(..., when="start")` |

写出来是这样：

```python
from eavekit import Kit, Migration, Plugin
from sqlalchemy import Column, Integer, MetaData, String, Table, insert, select, text

from mysite import Site

meta = MetaData()
teas = Table("tea_kinds", meta, Column("id", Integer, primary_key=True), Column("name", String(40), nullable=False),
             Column("hot", Integer, nullable=False, server_default="1"))


def first_tea(db):
    db.execute(insert(teas).values(name="白开水"))


def index_name(db):
    db.execute(text("CREATE INDEX tea_kinds_name ON tea_kinds (name)"))


class Tea(Plugin):
    name = "tea"
    protocol = "0.1"
    metadata = meta
    migrations = (Migration("first", first_tea, new_site=True), Migration("index", index_name))


kit = Kit(Site(), [Tea()])
kit.prepare()
kit.prepare()
with kit.host.session() as db:
    assert db.scalars(select(teas.c.name)).all() == ["白开水"]
```

跑几次 `prepare` 都一样，做过的步骤记在 `plugin_migrations` 表里。发布过的步骤不改名、不删除，也不调先后。

刚搬进来的站点，表直接按最新的样子建，历史步骤不再走一遍。所以上面的 `index` 在新站点不会做，**索引也要写进表的定义**，两边结果才一样：

```python
from sqlalchemy import Index

Index("tea_kinds_name", teas.c.name)
```

新站点也要做的，例如填初始数据、从别处的老表搬数据，写 `new_site=True`。从老表搬的，要容得下老表不存在。

两条路都要[测](test-a-plugin.md#该测什么)：空库直接装这一版；装上一版、放进数据、再升到这一版。

## 协议升级

0.x 的时候，小版本不同就不兼容，框架和所有插件要一起换。先看 [CHANGELOG](../CHANGELOG.md) 里旧写法换成什么，全部改完再一起上线。
