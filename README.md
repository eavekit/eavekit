<img src="docs/brand/banner.svg" width="100%" alt="屋檐 EaveKit">

# 屋檐 EaveKit

登录、备份、检索、评论，哪个网站后台都要。写过一遍的，不想再写第二遍。

屋檐是一层很薄的框架：站点出地基，也就是登录、数据库和外观；插件带着功能搬进来；接口、建表、升级、定时，框架替两边接好。

## 一间房有多大

```python
from eavekit import Plugin, public
from fastapi import APIRouter


class Hello(Plugin):
    name = "hello"
    title = "打招呼"
    protocol = "0.1"

    def routers(self):
        api = APIRouter(prefix="/hello")

        @api.get("", dependencies=[public("打个招呼，不含数据")])
        def hello():
            return {"say": "屋里请"}

        return [api]
```

站点把它写进清单，就住进来了：

<!-- 片段 -->
```python
kit = Kit(Site(), [Hello()])
kit.prepare()
app.include_router(kit.router(), prefix="/api")
```

忘了写谁能调这个接口？框架不让启动，还会说是哪一个。

## 请进门

安装包只在这里的 [Releases](https://github.com/eavekit/eavekit/releases)，下载以后核对哈希再装：

```bash
sha256sum -c --ignore-missing SHA256SUMS
pip install ./eavekit-*.whl
```

PyPI 和 npm 上没有我们的包。那边要是有叫 `eavekit`、`eavekit-web`、`sunlatch` 或 `eavekit-某某` 的，都不是我们放的，别装。装插件也先装好框架，免得 `pip` 自己跑去 PyPI 找。

## 从哪进门

| 你想 | 看这里 |
|---|---|
| 先跑起来瞧瞧 | [怎么开始](docs/start.md) |
| 盖一间，写个插件 | [怎么写一个插件](docs/write-a-plugin.md)、[常用写法](docs/cookbook.md)、[怎么测](docs/test-a-plugin.md)、[怎么发版](docs/release.md) |
| 请插件回家，接到自己的站点 | [站点怎么接](docs/connect-a-site.md)、[站点的配置文件](docs/site-file.md)、[怎么升级](docs/upgrade.md) |
| 查一个名字，或者启动时报错了 | [速查](docs/api.md)、[报错对照](docs/troubleshooting.md) |
| 写说明，画图标 | [插件的说明怎么写](docs/plugin-readme.md)、[图标怎么画](docs/icons.md) |
| 改屋檐自己 | [怎么改框架](docs/contribute.md) |

## 邻里公约

规矩都在[协议](PROTOCOL.md)里，现在是 0.1，按主题分成七篇，每一段标着「已定」「试用」或「草稿」。每一版改了什么，看 [CHANGELOG](CHANGELOG.md)。

自己的东西自己带，自己的表自己管，要走也写清楚怎么走。

## 左邻右舍

每个插件一个仓库，叫 `eavekit-plugin-短名`，都带着 [`eavekit-plugin`](https://github.com/search?q=topic%3Aeavekit-plugin+org%3Aeavekit&type=repositories) 标签。最小的一间是[便签](https://github.com/eavekit/eavekit-plugin-notes)，想自己盖就从[插件模板](https://github.com/eavekit/eavekit-plugin-template)开始。

## 许可证

[Apache-2.0](LICENSE)。拿去用、拿去改都行，改过的地方写一声。
