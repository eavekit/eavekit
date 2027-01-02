# 速查

名字、参数和一句话。规矩和道理在[协议](../PROTOCOL.md)，成段的例子在[常用写法](cookbook.md)。

```python
from eavekit import CAPABILITIES, PROTOCOL, VERSION, Broken, Command, Host, Kind, Kit, KitError, Migration, Permission, Person
from eavekit import Plugin, Refuse, Setting, Shown, Task, TaskState, fit, on_sqlite, public
from eavekit import check, i18n, icon, report, sql, testing
```

## Plugin

写插件时继承它，没有的不写。

| 名字 | 内容 |
|---|---|
| `name` | 英文短名，全站唯一，发布后不改 |
| `title` | 给人看的名字 |
| `about`、`tags` | 一两句简介和几个给人看的标签，插件管理里显示。简介不写就用安装包的 `description` |
| `version` | 插件自己的版本，例如 `"0.1.0"`，`eavekit.check` 拿它核对更新日志 |
| `protocol` | 用的协议版本，`"0.1"` |
| `project` | 自己的仓库，例如 `"eavekit/eavekit-plugin-notes"` |
| `depends`、`suggests` | 必须一起装的、装了更好的插件，写项目名加版本范围 |
| `sealed` | 用 `vault` 封着的列，`(表, 列, 用途)` |
| `essential` | 它起不来就不能照常开门，默认不是 |
| `needs` | 必须有的能力，缺了启动报错 |
| `uses` | 有就用的能力 |
| `provides` | 给别人用的能力，在 `setup` 里 `kit.provide()` |
| `metadata` | 自己的表，一个 `MetaData()` |
| `migrations` | 一串 `Migration` |
| `permissions` | 一串 `Permission` |
| `settings` | 一串 `Setting` |
| `tasks` | 一串 `Task` |
| `kinds` | 一串 `Kind`，别的插件可以指着的对象 |
| `commands` | 一串 `Command`，命令行里的动作 |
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

`tasks`、`slots`、`on`、`after`、`kinds`、`commands` 里的函数可以写成自己方法的名字。

## 声明用的小东西

| 名字 | 内容 |
|---|---|
| `Permission(key, name, group="")` | 权限点 |
| `Setting(key, name, default, help="", unit="", group="", choices=(), least=None, most=None, many=False, secret=False, careful=(), labels={})` | 设置。默认值决定类型，只能是布尔、数字或文字。后面几样见下表 |
| `Task(name, run, minutes=1, last=False, at="", title="")` | 定时任务，自己提交。`name` 存在库里，不能改；`title` 是给人看的名字，不写就显示 `name`。`last` 排在同一轮最后；`at="08:00"` 每天到点跑一次，不看 `minutes`，失败了隔 10 分钟再试，最多再试 3 次 |
| `TaskState(name, running, started, seconds, error, failed)` | `kit.task_states` 里的一项：最近一次何时跑、多久、出了哪种错、连着失败几次 |
| `Kind(key, name, look)` | 一种对象。`look(db, user, 编号们)` 返回 `{编号: Shown}`，只给这个人看得到的 |
| `Shown(title, link="", gone=False)` | 一个对象给人看的样子，`gone` 是取不到 |
| `Command(name, help, run, options=None)` | 命令行动作。`run(args)` 返回空或 0 是成功，`options(parser)` 加参数 |
| `Migration(key, run, when="migrate", new_site=False)` | 升级步骤，不用提交。`when="start"` 等旧版停了再做，`new_site=True` 新装也做 |
| `Person(id, name, active=True)` | `host.people` 返回的人 |
| `Refuse(why, status=400)` | 业务上做不成，`why` 直接给人看，能换语言的按这次请求的语言回给前端 |
| `public(why)` | 标明接口公开，放进 `dependencies=[...]` |
| `KitError(why, plugin="", lacks="", clash=False)` | 装得不对，启动时抛，见[报错对照](troubleshooting.md)。`e.why` 能换语言，`str(e)` 是中文 |
| `PROTOCOL` | 框架的协议版本，`(0, 1)` |
| `VERSION` | 框架自己的版本 |
| `Broken(plugin, why, because="")` | 没启动的插件：给人看的原因，能换语言，和是因为哪个插件连带的 |
| `CAPABILITIES` | 协议里的各种能力，和给人看的说法 |
| `fit(engine)` | 站点建好 engine 马上包一层：`fit(create_engine(...))`，几种数据库就一个脾气 |
| `on_sqlite(engine)` | `fit` 的老名字，照样能用 |

