<img src="docs/brand/banner.svg" width="100%" alt="屋檐 EaveKit">

# 屋檐 EaveKit

让不同的网站后台共用同一批功能插件的薄框架。站点出登录、数据库和外观，插件出功能，框架把两边接起来。

这个仓库只放框架、协议和文档。每个插件一个自己的仓库，叫 `eavekit-plugin-短名`，带着 `eavekit-plugin` 标签。

| 文件 | 内容 |
|---|---|
| `eavekit/`、`web/` | 框架，后端和前端各一半 |
| [PROTOCOL.md](PROTOCOL.md) | 协议全文，现在是 0.1。每节都标着「已定」或「草稿」 |
| [docs/start.md](docs/start.md) | 怎么开始 |
| [docs/write-a-plugin.md](docs/write-a-plugin.md) | 怎么写一个插件 |
| [docs/connect-a-site.md](docs/connect-a-site.md) | 站点怎么接 |
| [docs/upgrade.md](docs/upgrade.md) | 怎么升级 |
| [docs/plugin-readme.md](docs/plugin-readme.md) | 插件的说明怎么写 |
| [docs/icons.md](docs/icons.md) | 图标怎么画，和现有的一套图标 |
| [examples/](examples/) | 便签：最小的插件和站点，带说明和前端一半 |
| `eavekit.check` | 检查插件好不好维护，放进测试里用 |
| [CHANGELOG.md](CHANGELOG.md) | 每一版协议改了什么 |

例子只用「已定」的部分。「草稿」的部分框架代码还没有，先照它划边界、定函数，不要等它自动生效。

## 检查

```bash
pip install -e '.[dev]'
pytest && (cd web && node --test)
cd examples && python -m eavekit.check notes:kit
```

换成 PostgreSQL 测，会清空那个库的 `public`，只能指向空库：

```bash
EAVEKIT_TEST_DB=postgresql+psycopg://用户:密码@127.0.0.1/空库 pytest tests/test_kit.py tests/test_abilities.py
```

`.github/workflows/plugin.yml` 是各插件仓库共用的检查和打包，改它会影响所有插件。
