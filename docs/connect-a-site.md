# 站点怎么接

已经有后台的站点不用重来，填几个函数就能装插件。

## 1. 写一个 Host

```python
class Site(Host):
    capabilities = frozenset({"step_up"})   # 站点有的能力，没有就不写

    def engine(self): ...
    def session(self): ...                   # 接口以外用
    def db(self): return Depends(...)        # 接口用，不替插件提交
    def user(self, *perms): return Depends(...)
    def can(self, user, perm): ...
    def setting(self, key, default=None): ... # 从内存读
```

- `db()` 和 `user()` 里面要用**同一个**取会话的依赖，不然一个请求会占两个连接。
- 没有用户表的站点，`user()` 固定返回一个 `id = 1` 的对象。
- 设置在启动时读进内存，改的时候等提交成功再更新内存里的那份。
- 有反向代理的，要改写 `client_ip`，不然所有人看起来都是同一个地址。

每个函数的要求见[协议第 9 节](../PROTOCOL.md)。

## 2. 列出插件

```python
kit = Kit(Site(), [Notes(), Search(...)])
```

一个文件只放这份清单，加插件、去插件都只改这里。

## 3. 建表

二选一：

- **启动时做**：`kit.prepare()`。简单，要求平时的数据库账号能建表。
- **命令行做**：用能建表的账号跑 `kit.prepare(engine=...)`，服务启动时只调 `kit.check()`。平时的账号权限更小，更稳妥。

同一时间只让一个进程做。

## 4. 合接口、开定时

```python
app.include_router(kit.router(), prefix="/admin/api")
kit.start()                 # 关闭时 kit.stop()
kit.run_tasks(db)           # 站点自己的循环里，每分钟一次
```

合完以后，用 `kit.polls` 和 `kit.large_bodies` 调整日志和请求大小的限制，把 `kit.public_routes` 打出来看一遍：公开的都应该公开吗？

## 5. 接前端

```js
export const kit = createKit({
  host: { api, can },
  plugins: [notesPlugin({ menus: [{ path: '/notes', title: '便签', component: () => import('./views/Notes.vue') }] })]
})
```

把 `kit.menus` 交给站点的路由和侧栏。页面自己写，用自己的样式。

## 6. 和自己的升级工具一起用

每张表只归一边管。用 Alembic 的，让它跳过插件的表，不然自动比对会生成删表的语句：

```python
skip = set(kit.tables)

def include_name(name, type_, parent_names):
    return not (type_ == "table" and name in skip)
```

卸掉的插件，表还在，要继续写在 `skip` 里。

## 接好以后查一遍

- 没登录调一遍所有接口，除了公开的都应该是 401。
- 把每个插件单独去掉，都能启动。
- 只给一个数据库连接，把页面点一遍，没有卡住的。
- 从备份恢复一次，插件的数据也在。
