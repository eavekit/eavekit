# 怎么发版

合并只是写完，打了标签才有人装得上。

## 改版本

四处要一样，模板带的测试会核对前三处，`eavekit.check` 核对最后一处：

| 在哪 | 写成 |
|---|---|
| `pyproject.toml` | `version = "0.2.0+eave"` |
| 插件类里的 `version` | `"0.2.0"` |
| `web/package.json` | `"0.2.0"` |
| `README.md` 的「升级记录」 | `### 0.2.0` |

`+eave` 只有 `pyproject.toml` 写。公开的包仓库不收带 `+` 的版本，所以写死 `==0.2.0+eave` 就不会装到同名的包。只写范围（例如 `eavekit>=0.1.25,<0.2`）挡不住，要先装 `vendor/` 里的框架。

| 改了什么 | 加哪一位 |
|---|---|
| 修错，行为不变 | `0.1.0` → `0.1.1` |
| 加了接口、设置、可选的东西 | `0.1.1` → `0.2.0` |
| 站点要跟着改接法 | `0.2.0` → `1.0.0` |

升级记录写四件事：改了什么，要哪一版协议，有没有升级步骤，能不能退回上一版。

## 打标签

```bash
git switch main && git pull
git tag v0.2.0
git push origin v0.2.0
```

自动检查会再测一遍，核对标签和版本，打包，发到这个仓库的 Releases。里面有三样：

| 文件 | 给谁 |
|---|---|
| `eavekit_短名-0.2.0+eave-py3-none-any.whl` | 站点的后端 |
| `eavekit-短名-web-0.2.0.tgz` | 站点的前端 |
| `SHA256SUMS` | 核对前两个有没有被换过 |

发出去的版本不改内容。发错了，就发下一版。

## 框架出了新版

1. 下载新的 `eavekit-*.whl` 放进 `vendor/`，删掉旧的。
2. 重新安装，跑一遍测试。
3. `.github/workflows/check.yml` 里 `plugin.yml@v0.1.5` 的版本跟着换。
4. 用到了新版才有的东西，再改 `pyproject.toml` 里的下限，例如 `eavekit>=0.1.5,<0.2`。没用到就不改，让还在旧版的站点也装得上。

## 发框架以前

每个插件平时只和自己 `vendor/` 里的框架一起测，站点上装的常常更新。所以框架打标签以前，在框架仓库里跑这三条：

```bash
python tools/together.py --pg postgresql+psycopg://postgres@127.0.0.1:5432 --mysql mysql+pymysql://root:密码@127.0.0.1:3306   # 全部插件的测试，都用这里的框架跑一遍，前端也交给这里的 createKit 认一遍
python tools/official.py                                                     # 官方名单换成最新发出来的版本
python tools/official.py --try                                               # 名单里的下载下来，装在一起试
```

第一条最后会说官方名单落后了哪几个。插件发了新版、框架没发的时候，名单可以先不动，跟着下一版框架走。

## 公用的检查

插件仓库的 `.github/workflows/check.yml` 只引用[框架仓库里的那一份](../.github/workflows/plugin.yml)，后面写死版本，不要另写。它依次做：

1. 看提交里有没有自动加的署名
2. `ruff check .`
3. SQLite、PostgreSQL、MySQL、MariaDB 各测一遍
4. 前端测试
5. 打包，算哈希
6. 标签是 `v` 开头的，发版

开合并请求、往里推提交、打标签时跑。合进 main 不再跑：合并前跑过，发版时还会从头跑一遍。同一个合并请求又推了新的，旧的那次会停掉。所以不要跳过合并请求直接推 main。
