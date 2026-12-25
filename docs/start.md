# 怎么开始

先跑通例子，再决定写插件还是接站点。

## 要什么

Python 3.12 以上，FastAPI 0.115 以上，SQLAlchemy 2.0 以上。数据库用 PostgreSQL 14 以上，本地试用 SQLite 就行。前端要用的话，Vue 3.5 以上。

框架代码还没放进这个仓库，现在要另外装好 `eavekit`。

## 跑例子

```bash
cd examples
pip install fastapi sqlalchemy uvicorn
uvicorn notes:app
```

打开 `http://127.0.0.1:8000/docs`，能看到两个接口：一个公开，一个要登录。例子里的「登录」是假的，谁来都算站长。

## 看懂例子

`notes.py` 分两半：

1. `Notes` 是插件：一张表、一个升级步骤、一个权限、一个设置、一个定时任务、两个接口。
2. `Site` 是站点：告诉框架数据库在哪、当前是谁、有没有权限。

最后几行把它们接起来：建一个 `Kit`，建表升级，把接口合进程序。

## 接着看

- [怎么写一个插件](write-a-plugin.md)
- [站点怎么接](connect-a-site.md)
- [怎么升级](upgrade.md)
- [插件的说明怎么写](plugin-readme.md)
