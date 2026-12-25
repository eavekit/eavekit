# 怎么写一个插件

规矩以[协议](../PROTOCOL.md)为准，这里只讲先后和容易错的地方。

## 1. 先写说明，再写代码

照[固定写法](plugin-readme.md)写一份说明，先填「做什么」「依赖」「数据表」。写不清楚，多半是没拆对，回去看协议第 2 节。

## 2. 建文件夹

```text
notes/
  __init__.py   插件的类，只放声明和接线
  store.py      表和升级步骤
  routes.py     接口
  service.py    真正做事的函数，不认识 HTTP
  api.py        给别的插件用的小对象，没有就不建
  README.md     说明
  tests/
```

小插件一个文件也行，像例子那样。

## 3. 写表

用自己的 `MetaData()`，表名以插件名开头，指着别人的东西只存编号。第一版不用写升级步骤，框架会照着定义建表。

## 4. 写接口

```python
def routers(self):
    host = self.kit.host
    api = APIRouter(prefix="/notes")

    @api.post("")
    def add(text: str, user=host.user("notes:edit"), db: Session = host.db()):
        ...
        db.commit()
        return {"ok": True}

    return [api]
```

容易错的：

- 忘了 `db.commit()`，改动就丢了。
- 忘了写 `host.user()` 或 `public()`，启动时会报错。
- 在用了 `host.db()` 的接口里又开 `host.session()`，人多时会互相等。
- 等外部之前没有 `host.release(db)`，连接会被占满。
- 权限在返回之后才查，或者只查了能不能进、没查这一条是不是他的。

## 5. 要用别的功能

先看是哪一种：

| 想做的 | 用什么 |
|---|---|
| 用别人的功能，例如存文件 | 能力，协议第 7 节，试用 |
| 把自己的东西放进别人的页面 | 位置，第 6 节 |
| 别人那边发生了什么，跟着做 | 事件，第 6 节 |
| 提交成功以后再做，例如刷新页面 | `kit.after`，第 6 节 |
| 只有这个站点知道的事 | 做成插件类的参数，由站点传 |

不要直接引用别的插件的代码。

## 6. 写测试

照协议第 13 节的表，每条「测试」写一个。最少的一套：

```python
def test_who_can_write():
    assert anonymous.post("/notes?text=x").status_code == 401
    assert reader.post("/notes?text=x").status_code == 403
    assert writer.post("/notes?text=x").status_code == 200

def test_easy_to_maintain():
    assert check.problems(kit) == []
```

`check` 是这个仓库的 `tools/check.py`。

## 7. 发一版

1. 改 `version`，在说明的「升级记录」里加这一版。
2. 改了表：看[怎么升级](upgrade.md)。
3. 跑检查和测试，再打包。
