# 速查

名字、参数和一句话。规矩和道理在[协议](../PROTOCOL.md)，成段的例子在[常用写法](cookbook.md)。

```python
from eavekit import PROTOCOL, Host, Kit, KitError, Migration, Permission, Person, Plugin, Refuse, Setting, Task, public
from eavekit import check, icon
```

## Plugin

写插件时继承它，没有的不写。

| 名字 | 内容 |
|---|---|
| `name` | 英文短名，全站唯一，发布后不改 |
| `title` | 给人看的名字 |
| `protocol` | 用的协议版本，`"0.1"` |
| `requires` | 必须装着的别的插件 |
| `needs` | 必须有的能力，缺了启动报错 |
| `uses` | 有就用的能力 |
| `provides` | 给别人用的能力，在 `setup` 里 `kit.provide()` |
| `metadata` | 自己的表，一个 `MetaData()` |
| `migrations` | 一串 `Migration` |
| `permissions` | 一串 `Permission` |
| `settings` | 一串 `Setting` |
| `tasks` | 一串 `Task` |
| `slots` | 往公共位置放东西，`{位置: 函数}` |
| `on` | 跟着事件做，在同一个事务里，`{事件: 函数}` |
| `after` | 对方提交成功以后做，`{事件: 函数}`，函数先收到一个新会话 |
| `emits` | 自己会发的事件，写成「插件名.动作」 |
| `polls` | 隔几秒就来一次的接口，写完整地址 |
| `large_bodies` | 请求体特别大的接口，`(方法, 地址)` |
| `kit` | 接上以后就有，`self.kit.host` 是站点 |
| `setup(kit)` | 接上时调用一次，改写时先 `super().setup(kit)` |
| `routers()` | 返回一串 `APIRouter` |
| `start()` | 服务启动，表已经建好 |
| `stop()` | 服务关闭，和 `start` 成对 |

`tasks`、`slots`、`on`、`after` 里的函数可以写成自己方法的名字。插件自己的版本写成 `version = "0.1.0"`，`eavekit.check` 拿它核对升级记录。

## 声明用的小东西

| 名字 | 内容 |
|---|---|
| `Permission(key, name, group="")` | 权限点 |
| `Setting(key, name, default, help="")` | 设置。默认值决定类型，只能是布尔、数字或文字 |
| `Task(name, run, minutes=1, last=False)` | 定时任务，自己提交。`last` 排在同一轮最后 |
| `Migration(key, run, when="migrate", new_site=False)` | 升级步骤，不用提交。`when="start"` 等旧版停了再做，`new_site=True` 新装也做 |
| `Person(id, name, active=True)` | `host.people` 返回的人 |
| `Refuse(why, status=400)` | 业务上做不成，`why` 直接给人看 |
| `public(why)` | 标明接口公开，放进 `dependencies=[...]` |
| `KitError` | 装得不对，启动时抛，见[报错对照](troubleshooting.md) |
| `PROTOCOL` | 框架的协议版本，`(0, 1)` |

## Host

站点继承它。写着「必须」的要自己写，别的用到再写。

