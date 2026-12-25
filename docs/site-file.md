# 站点的配置文件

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

[secrets]                         # 只写从哪里读，值不进这份文件
vault_key = "env:SITE_VAULT_KEY"
mail_password = "file:/run/secrets/mail"
```

| 键 | 写什么 |
|---|---|
| `version`、`sha256` | 装的是哪一版，和它的哈希 |
| `path` | 站点仓库里的文件夹，里面要有插件自己的 `pyproject.toml`。和 `version` 写一个 |
| `on` | 写 `false` 就不装 |
| `settings` | 这个站点的默认值。后台里改过的优先 |
| `args` | 创建插件时要传的，大多数插件不用 |

写错的键、没有的设置、装着的版本不对，启动时都会报错，并说是哪一个。密钥直接写在里面的，读的时候就拦下。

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

插件自己不能创建对象给别人时，例如要传一个函数，仍然在代码里建，再和 `here.plugins()` 拼在一起。

## 装和核对

```bash
python -m eavekit.site site.toml --pip > plugins.txt
pip install --no-deps --no-index --find-links vendor --require-hashes -r plugins.txt
python -m eavekit.site site.toml           # 核对装着的和写的对不对得上，部署前跑一次
```

安装包先从各插件的 Releases 下载到 `vendor/`。插件另外要的包，照旧写在站点自己的锁文件里。

## 和后台安装的关系

写在这份文件里的，由部署来装，后台里看得到、能开关，不能换版本。在后台装的不写进这份文件：服务器上的程序不该改仓库里的东西，而且很多站点的程序目录是只读的。两种都会列在插件管理的页面上，标明来自哪里，同一个插件不能两边都装。

## 新站点

最少要三样：这份文件、一个 `Host`、几行启动代码。照[站点怎么接](connect-a-site.md)写好 `Host`，把 `Kit(Site(), [...])` 里的清单换成 `here.plugins()`。
