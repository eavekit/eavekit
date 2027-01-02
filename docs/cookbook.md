# 常用写法

一段一件事，抄了就能改。每段都真的跑过。开头这几行大家共用：

```python
from eavekit import Kit, Plugin, Refuse, Setting, Task, public
from fastapi import APIRouter, Body, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, String, Table, func, insert, select

from mysite import Site
```

`mysite` 是 [`examples/mysite.py`](../examples/mysite.py)。

## 给别人用一个功能

书架知道还剩几本书，愿意借给别的插件。提供的东西就是一个普通对象，名字叫「插件名.能力」。

```python
meta = MetaData()
books = Table("shelf_books", meta, Column("id", Integer, primary_key=True), Column("title", String(80), nullable=False),
              Column("lent_to", Integer))


class Lending:
    def lend(self, db, book: int, who: int) -> str:
        row = db.execute(select(books).where(books.c.id == book).with_for_update()).one_or_none()
        if row is None:
            raise Refuse("没有这本书", 404)
        if row.lent_to:
            raise Refuse(f"《{row.title}》借出去了", 409)
        db.execute(books.update().where(books.c.id == book).values(lent_to=who))
        return row.title


class Shelf(Plugin):
    name = "shelf"
    title = "书架"
    protocol = "0.1"
    metadata = meta
    provides = ("shelf.lending",)

    def setup(self, kit):
        super().setup(kit)
        kit.provide("shelf.lending", Lending())
```

- 不提交，也不回滚。谁调用，谁提交。
- 做不成就抛 `Refuse`，对方可以接住，也可以让它一路回到页面上。
- 只收发会话、整数、文字、布尔和写明字段的小对象，不把表里的行交出去。

