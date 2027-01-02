# 怎么开始

简体中文 | [English](en/start.md)

几分钟，跑起一个站点，里面住着一个插件。

## 要什么

Python 3.12 以上。数据库先用 SQLite，不用装；正式用时换成 PostgreSQL 14 以上，也能用 MySQL 8.4、MariaDB 10.11 以上。写前端才需要 Vue 3.5 以上。

`eavekit` 还不在公开的软件源上，从这个仓库装。

## 跑起来

```bash
git clone https://github.com/eavekit/eavekit && cd eavekit/examples
python3 -m venv .venv && . .venv/bin/activate
pip install -e .. uvicorn
uvicorn notes:app
```

另开一个终端，问问有几条便签：

```bash
curl http://127.0.0.1:8000/api/notes/count
# {"count":1}
curl http://127.0.0.1:8000/api/notes -H 'Content-Type: application/json' -d '{"text": "hello"}'
# {"ok":true}
curl http://127.0.0.1:8000/api/notes/count
# {"count":2}
```

第一条是插件搬进来时自己写的。也可以打开 `http://127.0.0.1:8000/docs` 用鼠标点。

这个例子的登录是假的，谁来都算站长；数据在内存里，关掉就没了。

## 看懂它

[`examples/notes.py`](../examples/notes.py) 不到一百行，分三段：

| 哪一段 | 干什么 |
|---|---|
| `Notes` | 插件：一张表、一个升级步骤、一个权限、一个设置、一个定时任务、两个接口 |
| `Site` | 站点：数据库在哪、当前是谁、有没有权限 |
| 最后几行 | 建一个 `Kit`，建表，把接口合进程序 |

## 动动手

1. 把 `add` 里的 `user=host.user("notes:edit"), ` 删掉，`user.id` 换成 `1`，重新启动。框架会拦下来，说 `/notes` 没有认人。
2. 改回去，再给 `Notes` 加一行 `needs = ("mail",)`。它会说站点没有提供 `mail`。

漏掉的事在启动时就说，不留到半夜。

## 接着往哪走

- 想盖一间：[怎么写一个插件](write-a-plugin.md)
- 想请插件回家：[站点怎么接](connect-a-site.md)
