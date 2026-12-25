# 屋檐 EaveKit

让不同的网站后台共用同一批功能插件的薄框架。站点出登录、数据库和外观，插件出功能，框架把两边接起来。

现在这里只有协议，框架代码以后再放进来。

| 文件 | 内容 |
|---|---|
| [PROTOCOL.md](PROTOCOL.md) | 协议全文，现在是 0.1。每节都标着「已定」或「草稿」 |
| [docs/start.md](docs/start.md) | 怎么开始 |
| [docs/write-a-plugin.md](docs/write-a-plugin.md) | 怎么写一个插件 |
| [docs/connect-a-site.md](docs/connect-a-site.md) | 站点怎么接 |
| [docs/upgrade.md](docs/upgrade.md) | 怎么升级 |
| [docs/plugin-readme.md](docs/plugin-readme.md) | 插件的说明怎么写 |
| [examples/](examples/) | 便签：最小的插件和站点，带说明和前端一半 |
| [tools/check.py](tools/check.py) | 检查插件好不好维护，放进测试里用 |
| [CHANGELOG.md](CHANGELOG.md) | 每一版协议改了什么 |

例子只用「已定」的部分。「草稿」的部分框架代码还没有，先照它划边界、定函数，不要等它自动生效。

## 检查

```bash
cd examples && python ../tools/check.py notes:kit
pytest
```
