# 怎么改框架

框架越薄越好。能放进插件的，不放进来。

## 屋里有什么

| 文件 | 管什么 |
|---|---|
| `eavekit/plugin.py` | 插件能声明什么 |
| `eavekit/host.py` | 站点要提供什么 |
| `eavekit/kit.py` | 把两边接起来：核对、合接口、建表升级、位置、事件、定时、启停 |
| `eavekit/after.py` | 提交成功以后才做的事 |
| `eavekit/protocol.py` | 协议版本，公共位置和事件的名字 |
| `eavekit/check.py` | 检查插件好不好维护 |
| `eavekit/i18n.py`、`eavekit/locales/` | 多语言：格式、选语言、框架自己的文字 |
| `eavekit/i18n_check.py` | 检查插件的文字齐不齐，由 `check.py` 调用 |
| `eavekit/icon.py` | 过滤插件的图标 |
| `PROTOCOL.md`、`protocol/` | 协议，前一个是总入口 |
| `web/index.js` | 前端一半：核对插件，合菜单 |
| `web/i18n.js` | 多语言的前端一半，和后端用 `tests/i18n-cases.json` 同一份例子核对 |

框架不引用任何站点和插件的代码，后端只依赖 FastAPI 和 SQLAlchemy。

## 改之前

- 加东西先问：两个插件都要用吗？只有一个用，就留在那个插件里。
- 新的先标「试用」，几个真的插件用过，再升成「已定」。
- 「已定」的只加不改。非改不可，就是新的小版本，在 [CHANGELOG](../CHANGELOG.md) 写清旧写法换成什么。
- 协议写了、框架还没拦的，列在[协议第 16 节](../PROTOCOL.md#规矩定了框架还没拦)。补上一条就从那里去掉一条。

## 改完

```bash
pip install -e '.[dev]'
ruff check . && pytest
(cd web && node --test)
(cd examples && python -m eavekit.check notes:kit)
```

换成 PostgreSQL、MySQL、MariaDB 再各测一遍。会清空那个库，只能指向专门测试用的空库：

```bash
EAVEKIT_TEST_DB=postgresql+psycopg://用户:密码@127.0.0.1/空库 pytest tests/test_sql.py tests/test_cache.py tests/test_report.py tests/test_kit.py tests/test_abilities.py tests/test_jobs.py tests/test_declare.py tests/test_live.py
```

## 文档跟着代码走

`tests/test_docs.py` 盯着这几件事，漏了就不过：

- 文档里的 Python 和前端例子都要能跑。只是截取一段、单独跑不了的，前面写一行 `<!-- 片段 -->`。
- 仓库里互相指的链接和标题都在。
- 公开的名字都写进了[速查](api.md)，不多不少。
- 每一种 `KitError` 都写进了[报错对照](troubleshooting.md)。
- 协议的每一节只在一篇里，节号连着，每一段小标题后面都标着状态。加新的一段，状态别忘了写。
- 有英文版的（`README.en.md`、`PROTOCOL.en.md`、`docs/en/`、`protocol/en/`），节数、表格行数和代码段数与中文一样，没有漏下的中文。中文为准，改了中文，同一次提交里把英文也改掉。

一件事只写一处。规矩写在协议里，做法写在教程里，教程指向协议，不再抄一份。

## 发一版

改 `pyproject.toml` 和 `web/package.json` 的版本，在 CHANGELOG 里加一段，合并以后打标签。发布说明取 CHANGELOG 里这个版本的内容，提交信息的写法见[怎么发版](release.md#提交信息)。这个仓库的检查只测不发，安装包要自己打好放进 Releases：

```bash
pip wheel --no-deps -w dist .
npm pack ./web --pack-destination dist
(cd dist && sha256sum * > SHA256SUMS)
awk -v v=0.1.28 '/^## /{on = $2 == v; next} on' CHANGELOG.md > notes.md
gh release create v0.1.28 dist/* --verify-tag --title v0.1.28 --notes-file notes.md
```

`.github/workflows/plugin.yml` 是所有插件共用的，改它之前，先拿一个插件仓库试过。
