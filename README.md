<img src="docs/brand/banner.svg" width="100%" alt="屋檐 EaveKit">

# 屋檐 EaveKit

简体中文 | [English](README.en.md)

[![版本](https://img.shields.io/github/v/release/eavekit/eavekit?label=%E7%89%88%E6%9C%AC)](https://github.com/eavekit/eavekit/releases/latest)
[![测试](https://img.shields.io/github/actions/workflow/status/eavekit/eavekit/check.yml?event=pull_request&label=%E6%B5%8B%E8%AF%95)](https://github.com/eavekit/eavekit/actions/workflows/check.yml)
[![协议](https://img.shields.io/badge/dynamic/regex?url=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit%2Fmain%2Feavekit%2Fprotocol.py&search=PROTOCOL%20%3D%20.%28%5B0-9%5D%2B%29%2C%20%28%5B0-9%5D%2B%29.&replace=$1.$2&label=%E5%8D%8F%E8%AE%AE&color=blue)](PROTOCOL.md)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit%2Fmain%2Fpyproject.toml&label=Python)](https://www.python.org/downloads/)
[![许可证](https://img.shields.io/github/license/eavekit/eavekit?label=%E8%AE%B8%E5%8F%AF%E8%AF%81)](LICENSE)

用插件搭建网站后台的轻量框架，登录、备份、检索、评论等功能写一次，多个站点共用。

站点提供登录、数据库和外观，插件提供功能，框架负责连接两边：接口、建表、数据库升级和定时任务。

## 示例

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

站点将插件写入清单即可使用：

<!-- 片段 -->
```python
kit = Kit(Site(), [Hello()])
kit.prepare()
app.include_router(kit.router(), prefix="/api")
```

接口没有写明访问权限时，框架拒绝启动，并指出是哪一个接口。

## 安装

安装包只通过 [Releases](https://github.com/eavekit/eavekit/releases) 发布，下载后先核对哈希再安装：

```bash
sha256sum -c --ignore-missing SHA256SUMS
pip install ./eavekit-*.whl
```

PyPI 和 npm 上没有屋檐的安装包。名为 `eavekit`、`eavekit-web`、`sunlatch` 或 `eavekit-…` 的包均非官方发布，请勿安装。安装插件前先安装框架，避免 `pip` 从 PyPI 下载同名的包。

## 文档

| 内容 | 文档 |
|---|---|
| 快速开始 | [怎么开始](docs/start.md) |
| 编写插件 | [怎么写一个插件](docs/write-a-plugin.md)、[常用写法](docs/cookbook.md)、[怎么测](docs/test-a-plugin.md)、[怎么发版](docs/release.md) |
| 接入站点 | [站点怎么接](docs/connect-a-site.md)、[站点的配置文件](docs/site-file.md)、[怎么升级](docs/upgrade.md) |
| 查询名称和报错 | [速查](docs/api.md)、[报错对照](docs/troubleshooting.md) |
| 编写说明和绘制图标 | [插件的说明怎么写](docs/plugin-readme.md)、[图标怎么画](docs/icons.md) |
| 参与框架开发 | [怎么改框架](docs/contribute.md) |

## 协议

站点和插件都遵守[协议](PROTOCOL.md)，当前版本为 0.1，按主题分成七篇，每一段标注「已定」「试用」或「草稿」。

插件自带所需的文件，只管理自己的数据表，并写明停用和移除的方法。

## 插件

每个插件一个仓库，名称为 `eavekit-plugin-短名`，并带有 [`eavekit-plugin`](https://github.com/search?q=topic%3Aeavekit-plugin+org%3Aeavekit&type=repositories) 标签。最简单的示例是[便签](https://github.com/eavekit/eavekit-plugin-notes)，编写新插件请从[插件模板](https://github.com/eavekit/eavekit-plugin-template)开始。

## 升级记录

各版本的更新内容、升级方法和能否回退，见 [CHANGELOG.md](CHANGELOG.md)。

## 许可证

[Apache-2.0](LICENSE)。可自由使用和修改，修改过的文件需要注明。