| 名字 | 要不要写 | 作用 |
|---|---|---|
| `capabilities` | 有才写 | 站点有哪些能力：`machine`、`step_up`、`people`、`storage` |
| `engine()` | 必须 | 数据库 |
| `session()` | 必须 | 接口以外用的会话 |
| `db()` | 必须 | 接口用的会话，返回 `Depends(...)` |
| `user(*perms)` | 必须 | 当前登录的人，返回 `Depends(...)`，没登录 401，没权限 403 |
| `can(user, perm)` | 必须 | 有没有这个权限 |
| `setting(key, default=None)` | 要能改设置就写 | 从内存读。不写就一直是默认值 |
| `short_user(*perms)` | 人多时写 | 查完就还连接，给长轮询用。默认同 `user` |
| `background()` | 有单独的连接池就写 | 后台用的会话。默认同 `session` |
| `client_ip(request)` | 有反向代理就写 | 来的是哪个地址 |
| `audit(db, user, action, target="", detail="", request=None)` | 有操作记录就写 | 记一条，跟着对方的事务提交 |
| `notify(db, user_ids, kind, title, body="", link="")` | 有通知就写 | 给人发通知，跟着对方的事务提交 |
| `release(db)` | 一般不写 | 等外部之前把连接还回去 |
| `step_up(db, request, user, what)` | 有 `step_up` 就写 | 最近验证过就放行，不然抛错 |
| `people(db, ids)` | 有 `people` 就写 | 按编号查人，返回 `{编号: Person}` |
| `who_can(db, perm)` | 有 `people` 就写 | 谁有这个权限，返回编号 |
| `person(db, id)` | 有 `people` 就写 | 编号换成和 `user()` 一样的人，停用的返回空 |
| `acting(user)` | 有操作记录就写 | `with` 里面的改动记在他名下 |
| `machine()` | 有 `machine` 就写 | 核对来的是不是登记过的节点 |
| `data_dir(plugin)` | 有 `storage` 就写 | 这个插件专用的目录，已经建好 |
| `page(path)` | 邮件里要放链接就写 | 页面的完整网址 |
| `api(path)` | 同上 | 插件接口的完整网址 |

插件里用的 `kit.host` 多一个便利：`host.setting("键")` 不用写默认值，读到的已经转成声明的类型。

## Kit

`Kit(host, plugins, provide=None)`，`provide` 是站点自己顶着的能力。

**站点用的**

| 名字 | 作用 |
|---|---|
| `prepare(start=True, engine=None)` | 建表、补列、做升级步骤 |
| `pending()` | 还差哪些升级，只看不改 |
| `check()` | 有差的就报错 |
| `router()` | 所有插件的接口，合成一个 |
| `start()` | 启动插件 |
| `stop()` | 做完手上的，停掉插件 |
| `run_tasks(db)` | 跑到点的定时任务，每分钟调一次 |
| `due(t)` | 一个任务到没到点，到了就算跑过。自己安排线程时用 |
| `plugins` | 装着的插件，按依赖排好 |
| `permissions` | 全部权限点，生成权限页 |
| `settings` | 全部设置，生成设置页 |
| `tasks` | 全部定时任务 |
| `tables` | 框架和插件管着的表名 |
| `polls` | 可以少记日志的接口 |
| `large_bodies` | 请求体特别大的接口 |
| `public_routes` | 公开的接口，`(方法, 地址, 原因)`，`router()` 之后才有 |

**插件用的**

| 名字 | 作用 |
|---|---|
| `host` | 站点 |
| `provide(name, service)` | 交出一个能力，在 `setup` 里 |
| `service(name)` | 取一个能力，没有是 `None`。用时现取 |
| `has(name)` | 有没有这种能力，站点的也算 |
| `slot(name, *args)` | 问一遍公共位置，`[(插件名, 结果)]` |
| `ask(db, name, *args)` | 同上，还说谁出错了，`([...], [插件名])` |
| `emit(event, *args)` | 发事件，和自己同一个事务 |
| `after(db, event, *args, wait=False)` | 提交成功以后再发。`wait=True` 做完再往下走 |
| `settle()` | 等提交后的事都做完，测试里用 |

## check

| 名字 | 作用 |
|---|---|
| `problems(kit, api=None)` | 有哪些不合要求的，空的就是都过了 |
| `no_commit(db)` | `with` 里面自己提交就报错 |

命令行：`python -m eavekit.check 模块:kit [--api 接口清单.json] [--save]`

## icon

| 名字 | 作用 |
|---|---|
| `of(plugin)` | 这个插件的图标，过滤好了，没有就是空的 |
| `clean(text)` | 过滤一段 SVG，不合要求的返回空 |
| `look(text)` | 同上，还说哪里不合要求 |

## 前端 eavekit-web

| 名字 | 作用 |
|---|---|
| `definePlugin({ name, protocol, requires, menus })` | 声明插件的前端一半 |
| `createKit({ host, plugins })` | 核对重名、版本和依赖，给出 `names`、`has(name)`、`menus` |
| `PROTOCOL` | 协议版本，`[0, 1]` |

菜单每项要有 `path`、`title`、`component`，其余字段原样交给站点。
