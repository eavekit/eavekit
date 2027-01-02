# 站点的配置文件

简体中文 | [English](en/site-file.md)

插件的代码都在各自的仓库里，站点只留一份文件，写清装哪些、哪一版、怎么设。换插件、换版本，看这一份的改动就够了。

不想用文件的，照旧在代码里写 `Kit(Site(), [Notes()])`，两种都行。

## 写成什么样

```toml
[plugins.notes]
version = "0.2.0"
sha256 = "Releases 里 SHA256SUMS 写的后端安装包的哈希"
settings = { notes_max = 50 }

[plugins.door]                    # 只给自己站点用的，代码就在站点仓库里
path = "plugins/door"

[plugins.comments]
version = "0.2.0"
sha256 = "…"
on = false                        # 先不装，设置留着

[replace]                         # 插件要的另一个插件，用别的顶替；能力由站点自己给的写 site
"eavekit/eavekit-plugin-mail" = "site"

[secrets]                         # 只写从哪里读，值不进这份文件
vault_key = "env:SITE_VAULT_KEY"
mail_password = "file:/run/secrets/mail"
```

| 键 | 写什么 |
|---|---|
| `version`、`sha256` | 装的是哪一版，和后端安装包的哈希 |
| `web` | 前端安装包的哈希，要用 `--get` 或 `--web` 时写 |
| `path` | 站点仓库里的文件夹，里面要有插件自己的 `pyproject.toml`。和 `version` 写一个 |
| `on` | 写到的就是要，写 `false` 才不要。不要的不引用它的代码、不建表、不跑任务 |
| `fixed` | 写 `true` 的不能在后台关掉，例如登录 |
| `settings` | 这个站点的默认值。后台里改过的优先 |
| `skip` | 插件自己说坏了不能跳过，这个站点允许跳过。登录、安全防护和管权限的插件不能写 |
| `force` | 版本对不上也加载，写 `"插件版本@框架版本"`，例如 `"0.2.1@0.1.10"`。两个版本有一个变了就作废 |
| `args` | 创建插件时要传的，大多数插件不用。值写成 `"secret:名字"` 的，换成 `[secrets]` 里那一个 |

写错的键、没有的设置、装着的版本不对，启动时都会报错，并说是哪一个。密钥直接写在里面的，读的时候就拦下。

## 官方名单

第一行写上 `official = true`，就把官方的插件都放进来，不用自己抄版本和哈希：

```toml
official = true

[plugins.login]
settings = { login_origin = "https://admin.example.com" }

[secrets]
safety_key = "file:keys/safety"   # 安全防护要的主密钥，第一次装时生成，见下面

[plugins.writing]                 # 名单里默认关的，写到就是打开
[plugins.publish]

[plugins.backup]
on = false                        # 默认开的，不要就写明
```

名单跟着框架走，在 [`eavekit/official.toml`](../eavekit/official.toml)，写法和这份文件一样，里面的版本装在一起试过。升级框架，名单也跟着换；想停在某一版，自己写上 `version` 和 `sha256`。

| 默认 | 插件 |
|---|---|
| 开 | 安全防护（不能在后台关）、登录（不能在后台关）、备份、插件管理（不能在后台关） |
| 关 | 单点登录、邮件、告警、评论、发布、写作、网站上线、访问统计、检索、网盘、照片识别、访客登录、赞助名单、软件下载、收集、数据库、便签、快传 |

用了插件管理，要把 `Kit` 换成它的 `LiveKit`；不想要的写 `[plugins.manager]` 加 `on = false`。

名单只管写了 `official = true` 的站点，别的站点照旧。

## 站点怎么接

<!-- 片段 -->
```python
from eavekit import Host, Kit, site

here = site.read("site.toml")

class Site(Host):
    def setting(self, key, default=None):
        return changed.get(key, here.settings.get(key, default))   # changed 是后台改过、存在库里的

kit = Kit(Site(), here.plugins())
key = here.secret("vault_key")    # 用的时候再读，不要存到别处
```

要自己创建插件的，例如要传一个函数，或者每台机器开的不一样、升级数据库时却要全部的，用 `here.kinds()` 拿到类：`{名字: 类}`，关着的也在内。

用插件管理的，写 `Manager(folder, fixed=here.fixed)`。写了 `[replace]`、`skip` 或 `force` 的，建 `Kit` 时加上 `**here.kit`。

站点允许跳过坏插件的，两处都写：`Kit(Site(), here.plugins(tolerate=True), tolerate=True, **here.kit)`。这样连引用时就出错的也能跳过。

## 装和核对

```bash
python -m eavekit.site site.toml --get vendor             # 从 Releases 下载到 vendor/，核对哈希，要先装好并登录 gh
python -m eavekit.site site.toml --pip > plugins.txt
pip install --no-deps --no-index --find-links vendor --require-hashes -r plugins.txt
python -m eavekit.site site.toml                          # 核对装着的和写的对不对得上，部署前跑一次
python -m eavekit.site site.toml --web web/package.json   # 前端装的是不是同一版
```

`--pip` 只列插件自己，关着的也列上，打开时不用再装。它们另外要的包写进站点自己的锁文件，用 uv 的可以一起锁：

```bash
python -m eavekit.site site.toml --pip | uv pip compile pyproject.toml - --generate-hashes --find-links vendor -o requirements.lock
```

## 密钥从哪来

插件要用的主密钥由站点给，插件自己不读文件。新站第一次装时让它生成：

```bash
python -m eavekit.site site.toml --new-key safety_key
```

`[secrets]` 里要先写好 `safety_key = "file:keys/safety"`。它生成 32 字节的随机数，写进那个文件，只有自己能读，不显示出来；已经有了就不动。**另外抄一份放在服务器以外**，丢了它，用它加密的东西再也解不开。钥匙所在的文件夹不要提交进仓库。

## 和后台安装的关系

写在这份文件里的，由部署来装，后台里看得到、能开关，不能换版本。在后台装的不写进这份文件：服务器上的程序不该改仓库里的东西，而且很多站点的程序目录是只读的。两种都会列在插件管理的页面上，标明来自哪里，同一个插件不能两边都装。

## 新站点

最少要三样：这份文件、一个 `Host`、几行启动代码。照[站点怎么接](connect-a-site.md)写好 `Host`，把 `Kit(Site(), [...])` 里的清单换成 `here.plugins()`。