`Setting` 后面几样都可以不写：

- `unit` 单位，`group` 放在设置页哪一组，只管显示。
- `choices` 只能选这几个，`least`、`most` 是数字的范围。存着的不合要求，读到默认值。
- `labels` 是 `choices` 里的值显示成什么，`{值: 名称}`，名称可以用 `T()` 写成几种语言。只管显示，存的、插件读到的都还是值；没写的显示值本身。
- `many=True` 是用逗号隔开的多项，存的是文字，读到的是列表。
- `secret=True` 是保密的：页面上只显示填没填，默认值只能是空文字，站点要有 `vault`。
- `careful` 是改成哪些值要重新验证身份，`True` 是怎么改都要。

## Host

站点继承它。写着「必须」的要自己写，别的用到再写。

| 名字 | 要不要写 | 作用 |
|---|---|---|
| `capabilities` | 有才写 | 站点有哪些能力：`machine`、`step_up`、`people`、`storage` |
| `languages` | 要开英文就写 | 开着哪些语言，第一种是默认的，例如 `("zh-CN", "en")`。不写就只有中文 |
| `strict` | 不用写 | 测试的假站点是真：正式站点里只记日志的错，在那里报错 |
| `engine()` | 必须 | 数据库 |
| `session()` | 必须 | 接口以外用的会话 |
| `db()` | 必须 | 接口用的会话，返回 `Depends(...)` |
| `user(*perms)` | 必须 | 当前登录的人，返回 `Depends(...)`，没登录 401，没权限 403 |
| `can(user, perm)` | 必须 | 有没有这个权限 |
| `setting(key, default=None)` | 要能改设置就写 | 从内存读。不写就一直是默认值 |
| `short_user(*perms)` | 人多时写 | 查完就还连接，给长轮询用。默认同 `user` |
| `background()` | 有单独的连接池就写 | 后台用的会话。默认同 `session` |
| `now()` | 服务器和站点时区不同就写 | 站点时区的现在，写了 `at` 的任务按它算 |
| `client_ip(request)` | 有反向代理就写 | 来的是哪个地址 |
| `audit(db, user, action, target="", detail="", request=None)` | 有操作记录就写 | 记一条，跟着对方的事务提交 |
| `notify(db, user_ids, kind, title, body="", link="")` | 有通知就写 | 给人发通知，跟着对方的事务提交 |
| `languages_of(db, ids)` | 开了几种语言、又有通知就写 | 这几个人各选了哪种语言，`{编号: 语言}`，通知按它分开发。没选的不用给 |
| `release(db)` | 一般不写 | 等外部之前把连接还回去。有没提交的改动就不还，记一条警告 |
| `step_up(db, request, user, what)` | 有 `step_up` 就写 | 最近验证过就放行，不然抛错 |
| `people(db, ids)` | 有 `people` 就写 | 按编号查人，返回 `{编号: Person}` |
| `everyone(db, find="", skip=0, limit=50)` | 有很多用户就写 | 一页用户，停用的也给，返回一串 `Person`。不写是空，分配权限时按编号填 |
| `who_can(db, perm)` | 有 `people` 就写 | 谁有这个权限，返回编号 |
| `person(db, id)` | 有 `people` 就写 | 编号换成和 `user()` 一样的人，停用的返回空 |
| `acting(user)` | 有操作记录就写 | `with` 里面的改动记在他名下 |
| `machine()` | 有 `machine` 就写 | 核对来的是不是登记过的节点 |
| `data_dir(plugin)` | 有 `storage` 就写 | 这个插件专用的目录，已经建好 |
| `page(path)` | 邮件里要放链接就写 | 页面的完整网址，没配网址就是空文字 |
| `api(path)` | 同上 | 插件接口的完整网址 |

