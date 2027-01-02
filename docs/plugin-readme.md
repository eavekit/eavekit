# 插件的说明怎么写

每个插件一份 `README.md`，放在仓库最外层。打开仓库就是介绍，往下翻就是全部说明，不用再点进别的文件夹。

它随安装包一起走，站点装好以后也读得到。`eavekit.check` 会拿设置、权限、接口、数据表四节和代码对照，不多不少才过。

## 仓库里各放哪

```text
eavekit-plugin-notes/
  README.md           介绍和说明
  README.en.md        英文说明，可以没有
  CHANGELOG.md        更新日志，每个版本一段
  pyproject.toml      名字、版本、依赖
  eavekit_notes/      后端，图标 icon.svg 也在这里
  web/                前端
  tests/              测试
  docs/               头图，和 README 放不下的长文
  vendor/             框架的安装包
  .github/workflows/  引用公用的检查
```

`pyproject.toml` 里写上 `readme = "README.md"`，说明才会进安装包。

## 照着写

开头依次是头图、名称、徽标、一句简介，中间九个标题，结尾是「开发」和「许可证」，次序固定。九个标题一个都不能少，没有内容就写「没有。」。需要展开的内容在这些标题下面用三级标题。

表格第一格用反引号写准确的键，检查就靠它。别的地方随便写。现成的样子见[便签](https://github.com/eavekit/eavekit-plugin-notes)。

````markdown
<img src="docs/banner.svg" width="100%" alt="便签：最小的一间，照着它盖">

# 便签

徽标，见下面「徽标」一节。

一句简介，和 `pyproject.toml` 的 `description` 相同。

## 做什么

- 三到六条，一条一句，写看得见的好处

不做的：写清楚，免得白装一趟。

## 安装和开关

```bash
pip install vendor/*.whl
```

```python
kit = Kit(Site(), [Notes()])
```

1. 不办就用不了的事，按先后列，例如哪个设置必须填。

要哪一版协议、哪种数据库、要另外装什么。
怎么关：去掉，还是改哪个设置。

## 依赖

照这个次序，没有的那几项不写，全都没有就写「没有。」：

- 必须有的：插件和能力，缺了启动报错。
- 有就用的：没有时少了什么。
- 给别人用的：能力有哪些函数；自己会发的事件，带什么参数，什么时候发；往哪些公共位置放了什么。
- 会连的外部服务，连不上时怎样。
- 被仓库外面直接用到的路径，例如部署脚本调的文件。

## 设置

| 键 | 名称 | 默认 | 说明 |
|---|---|---|---|
| `notes_max` | 最多几条 | 100 | 到了就不能再写 |

## 权限

| 键 | 能做什么 | 建议给谁 |
|---|---|---|
| `notes:edit` | 写便签 | 普通成员 |

## 接口

| 接口 | 谁能调 | 做什么 |
|---|---|---|
| `POST /notes` | `notes:edit` | 写一条 |

## 数据表

| 表 | 存什么 | 有没有个人信息 |
|---|---|---|
| `notes_items` | 便签内容、谁写的 | 有 |

## 停用和移除

停用后数据怎样，别人指着它的地方显示什么。
彻底不要了，删哪些表、哪些目录、哪些记录。

## 升级记录

各版本的更新内容、升级方法和能否回退，见 [CHANGELOG.md](CHANGELOG.md)。

## 开发

```bash
pip install vendor/*.whl
pip install --find-links vendor -e '.[dev]'
pytest && (cd web && node --test)
```

[测试方法](https://github.com/eavekit/eavekit/blob/main/docs/test-a-plugin.md) · [发版方法](https://github.com/eavekit/eavekit/blob/main/docs/release.md)

## 许可证

[Apache-2.0](LICENSE)
````

- 接口地址不含站点加的前缀，带参数的照代码写，例如 `GET /notes/{id}`。接口很多时，可以分几个小节，每节一张表。
- 沿用老表的，在那一行写上「沿用」。
- 放文件的目录写在数据表那一节的表格下面，说明要不要备份。

## 徽标

放在名称下面，一行一个，依次是版本、测试、框架、Python、许可证。公开仓库照下面写，把 `eavekit-plugin-notes` 换成自己的仓库名，数值会自动读取：

```markdown
[![版本](https://img.shields.io/github/v/release/eavekit/eavekit-plugin-notes?label=%E7%89%88%E6%9C%AC)](https://github.com/eavekit/eavekit-plugin-notes/releases/latest)
[![测试](https://img.shields.io/github/actions/workflow/status/eavekit/eavekit-plugin-notes/check.yml?event=pull_request&label=%E6%B5%8B%E8%AF%95)](https://github.com/eavekit/eavekit-plugin-notes/actions/workflows/check.yml)
[![框架](https://img.shields.io/badge/dynamic/regex?url=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit-plugin-notes%2Fmain%2Fpyproject.toml&search=eavekit%3E%3D%28%5B0-9.%5D%2B%29&replace=%E2%89%A5%20$1&label=%E6%A1%86%E6%9E%B6&color=blue)](https://github.com/eavekit/eavekit/releases)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit-plugin-notes%2Fmain%2Fpyproject.toml&label=Python)](https://www.python.org/downloads/)
[![许可证](https://img.shields.io/github/license/eavekit/eavekit-plugin-notes?label=%E8%AE%B8%E5%8F%AF%E8%AF%81)](LICENSE)
```

徽标服务读不到私有仓库。私有仓库的版本、框架和 Python 写成固定数值，例如 `https://img.shields.io/badge/Python-%E2%89%A5%203.12-blue`，并在测试里和 `pyproject.toml` 核对；测试用 GitHub 自带的 `actions/workflows/check.yml/badge.svg`。公开以后再换成上面的写法。

## 英文说明

可以没有。有的话放在 `README.en.md`，和中文版一节对一节，名称下面互相链接，中文版写第一行，英文版写第二行：

```markdown
简体中文 | [English](README.en.md)
[简体中文](README.md) | English
```

- 以中文版为准，检查和安装包也只看中文版。改了中文版，同一次提交里把英文版也改掉。
- 九个标题依次写成 What it does、Install and turn on、Dependencies、Settings、Permissions、API、Tables、Disable and remove、Upgrade notes，结尾是 Development 和 License。
- 界面上的词照 `locales/en.json` 写。「升级记录」不写版本号，只链接更新日志，发版时少改一处。
- 更新日志只写中文。

## 更新日志

写在 `CHANGELOG.md`，最新的版本在最前，每个版本固定三项，发版时原样放进 GitHub 的发布说明：

```markdown
# 更新日志

## 0.2.0 - 2026-12-31

**更新内容**

- 新增设置“最多条数”。

**升级**

- 换上新版本后重启即可，无需迁移数据。

**回退**

- 可直接换回 0.1.0。
```

- 一条写一处更改，写使用者看得到的变化，不写开发过程。
- 升级写清最低框架版本有没有变、有没有升级步骤、哪些设置或写法要跟着改。
- 回退写清能换回哪个版本、数据会怎样。以前没有记录的写“未记录”，不要猜。
- 还没发版的，日期写“未发布”，打标签以前改成发布日期。

## 守几条

- 开头可以俏皮，不夸张。没做到的，不写成会。
- 写给第一次看到它的人，不写开发过程。
- 不写密钥、真实域名、真实的人名和数据。
- 命令和例子自己先跑一遍，再贴上来。
- 测试和发版的做法各家一样，只放链接，不抄。
- 太长的单独放 `docs/`，README 里留一句和链接。
