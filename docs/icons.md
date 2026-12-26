# 图标怎么画

线条是插件的外形，朱红的实心块是它经手的东西。每个图标只有一处实心。

## 规则

1. 画布 24×24 格，四周至少留 1 格空白。
2. 线宽 2 格，线头平切，转角是尖的。只有本来就圆的东西才画圆。
3. 实心块只有一处，画插件经手的东西，短边不小于 3 格。
4. 实心块和线之间留 1 格空隙，或者整块盖在线头上，不然单色时会糊成一团。
5. 颜色只写两个：线用 `currentColor`，实心用 `var(--eave-accent, currentColor)`。站点没设 `--eave-accent` 时就是单色。
6. 不放文字、渐变、阴影和别家的商标。屋顶留给框架，插件不画。
7. 画完缩到 16 像素、只用一种颜色看一眼，认得出才算好。

## 文件

放在后端包里，和 `__init__.py` 同级，名字固定叫 `icon.svg`，不超过 4 KB。没有这个文件，站点就用默认图标。

只能用 `svg`、`g`、`path`、`circle`、`ellipse`、`rect`、`line`、`polyline`、`polygon` 和画图用的属性，别的一律不许。

## 模板

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
  <path fill="none" stroke="currentColor" stroke-width="2" d="外形"/>
  <path fill="var(--eave-accent, currentColor)" d="实心块"/>
</svg>
```

朱红在浅色底上用 `#d6432b`，深色底上用 `#ff7a5e`。

要跟着主题变色，得把 SVG 直接嵌进页面。用 `<img>` 引用时拿不到页面的颜色，线会是黑的，这种地方用 `-tile.svg` 方牌，它自带底色。

## 现有的图标

| 方牌 | 插件 | 线条图标 | 外形 | 实心 |
|---|---|---|---|---|
| <img src="icons/search-tile.svg" width="56" alt="检索图标"> | 检索 | [`search.svg`](icons/search.svg) | 放大镜 | 找到的那一条 |
| <img src="icons/transfer-tile.svg" width="56" alt="快传图标"> | 快传 | [`transfer.svg`](icons/transfer.svg) | 两台设备的边框 | 正在传过去的文件 |
| <img src="icons/drive-tile.svg" width="56" alt="网盘图标"> | 网盘 | [`drive.svg`](icons/drive.svg) | 云 | 云下面的硬盘 |
| <img src="icons/photos-tile.svg" width="56" alt="照片识别图标"> | 照片识别 | [`photos.svg`](icons/photos.svg) | 取景框 | 框住的画面 |
| <img src="icons/login-tile.svg" width="56" alt="登录图标"> | 登录 | [`login.svg`](icons/login.svg) | 一扇门 | 锁孔 |
| <img src="icons/sso-tile.svg" width="56" alt="单点登录图标"> | 单点登录 | [`sso.svg`](icons/sso.svg) | 一把钥匙 | 同一个身份 |
| <img src="icons/mail-tile.svg" width="56" alt="邮件图标"> | 邮件 | [`mail.svg`](icons/mail.svg) | 信封 | 封口 |
| <img src="icons/alerts-tile.svg" width="56" alt="告警图标"> | 告警 | [`alerts.svg`](icons/alerts.svg) | 铃铛 | 铃舌 |
| <img src="icons/backup-tile.svg" width="56" alt="备份图标"> | 备份 | [`backup.svg`](icons/backup.svg) | 往回转的箭头 | 存下来的那一份 |
| <img src="icons/comments-tile.svg" width="56" alt="评论图标"> | 评论 | [`comments.svg`](icons/comments.svg) | 先说的一句 | 接着回的一句 |
| <img src="icons/publish-tile.svg" width="56" alt="发布图标"> | 发布 | [`publish.svg`](icons/publish.svg) | 网页窗口 | 送上去的新版本 |
| <img src="icons/writing-tile.svg" width="56" alt="写作图标"> | 写作 | [`writing.svg`](icons/writing.svg) | 笔和一行字 | 笔帽 |
| <img src="icons/collect-tile.svg" width="56" alt="收集图标"> | 收集 | [`collect.svg`](icons/collect.svg) | 敞口的收件盒 | 交进来的一份 |
| <img src="icons/database-tile.svg" width="56" alt="数据库图标"> | 数据库 | [`database.svg`](icons/database.svg) | 圆筒 | 占地方的那一块 |
| <img src="icons/notes-tile.svg" width="56" alt="便签图标"> | 便签 | [`notes.svg`](icons/notes.svg) | 一张便签 | 折起的角 |
| <img src="icons/deploy-tile.svg" width="56" alt="网站上线图标"> | 网站上线 | [`deploy.svg`](icons/deploy.svg) | 服务器的托盘 | 换上去的那一版 |
| <img src="icons/downloads-tile.svg" width="56" alt="软件下载图标"> | 软件下载 | [`downloads.svg`](icons/downloads.svg) | 接东西的托盘 | 落下来的安装包 |
| <img src="icons/visitor-tile.svg" width="56" alt="访客登录图标"> | 访客登录 | [`visitor.svg`](icons/visitor.svg) | 挂着的访客牌 | 牌上的头像 |
| <img src="icons/visits-tile.svg" width="56" alt="访问统计图标"> | 访问统计 | [`visits.svg`](icons/visits.svg) | 一排柱子 | 人最多的那天 |
| <img src="icons/sponsor-tile.svg" width="56" alt="赞助名单图标"> | 赞助名单 | [`sponsor.svg`](icons/sponsor.svg) | 敞着口的盒子 | 放进来的一枚 |
| <img src="icons/manager-tile.svg" width="56" alt="插件管理图标"> | 插件管理 | [`manager.svg`](icons/manager.svg) | 摆好的三格 | 正要装上的一个 |
| <img src="icons/safety-tile.svg" width="56" alt="安全防护图标"> | 安全防护 | [`safety.svg`](icons/safety.svg) | 一面盾 | 盾后面护着的 |
| <img src="icons/sunlatch-tile.svg" width="56" alt="窗闩图标"> | 窗闩 | [`sunlatch.svg`](icons/sunlatch.svg) | 两扇窗 | 横着的窗闩 |

## 主标志

飞檐，在 [`brand/`](brand/)：`logo.svg` 跟随页面颜色，`logo-light.svg` 用在浅色底，`logo-dark.svg` 用在深色底。后台“插件”页里框架自己那一行用包里的 [`icon.svg`](../eavekit/icon.svg)，是缩成 24 格的同一个。