插件里用的 `kit.host` 多一个便利：`host.setting("键")` 不用写默认值，读到的已经转成声明的类型。

## Kit

`Kit(host, plugins, provide=None, replace=None, tolerate=False, skippable=(), force=None)`，`provide` 是站点自己顶着的能力，`replace` 是用哪个项目顶替插件要的哪个项目，后三个见[跳过坏插件](cookbook.md#坏了的插件跳过)。

**站点用的**

| 名字 | 作用 |
|---|---|
| `replace` | 创建时给的替代 |
| `tolerate` | 坏了的插件跳不跳过 |
| `broken` | 没启动的插件，`{名字: Broken}`。接的时候、升级时和启动时发现的都在 |
| `sealed` | 各插件封着的列，`[(表, 列, 用途)]` |
| `forced` | 正靠强制加载在跑的插件名 |
| `prepare(start=True, engine=None)` | 建表、补列、做升级步骤 |
| `plan(start=True)` | `prepare` 会做什么，按先后列出来，只看不改 |
| `pending()` | 还差哪些升级，只看不改 |
| `check()` | 有差的就报错 |
| `database()` | 每个插件的表多大、升级到哪、连接够不够，只看不改，见 [report](#report) |
| `router()` | 所有插件的接口，合成一个 |
| `start()` | 启动插件 |
| `stop(patience=30)` | 做完手上的，停掉插件，最多等这么多秒 |
| `run_tasks(db)` | 跑到点的定时任务，每分钟调一次，一个个跑 |
| `tick(patience=30)` | 同上，但各跑各的，慢的不耽误别的。和 `run_tasks` 选一个用 |
| `task_threads` | `tick` 同时最多跑几个，默认 2，每个占一条数据库连接 |
| `task_states` | 每个定时任务最近的情况，一串 `TaskState` |
| `clean_setting(key, value)` | 设置页存之前调，返回（该存的值，要不要先验证身份），不合要求抛 `Refuse` |
| `add_commands(parsers)` | 把插件的命令行动作挂到 `parser.add_subparsers()` 下，写成「插件名 动作」 |
| `live()` | 现在开着的插件，默认是全部。能随时开关插件的站点改写它，停用的插件的接口要站点自己拦 |
| `gives(name)` | 这种能力现在有没有。同上，和 `live` 一起改写 |
| `owner(name)` | 这种能力是哪个插件给的，站点给的是空 |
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
| `service(name)` | 取一个能力，没有是 `None`，`notify` 和 `cache` 总是有。用时现取 |
| `has(name)` | 有没有这种能力，站点的也算 |
| `slot(name, *args)` | 问一遍公共位置，`[(插件名, 结果)]` |
| `ask(db, name, *args)` | 同上，还说谁出错了，`([...], [插件名])` |
| `look(db, user, kind, ids)` | 问别的插件的对象是什么样，`{编号: Shown}`。没装的给「已停用的内容」 |
| `collect(name)` | 收各插件同名属性里声明的东西，`[(插件, 一项)]` |
| `method(p, fn)` | 声明里写成方法名的，换成能调的函数 |
| `wake(name)` | 马上在后台跑一次这个定时任务，提交以后再调 |
| `emit(event, *args)` | 发事件，和自己同一个事务 |
| `after(db, event, *args, wait=False)` | 提交成功以后再发。`wait=True` 做完再往下走 |
| `settle()` | 等提交后的事都做完，测试里用 |

## check

| 名字 | 作用 |
|---|---|
| `problems(kit, api=None)` | 有哪些不合要求的，空的就是都过了 |
| `no_commit(db)` | `with` 里面自己提交就报错 |

命令行：`python -m eavekit.check 模块:kit [--api 接口清单.json] [--save]`

## i18n

多语言，规矩见[协议第 3 节](../protocol/plugin.md#多语言试用)，例子见[常用写法](cookbook.md#写成几种语言)。

| 名字 | 作用 |
|---|---|
| `of(package)` | 取文字的函数，写成 `T = i18n.of(__package__)`，用 `T("键", 参数=值)` |
| `Text` | `T()` 给出的文字，本身就是中文，`.to("en")` 换成别的语言 |
| `local(value, lang="")` | 把列表、字典、dataclass 里能换语言的都换好，接口返回前用。不写 `lang` 就用这次请求的 |
| `told(text)`、`again(text, said)` | 要存进库的：原来那一列照样存中文，`told` 给出其他语言的写法，另存一列，只有中文的是空；读出来用 `again` 接上 |
| `words(text, others)` | 已经有各种语言写法的，合成一条：`words("备份", {"en": "Backup"})` |
| `join(some, by="\n")` | 几句连成一段，各种语言各连各的，空的不要 |
| `every(text)` | 这句话各种语言的写法，搜索、查重名时用 |
| `Words` | `again`、`words`、`join` 给出的文字，也是 `Text` |
| `about(plugin)` | 插件的名字和简介，能换语言，没有翻译的就是它写着的 |
| `current()` | 这次请求用哪种语言 |
| `use(lang)`、`speaking(lang)` | 定下这次请求用哪种语言；后一个用在 `with` 里，出来就恢复 |
| `pick(asked, have)` | 照 `Accept-Language` 的写法，从 `have` 里选一种 |
| `render(text, lang, args)`、`names(text)` | 把参数填进一条文字；一条文字里有哪些参数 |

## testing

只在测试里用，要装 `httpx`。

| 名字 | 作用 |
|---|---|
| `lab(folder, *plugins, capabilities=(), provide=None, site=None)` | `with` 里是装好插件的假站点，有 `site`、`kit`、`app`、`client(权限)` |
| `Site(folder, capabilities=())` | 假站点，只有一条数据库连接，权限看请求头 `x-can`。要改的写子类 |

## sql

几种数据库写法不一样的地方，见[协议第 5 节](../protocol/plugin.md#哪几种数据库试用)。

| 名字 | 作用 |
|---|---|
| `lock(db, name)` | 同一个名字的排队，提交或撤回时放开。先拿锁再读 |
| `add(db, table, *rows)` | 没有才加，返回真加了几行 |
| `put(db, table, row, set=(), plus=(), key=())` | 没有就加，有就改：`set` 换成新的，`plus` 往上累加。`key` 不写就是主键 |
| `BigId` | 会自己编号的长整数主键 |
| `is_mysql(db)` | 是不是 MySQL 或 MariaDB，实在绕不开时才用 |
| `wipe(engine)` | 清空这个库，只在测试里用。清过的留一张记号表 `eavekit_test`；里面有别的表、又没有记号的不清，报 `KitError` |

## cache

| 名字 | 作用 |
|---|---|
| `Memory(most=8_000_000)` | 自带的缓存，`most` 是最多占多少字节。想改大小，站点写 `Kit(..., provide={"cache": Memory(32_000_000)})` |

函数和规矩见[协议第 8 节](../protocol/abilities.md#缓存试用)。

## report

`kit.database()` 给出的两样，都只能看。

| 名字 | 内容 |
|---|---|
| `Database(kind, version, size, tables, done, pending, used, most)` | 哪种、哪一版、整个库多大、各张表、做过的和还差的升级、连着几条、最多几条。`tight` 是连接快用完了 |
| `TableSize(name, plugin, size, rows)` | 一张表，归哪个插件，多少字节，大约多少行 |

## icon

| 名字 | 作用 |
|---|---|
| `of(plugin)` | 这个插件的图标，过滤好了，没有就是空的 |
| `clean(text)` | 过滤一段 SVG，不合要求的返回空 |
| `look(text)` | 同上，还说哪里不合要求 |

## words

`from eavekit.words import content, match, pinyin, terms`。认字用的函数，没有状态，自己的列表要能按拼音找时用。拼音要另外装：`pip install 'eavekit[words]'`，没装也能用，只是打拼音找不到。

| 名字 | 做什么 |
|---|---|
| `terms.index_text(*文字)`、`terms.query_terms(文字)` | 切成词，汉字按单字和相邻两字切。前一个存进库，后一个给要同时命中的词 |
| `match.match_ids(db, stmt, q)` | 条数不多的表：`stmt` 选出编号和文字，返回按匹配程度排好的编号 |
| `match.rank(items, q, keys_of)`、`match.score(q, keys)` | 手里已经有对象时打分、排序，`match.keys(*文字)` 预先编好 |
| `match.encode(名字)`、`match.sounds_like(db, 列, 词, gaps=False)` | 条数多的表：前一个的结果存成一列，后一个是在那一列上的查询条件。`gaps` 能跳字 |
| `match.pattern(词)` | 同上，只给条件里的正则。**只能交给 PostgreSQL**，在 Python 里比用 `match.sounds` |
| `match.plain(文字)` | 全角变半角，大写变小写 |
| `content.content_terms(正文)`、`content.content_query(词)` | 长正文的拼音，和 `terms` 的词存在一起 |
| `pinyin.person_keys(*名字)` | 人名的各种读法，认得多音的姓 |

## 前端 eavekit-web

| 名字 | 作用 |
|---|---|
| `definePlugin({ name, protocol, blocks, slots, keys, moved })` | 声明插件的前端一半，一定要用它包起来。`blocks` 界面上的一块和它能放的位置，整页也是一块，`slots` 往公共位置放东西，`keys` 快捷键，`moved` 旧地址到新地址 |
| `checkPlugin(plugin, { strict })` | 单独查一个插件，不对就抛错。一个个加载插件的站点先查，坏的不连累别的。`strict` 时不认识的位置也算错，给测试用 |
| `createKit({ host, plugins, strict })` | 核对重名、版本和页面的地址，给出 `names`、`has(name)`、`slot(name)`、`keys`、`moved`、`blocks`、`arrange(now)` |
| `arrange(blocks, { places, moves, broken, fixed, can, on })` | 算出每一块现在放在哪、为什么，返回 `[{ block, places, why, forced, failed, wanted }]`，已经排好先后。平时用 `kit.arrange`，不用再给 `can` |
| `PLACES` | 公用的位置和给人看的名字 |
| `PROTOCOL` | 协议版本，`[0, 1]` |

每一块要有 `id`、`title`、`component`、`fits`，其余字段原样交给站点。

站点的 `host` 除了 `api` 和 `can`，还可以给 `zone`，站点的时区名，插件照它写时间，没给就按设备的。也可以给插件的小块用：`go(path)` 打开一页，`say(text)` 闪一条提示，`saveSetting(key, value)` 存一项设置，`changed(prefix)` 这个开头的地址存成功过几次。都不是必须的，写法见[协议第 10 节](../protocol/web.md#放在界面的哪里试用)。

`eavekit-web/i18n.js` 是多语言的前端一半：`createT(catalogs, lang)` 给出取文字的函数，`pick(asked, have)` 选语言，`render(text, lang, args)` 填参数，`PLACES_EN` 是公用位置的英文名。不要 Vue。站点的 `host` 可以给 `lang`，现在用的语言。

另一个文件 `eavekit-web/block.js` 导出 `Block` 组件，把一块包起来：坏了不连累别的，出错时发 `failed`。没有样式，要 Vue，不用它的站点不引。