协议给常用的几种定好了短名字和函数，例如 `mail`、`files`、`vault`，见[协议第 8 节](../protocol/abilities.md#8-几种基础能力)。

## 用别人的功能

`needs` 是没有就不能工作，`uses` 是有就用。用时现取，不在 `setup` 里存下来。

```python
class Desk(Plugin):
    name = "desk"
    title = "借书台"
    protocol = "0.1"
    needs = ("shelf.lending",)
    uses = ("mail",)

    def routers(self):
        kit, host = self.kit, self.kit.host
        api = APIRouter(prefix="/desk")

        @api.post("/{book}")
        def borrow(book: int, me=host.user(), db=host.db()):
            title = kit.service("shelf.lending").lend(db, book, me.id)
            if mail := kit.service("mail"):
                mail.later(db, f"desk-{book}", "reader@example.com", "借到了", f"《{title}》，记得还")
            db.commit()
            return {"title": title, "mail": bool(mail)}

        return [api]
```

清单里谁先谁后不要紧，框架会排好：

```python
kit = Kit(Site(), [Desk(), Shelf()])
assert [p.name for p in kit.plugins] == ["shelf", "desk"]

kit.prepare()
with kit.host.session() as db:
    db.execute(insert(books).values(title="屋檐下"))
    db.commit()

app = FastAPI()
app.include_router(kit.router())
owner = TestClient(app, headers={"x-key": "owner"})
assert owner.post("/desk/1").json() == {"title": "屋檐下", "mail": False}
assert owner.post("/desk/1").json() == {"detail": "《屋檐下》借出去了"}
```

功能还没拆成插件时，站点可以先顶着，以后换成插件，用的一方不用改：

```python
class Printer:
    def later(self, db, key, to, title, text, *, minutes=0, stop=""):
        print("寄给", to, title)


Kit(Site(), [Desk(), Shelf()], provide={"mail": Printer()})
```

## 让别人指着你的东西

评论、附件、通知常要说「这是书架上的第 1 本」。书架声明自己有哪种对象，再说清给某个人看时是什么样。

```python
from eavekit import Command, Kind, Shown


class Library(Shelf):
    kinds = (Kind("book", "书", "look"),)

    def look(self, db, user, ids):
        return {b.id: Shown(b.title, f"/shelf/{b.id}") for b in db.execute(select(books).where(books.c.id.in_(ids)))}


kit = Kit(Site(), [Library()])
with kit.host.session() as db:
    assert kit.look(db, None, "book", [1, 99]) == {1: Shown("屋檐下", "/shelf/1")}
    assert kit.look(db, None, "cd", [5]) == {5: Shown("已停用的内容", gone=True)}
```

- 一次收一批编号。这个人看不到的，不放进结果里。
- 对方没装，得到「已停用的内容」，`gone` 是真，你的页面不会坏。
- 种类的名字会存进数据库，发布后不改。

## 往公共位置放东西

监控页想知道哪里不对，又不认识每个插件，就留一个位置，谁有话说谁来放。能用的位置见[协议第 6 节](../protocol/between.md#6-公共位置和事件)。

```python
class Lamp(Plugin):
    name = "lamp"
    title = "灯"
    protocol = "0.1"
    settings = (Setting("lamp_on", "开灯", True),)
    slots = {"monitor.checks": "checks"}

    def checks(self, db):
        return {} if self.kit.host.setting("lamp_on") else {"lamp-off": "灯没开"}


class Cat(Plugin):
    name = "cat"
    title = "猫"
    protocol = "0.1"
    slots = {"monitor.checks": "checks"}

    def checks(self, db):
        raise OSError("猫跑了")
```

收的一方有两种问法。`slot` 只要结果，出错的写进日志；`ask` 还会说谁没答上来，分得清「没问题」和「没查成」。

```python
class Dark(Site):
    def setting(self, key, default=None):
        return "off" if key == "lamp_on" else default


kit = Kit(Dark(), [Lamp(), Cat()])
with kit.host.session() as db:
    assert kit.slot("monitor.checks", db) == [("lamp", {"lamp-off": "灯没开"})]
    assert kit.ask(db, "monitor.checks") == ([("lamp", {"lamp-off": "灯没开"})], ["cat"])
```

站点把设置存成文字 `"off"`，插件读到的是 `False`，框架按声明的默认值转好了。

## 跟着别人做

书架要扔一本书，借书台得先把预约撤掉，两件事必须一起成功，用事件。发的一方在 `emits` 里写明，听的一方在 `on` 里登记。

```python
class Bin(Plugin):
    name = "bin"
    protocol = "0.1"
    emits = ("bin.thrown",)

    def throw(self, db, book: int):
        self.kit.emit("bin.thrown", db, book)


class Queue(Plugin):
    name = "queue"
    protocol = "0.1"
    on = {"bin.thrown": "forget"}
    forgotten = ()

    def forget(self, db, book):
        self.forgotten += (book,)


box, queue = Bin(), Queue()
kit = Kit(Site(), [box, queue])
with kit.host.session() as db:
    box.throw(db, 7)
assert queue.forgotten == (7,)
```

听的一方出错，发的一方也跟着失败，整件事撤回。不是必须一起成功的，用下面那种。

## 提交成功以后再做

刷新页面、清缓存这类事，要等真的存好了再做，做砸了也不该拖累别人。

```python
class Press(Plugin):
    name = "press"
    protocol = "0.1"
    emits = ("press.printed",)

    def print(self, db, page: int):
        self.kit.after(db, "press.printed", page)


class Window(Plugin):
    name = "window"
    protocol = "0.1"
    after = {"press.printed": "show"}
    shown = ()

    def show(self, db, page):
        self.shown += (page,)


press, window = Press(), Window()
kit = Kit(Site(), [press, window])
with kit.host.session() as db:
    press.print(db, 1)
    db.rollback()
    press.print(db, 2)
    press.print(db, 2)
    db.commit()
kit.settle()
assert window.shown == (2,)
```

撤回的不发，同一次提交里一样的只发一回。参数只能是数字、文字、布尔和空，要传对象就传编号。`kit.settle()` 等它们做完，测试里用。

所有插件共用一个线程排队做，每件别超过几秒。要连外部服务的，放进定时任务，或者自己开线程。

进程半路退出，没做的就丢了。丢不起的，自己在表里记一笔，让定时任务补。

## 定时做

```python
class Clock(Plugin):
    name = "clock"
    protocol = "0.1"
    rang = 0
    tasks = (Task("报时", "ring", minutes=60), Task("晚安", "sleep", minutes=60, last=True))

    def ring(self, db):
        self.rang += 1

    def sleep(self, db):
        assert self.rang


clock = Clock()
kit = Kit(Site(), [clock])
with kit.host.session() as db:
    kit.run_tasks(db)
    kit.run_tasks(db)
assert clock.rang == 1
```

站点每分钟来问一次，到点的才跑。重启以后从头算，第一次来问就会跑一遍，所以任务要能重复跑。`last=True` 排在同一轮的最后，给要等别人写完再发送的用。

每天固定钟点的，写 `at`，按站点的时间算：

```python
Task("早安", "ring", at="08:00")
```

跑没跑过记在表里，重启不会再来一遍。想马上跑一次，提交以后调 `kit.wake("报时")`。

## 把设置写周全

范围写在声明里，设置页、读的时候、存的时候都照它来，不用每处各查一遍。

```python
class Kettle(Plugin):
    name = "kettle"
    title = "水壶"
    protocol = "0.1"
    settings = (
        Setting("kettle_heat", "烧到多少", 90, unit="度", least=40, most=100),
        Setting("kettle_mode", "模式", "eco", choices=("eco", "fast"), labels={"eco": "省电", "fast": "快烧"}, careful=("fast",)),
        Setting("kettle_teas", "常喝的茶", "龙井,普洱", many=True),
    )


kit = Kit(Site(), [Kettle()])
assert kit.host.setting("kettle_teas") == ["龙井", "普洱"]
assert kit.clean_setting("kettle_mode", "fast") == ("fast", True)
try:
    kit.clean_setting("kettle_heat", 120)
except Refuse as no:
    assert no.why == "烧到多少不能大于 100度"
```

`clean_setting` 是设置页存之前调的，第二个值说要不要先验证身份。密码和钥匙写 `secret=True`，默认值只能是空文字，页面上就只显示填没填。

## 写成几种语言

文字放进 `eavekit_shop/locales/zh-CN.json` 和 `en.json`，代码里只写键：

```json
{ "shop.full": "最多 {most} 条，请先删除部分内容" }
```

```json
{ "shop.full": "You can have up to {most, plural, one {# item} other {# items}}. Delete some first." }
```

<!-- 片段 -->
```python
from eavekit import Permission, Refuse, i18n

T = i18n.of(__package__)

permissions = (Permission("shop:edit", T("perm.edit")),)   # 声明里照样用
raise Refuse(T("shop.full", most=100), 409)                # 按看的人的语言回给前端
return i18n.local({"state": T("state.on")})                # 接口自己返回的，包一层
```

文字要存一阵子，以后换语言看也要对的，另加一列可空的文字存其他语言：

<!-- 片段 -->
```python
row.why, row.other = said, i18n.told(said)                 # why 照样是中文
return i18n.local({"why": i18n.again(row.why, row.other)})
```

`pyproject.toml` 的 `package-data` 里加上 `"locales/*.json"`。`eavekit.check` 会查键和参数齐不齐、有没有漏下的中文。规矩见[协议第 3 节](../protocol/plugin.md#多语言试用)，站点怎么开英文见[协议第 9 节](../protocol/site.md#语言试用)。

## 给命令行加个动作

```python
import argparse


class Mover(Plugin):
    name = "mover"
    title = "搬家"
    protocol = "0.1"
    commands = (Command("import", "从旧文件搬进来", "bring", options="ask"),)

    def ask(self, parser):
        parser.add_argument("file")

    def bring(self, args):
        print("搬", args.file)


parser = argparse.ArgumentParser()
Kit(Site(), [Mover()]).add_commands(parser.add_subparsers())
args = parser.parse_args(["mover", "import", "old.json"])
assert not args.run(args)
```

返回空或 0 是成功，别的数字是失败。

## 公开一个接口

不用登录就能调的，写明为什么公开。站点看 `kit.public_routes`，一眼看全。

```python
class Door(Plugin):
    name = "door"
    protocol = "0.1"
    polls = ("/door",)

    def routers(self):
        api = APIRouter(prefix="/door")
        api.get("", dependencies=[public("门口的牌子，只有开没开")])(lambda: {"open": True})
        return [api]


kit = Kit(Site(), [Door()])
kit.router()
assert kit.public_routes == [("GET", "/door", "门口的牌子，只有开没开")]
```

`polls` 里写隔几秒就来问一次的，站点会少记点日志。

凭签名或令牌进来的接口也标 `public`，原因里写在哪里核对，再写一条冒名被拒的测试。

## 等外部服务

要等十几秒的调用，先把数据库连接还回去。

```python
notes = Table("ear_notes", MetaData(), Column("id", Integer, primary_key=True), Column("text", String(80)))


def slow(text: str) -> str:
    return text[::-1]


class Ear(Plugin):
    name = "ear"
    protocol = "0.1"
    metadata = notes.metadata

    def routers(self):
        host = self.kit.host
        api = APIRouter(prefix="/ear")

        @api.post("")
        def hear(text: str = Body(embed=True), me=host.user(), db=host.db()):
            count = db.scalar(select(func.count()).select_from(notes))
            host.release(db)
            heard = slow(text)
            db.execute(insert(notes).values(text=heard))
            db.commit()
            return {"before": count, "heard": heard}

        return [api]


kit = Kit(Site(), [Ear()])
kit.prepare()
app = FastAPI()
app.include_router(kit.router())
assert TestClient(app, headers={"x-key": "owner"}).post("/ear", json={"text": "abc"}).json() == {"before": 0, "heard": "cba"}
```

- 先把改动提交好再还。用 `insert()` 这类语句直接写、还没提交的，框架看得出来：不提交，连接也不还，日志里记一条警告；用 `eavekit.testing` 测时直接报错。`bulk_insert_mappings` 这类老写法和直接在 `db.connection()` 上写的看不出来，会被一起提交。
- 等的时候别人可能改了数据，回来以后要重新核对。
- 挂很久的长轮询，用 `host.short_user()`，不用 `host.db()`。

## 敏感操作先验明正身

站点有 `step_up` 的话，最近验证过就放行，没有就让前端先去验证。

```python
class Safe(Plugin):
    name = "safe"
    protocol = "0.1"
    needs = ("step_up",)

    def routers(self):
        from fastapi import Request

        host = self.kit.host
        api = APIRouter(prefix="/safe")

        @api.post("/open")
        def unlock(request: Request, me=host.user(), db=host.db()):
            host.step_up(db, request, me, "打开保险柜")
            return {"ok": True}

        return [api]
```

写进 `needs`，没有这种能力的站点就装不上，不会悄悄少一道门。

## 前端：放东西、快捷键、搬过家的地址

```js
import { createKit, definePlugin } from 'eavekit-web'

const shelf = definePlugin({
  name: 'shelf',
  protocol: '0.1',
  blocks: [{ id: 'page', title: '书架', component: {}, path: '/shelf', fits: ['page'] }],
  slots: { 'site.home': () => '今天读点什么' },
  keys: { b: { title: '找书', run: () => {} } },
  moved: { '/books': '/shelf' }
})

const kit = createKit({ host: {}, plugins: [shelf] })
kit.slot('site.home').map(({ plugin, value }) => `${plugin}：${value()}`) // ['shelf：今天读点什么']
```

页面和按键的样子仍由站点定，插件只给数据和逻辑。`kit.keys` 和 `kit.moved` 交给站点统一登记，两个插件抢同一个键会报错。搬走的旧地址长期留着，别人收藏的链接才不会断。

## 前端：让一块能放在几个地方

插件写清试过哪些位置、建议放哪；站点说自己有哪些位置、站长挪过什么。没有的位置自动退到下一个。

```js
import { createKit, definePlugin } from 'eavekit-web'

const Few = {} // 你的组件，会收到 place，知道自己在哪
const shelf = definePlugin({
  name: 'shelf',
  protocol: '0.1',
  blocks: [{ id: 'few', title: '在读的', component: Few, fits: ['home', 'side', 'page'], at: ['home'] }]
})

const kit = createKit({ host: {}, plugins: [shelf] })
const where = now => kit.arrange(now)[0].places[0]

where({ places: ['home', 'side'] }) // 'home'，照作者建议
where({ places: ['side'] }) // 'side'，这个站点没有首页
where({ places: ['home', 'side'], moves: { 'shelf.few': { at: 'side' } } }) // 'side'，站长挪的
where({ places: ['home', 'top'], moves: { 'shelf.few': { at: 'top', force: true } } }) // 'top'，强制的，forced 是真
```

站点把 `moves` 存起来，每块写 `at`、`force`、`order`、`off`，用不到的不写。画的时候每个位置挑出 `places` 里有它的，包上 `Block`：

```vue
<script setup>
import { Block } from 'eavekit-web/block.js'
</script>

<template>
  <Block v-for="x in here" :key="x.block.key" :block="x.block" place="side" @failed="note" />
</template>
```

`failed` 带着 `{ key, place, error }`。这一块是强制放的，就把 `块@位置` 加进 `broken` 再算一遍，它自己退回原处。

## 坏了的插件跳过

平时一个插件坏了，整个站点不启动，测试和开发时就该这样。正式用的站点可以改成跳过它，别的照常：

```python
class Leaky(Plugin):
    name, title, protocol = "leaky", "漏水的", "0.1"

    def setup(self, kit):
        raise RuntimeError("管子裂了")


class Dry(Plugin):
    name, title, protocol = "dry", "干的", "0.1"


loose = Kit(Site(), [Leaky(), Dry()], tolerate=True)
assert [p.name for p in loose.live()] == ["dry"]
assert loose.broken["leaky"].why == "插件 leaky 接上时出错：RuntimeError"
```

- 必须要它的一起不启动，`because` 写着是因为谁。菜单小数字、任务和能力都没有，数据不动。升级或启动时才坏的，接口回 503；接上时就坏的，接口没有合进来，回 404。
- 原因给人看，只写到出错的类型。完整的报错在日志里，里面可能有路径和密钥。
- 告警插件会收到，不用另外写。
- 坏了就不能照常开门的，在类里写 `essential = True`，它坏了照样整个不启动。提供 `login`、`safety` 或 `access` 的不写也算。
- 每跳过一个，别的插件会重新接一遍，所以 `setup` 可能叫几次。`kit` 是同一个，里面的 `kit.host` 和能力换了新的，用时现取，不要存。线程和连接放在 `start` 里开。

**挡着东西的插件没了，要更严，不能放行。** 例如审核插件没启动，就都按待审处理；限频没有了，就不收，而不是随便收：

```python
def may_post(kit) -> bool:
    return kit.has("safety")
```
