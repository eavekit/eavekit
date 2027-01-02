"""多语言：格式、按请求选语言、缺翻译用中文、通知按人分。"""
import copy
import json
import pickle
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from eavekit import Host, Kit, KitError, Permission, Plugin, Refuse, Setting, i18n, i18n_check, public, site, tables

CASES = json.loads((Path(__file__).parent / "i18n-cases.json").read_text("utf-8"))  # 和前端同一份


def pack(folder, monkeypatch, name, **catalogs):
    """造一个带 locales 的包。"""
    (folder / name / "locales").mkdir(parents=True)
    (folder / name / "__init__.py").write_text("", "utf-8")
    for lang, words in catalogs.items():
        (folder / name / f"locales/{lang.replace('_', '-')}.json").write_text(words if isinstance(words, str) else json.dumps(words, ensure_ascii=False), "utf-8")
    monkeypatch.syspath_prepend(str(folder))
    monkeypatch.delitem(sys.modules, name, raising=False)
    return name


@pytest.fixture
def T(tmp_path, monkeypatch):
    i18n.load.cache_clear()
    return i18n.of(pack(tmp_path, monkeypatch, "eavekit_some", zh_CN={"full": "已满 {most} 条", "only": "只有中文", "in": "{what}不行", "plugin.title": "样品", "bad": "{"},
                        en={"full": "Limit of {most} reached", "in": "{what} failed", "plugin.title": "Sample"}))


@pytest.mark.parametrize("text,lang,args,want", CASES["render"])
def test_render(text, lang, args, want):
    assert i18n.render(text, lang, args) == want


@pytest.mark.parametrize("text", CASES["bad"])
def test_bad_format(text):
    with pytest.raises(ValueError):
        i18n.parse(text)


@pytest.mark.parametrize("asked,have,want", CASES["pick"])
def test_pick(asked, have, want):
    assert i18n.pick(asked, have) == want


def test_text_is_chinese_everywhere_else(T):
    """存库、拼接、转 JSON 都是中文，老站点看不出区别。"""
    said = T("full", most=3)
    assert said == "已满 3 条" and f"{said}。" == "已满 3 条。" and json.loads(json.dumps(said)) == said
    assert (said.to("en"), said.to("en-US"), said.to("fr"), said.to("zh-TW")) == ("Limit of 3 reached", "Limit of 3 reached", "已满 3 条", "已满 3 条")
    assert T("only").to("en") == "只有中文" and T("none") == "none" and T("bad") == "{"
    assert T("in", what=T("full", most=1)).to("en") == "Limit of 1 reached failed"
    for again in (copy.deepcopy(said), pickle.loads(pickle.dumps(said))):
        assert again.to("en") == "Limit of 3 reached"
    with create_engine("sqlite://").connect() as db:
        assert db.execute(text("select :x"), {"x": said}).scalar() == "已满 3 条"


def test_local_goes_inside(T):
    some = [Setting("k", T("only"), 1, help=T("full", most=2)), Permission("a", "普通文字")]
    got = i18n.local({"x": some, "n": 1, "t": (T("full", most=1),)}, "en")
    assert got["x"][0].help == "Limit of 2 reached" and got["x"][0].key == "k" and got["x"][1] is some[1] and got["t"] == ("Limit of 1 reached",)
    assert i18n.local(T("full", most=1)) == "已满 1 条"
    with i18n.speaking("en"):
        assert i18n.local(T("full", most=1)) == "Limit of 1 reached"
    assert i18n.current() == "zh-CN"


def test_about(T):
    new, old = (type("P", (Plugin,), {"name": "p", "title": "样品", "about": "简介", "__module__": m})() for m in ("eavekit_some", "nowhere"))
    assert [x.to("en") for x in i18n.about(new)] == ["Sample", "简介"] and i18n.about(old) == ("样品", "简介")


@pytest.mark.parametrize("catalogs,why", [({"zh_CN": "{"}, "不是 JSON"), ({"zh_CN": {"a": {"b": "c"}}}, "一层"), ({"en": {}}, "没有 locales")])
def test_broken_files(tmp_path, monkeypatch, catalogs, why):
    i18n.load.cache_clear()
    with pytest.raises(KitError, match=why):
        i18n.of(pack(tmp_path, monkeypatch, "eavekit_bad", **catalogs))


class Site(Host):
    def __init__(self, *languages):
        self.languages, self.sent = languages or Host.languages, []

    def session(self):
        return nullcontext()

    def notify(self, db, user_ids, kind, title, body="", link=""):
        self.sent.append((list(user_ids), title, body))

    def languages_of(self, db, ids):
        return {2: "en", 3: "en-GB", 4: "fr"}


def door(T, site):
    api = APIRouter(dependencies=[public("测试")])

    @api.get("/sync")
    def sync():
        raise Refuse(T("full", most=5), 409)

    @api.get("/async")
    async def later():
        raise Refuse(T("full", most=5), 409)

    @api.get("/old")
    def old():
        raise Refuse("老写法")

    @api.get("/list")
    def some():
        return i18n.local([T("full", most=5)])

    @api.websocket("/ws")
    async def ws(socket):
        await socket.accept()
        await socket.send_text(i18n.local(T("full", most=5)))

    from fastapi import WebSocket
    ws.__annotations__["socket"] = WebSocket
    kit = Kit(site, [type("P", (Plugin,), {"name": "p", "protocol": "0.1", "routers": lambda _: [api]})()])
    app = FastAPI()
    app.include_router(kit.router())
    return TestClient(app)


def test_each_request_has_its_language(T):
    web = door(T, Site("zh-CN", "en"))
    for path in ("/sync", "/async"):
        assert web.get(path, headers={"accept-language": "en-US"}).json() == {"detail": "Limit of 5 reached"}
        assert web.get(path).json() == {"detail": "已满 5 条"}
    assert web.get("/list", headers={"accept-language": "en"}).json() == ["Limit of 5 reached"]
    assert web.get("/old", headers={"accept-language": "en"}).json() == {"detail": "老写法"}
    assert i18n.current() == "zh-CN"


def test_site_with_one_language_stays_chinese(T):
    assert door(T, Site()).get("/sync", headers={"accept-language": "en"}).json() == {"detail": "已满 5 条"}


def test_websocket_too(T):
    with door(T, Site("zh-CN", "en")).websocket_connect("/ws", headers={"accept-language": "en"}) as ws:
        assert ws.receive_text() == "Limit of 5 reached"


def test_refuse_keeps_the_original(T):
    with i18n.speaking("en"):
        e = Refuse(T("full", most=1))
    assert (e.detail, e.why) == ("Limit of 1 reached", "已满 1 条")


def test_notice_goes_out_in_each_language(T):
    site, old = Site("zh-CN", "en"), Site()
    for one in (site, old):
        Kit(one).host.notify(None, [1, 2, 3, 4, 2], "k", T("full", most=1), "正文")
    assert site.sent == [([1, 4], "已满 1 条", "正文"), ([2, 3], "Limit of 1 reached", "正文")]
    assert old.sent == [([1, 2, 3, 4, 2], "已满 1 条", "正文")]
    site.sent.clear()
    Kit(site).host.notify(None, [1, 2], "k", "老写法")
    assert site.sent == [([1, 2], "老写法", "")]


def test_notice_on_a_site_with_only_english(T):
    site = Site("en")
    site.languages_of = lambda db, ids: {2: "zh-CN"}
    Kit(site).host.notify(None, [1, 2], "k", T("full", most=1), "正文")
    assert site.sent == [([1, 2], "Limit of 1 reached", "正文")]


def test_words_others_depend_on():
    """已经发布的插件管理靠这几个字认没做的步骤。"""
    assert tables.UNDONE == "没做步骤 " == i18n.load("eavekit")["zh-CN"]["kit.lack.step"].removesuffix("{name}")


def test_framework_has_both():
    """框架自己给人看的文字，两种语言都齐，代码里用的都有。"""
    here, out, used = Path(i18n.__file__).parent, [], i18n_check.Used()
    found = i18n_check._catalogs(here / "locales", out)
    i18n_check._compare(here / "locales", found, out)
    for file in here.glob("*.py"):
        i18n_check._python(file, file.name, found["zh-CN"], used, [])
    i18n_check._match("eavekit", found["zh-CN"], used, out)
    assert out == []


def test_settings_speak_english(T):
    from eavekit import settings
    days = Setting("days", T("only"), 1, least=1, unit="d")
    for value, want in ((0, "只有中文 must be at least 1d"), ("x", "只有中文 must be a whole number")):
        with i18n.speaking("en"), pytest.raises(Refuse) as e:
            settings.clean(days, value)
        assert e.value.detail == want and e.value.why.startswith("只有中文")
    with i18n.speaking("en"), pytest.raises(Refuse) as e:
        settings.clean(Setting("c", "Mode", "a", choices=("a", "b")), "x")
    assert e.value.detail == "Mode must be one of: a, b" and e.value.why == "Mode只能选择 a、b"
    with pytest.raises(Refuse) as e:
        settings.clean(Setting("f", "倍数", 1.5, choices=(1.0, 1.5)), 2)
    assert e.value.detail == "倍数只能选择 1.0、1.5"


def test_choices_have_names(T):
    """名称只管显示，存的、读到的都还是值。"""
    mode = Setting("mode", "方式", "watch", choices=("watch", "enforce", "x"), labels={"watch": T("full", most=1), "enforce": "拦截"})
    assert hash(mode) and i18n.local(mode, "en").labels == {"watch": "Limit of 1 reached", "enforce": "拦截"} and i18n.local(mode, "en").choices == mode.choices
    kit = Kit(Host(), [type("P", (Plugin,), {"name": "p", "protocol": "0.1", "settings": (mode,)})()])
    assert kit.clean_setting("mode", "enforce") == ("enforce", False) and kit.host.setting("mode") == "watch"
    with i18n.speaking("en"), pytest.raises(Refuse) as e:
        kit.clean_setting("mode", "拦截")
    assert e.value.detail == "方式 must be one of: Limit of 1 reached, 拦截, x" and e.value.why == "方式只能选择 已满 1 条、拦截、x"


@pytest.mark.parametrize("more,zh,en", [
    ({"labels": {"c": "丙"}}, "的 labels 里有 choices 没有的 c", "has labels that aren't in choices: c"),
    ({"default": "c"}, "的默认值不合自己的要求：乙只能选择 a", "has a default that breaks its own rules: 乙 must be one of: a"),
])
def test_bad_setting_says_why_in_both(more, zh, en):
    s = Setting(**{"key": "k", "name": "乙", "default": "a", "choices": ("a",), **more})
    with pytest.raises(KitError) as e:
        Kit(Host(), [type("P", (Plugin,), {"name": "p", "protocol": "0.1", "settings": (s,)})()])
    assert str(e.value) == f"插件 p 的设置 k {zh}" and i18n.local(e.value.why, "en") == f"Setting k of plugin p {en}"


def test_broken_speaks_english(T):
    """没启动的原因能换语言，不管是框架说的、插件自己说的，还是连带的。"""
    def make(name_, **more):
        return type(name_, (Plugin,), {"name": name_, "protocol": "0.1", "project": f"x/{name_}", "version": "0.1.0", **more})()

    def own(self, kit):
        raise KitError(T("full", most=2))

    def odd(self, kit):
        raise RuntimeError("里面的细节")

    kit = Kit(Host(), [make("fine"), make("own", setup=own), make("odd", setup=odd), make("after", depends=("x/own >=0.1",)),
                       make("need", needs=("vault", "mail")), make("old", protocol="0.9"),
                       site.absent({"name": "gone"}, ImportError("细节")), make("range", depends=("x/fine >=2",)), make("typo", depends=("fine",))], tolerate=True)
    said = {k: (str(b.why), i18n.local(b.why, "en")) for k, b in kit.broken.items()}
    assert said == {
        "own": ("已满 2 条", "Limit of 2 reached"),
        "odd": ("插件 odd 接上时出错：RuntimeError", "Plugin odd failed while being set up: RuntimeError"),
        "after": ("插件 after 依赖 x/own >=0.1，但没有装。装上它，或者在站点里写明用什么替代",
                  "Plugin after depends on x/own >=0.1, which isn't installed. Install it, or tell the site what replaces it"),
        "need": ("插件 need 要用 vault、mail，这个站点没有提供，也没有插件提供",
                 "Plugin need needs vault, mail, but neither this site nor any plugin provides it"),
        "old": ("插件 old 需要插件协议 0.9，框架当前为 0.1", "Plugin old needs plugin protocol 0.9, but the framework has 0.1"),
        "gone": ("插件 gone 引用时出错：ImportError", "Plugin gone failed while being imported: ImportError"),
        "range": ("插件 range 需要 x/fine >=2，已安装的是 0.1.0", "Plugin range needs x/fine >=2, but 0.1.0 is installed"),
        "typo": ("插件 typo 的 depends 不对：依赖要写成「组织/仓库 >=0.2,<0.3」这样，现在是 fine",
                 "The depends of plugin typo isn't valid: A dependency should look like organization/repository >=0.2,<0.3, but it's fine"),
    }


def test_kept_in_both(T):
    """存中文，另存一份别的语言，读出来还能换。"""
    full, only = T("full", most=3), T("only")
    said = i18n.told(full)
    assert json.loads(said) == {"en": "Limit of 3 reached"} and (i18n.told(only), i18n.told("普通")) == (None, None)
    back = i18n.again(str(full), said)
    assert back == full and i18n.told(back) == said and i18n.local([back, i18n.again("普通", None)], "en") == ["Limit of 3 reached", "普通"]
    assert i18n.every(back) == {"已满 3 条", "Limit of 3 reached"} and i18n.every("普通") == {"普通"}
    for again in (copy.deepcopy(back), pickle.loads(pickle.dumps(back))):
        assert again.to("en") == "Limit of 3 reached"
    both = i18n.join([back, "", "普通", T("full", most=1)], "；")
    assert both == "已满 3 条；普通；已满 1 条" and both.to("en") == "Limit of 3 reached；普通；Limit of 1 reached"
    assert i18n.join(["甲", "乙"]) == "甲\n乙" and i18n.told(i18n.join(["甲", "乙"])) is None and i18n.join([]) == ""
    assert i18n.words("备份", {"zh-CN": "不用它", "en": ""}) == "备份" and i18n.told(i18n.words("备份", {"en": "Backup"})) == '{"en": "Backup"}'


def test_knows_the_copies_in_plugins():
    """已经发布的插件各有一份同样的类，互相要认得。"""
    class Words(i18n.Text):
        def to(self, lang):
            return self.words.get(i18n.near(lang, (i18n.SOURCE, *self.words)), str(self))

    theirs = Words("备份")
    theirs.words = {"en": "Backup"}
    assert i18n.told(theirs) == '{"en": "Backup"}' and i18n.join([theirs, "x"]).to("en") == "Backup\nx" and i18n.every(theirs) == {"备份", "Backup"}


# ---------------- 检查工具 ----------------

GOOD = {
    "pyproject.toml": '[tool.setuptools.package-data]\neavekit_shop = ["locales/*.json"]\n',
    "eavekit_shop/__init__.py": '''"""说明。"""
import logging

from eavekit import Permission, Plugin, Task, i18n

log = logging.getLogger("x")
T = i18n.of(__package__)
WORD = "开"  # i18n: 存在库里


class Shop(Plugin):
    name = "shop"
    title = "商店"
    tags = ("工具",)
    protocol = "0.1"
    permissions = (Permission("shop:edit", T("perm.edit")),)
    tasks = (Task("清理商店", "tidy", title=T("task.tidy")),)

    def tidy(self, db):
        """清理"""
        log.info("清了 %s", 1)
        return T("left", n=3), T(f"kind.{db}"), T("a.one" if db else "a.two")
''',
    "eavekit_shop/locales/zh-CN.json": {"plugin.title": "商店", "perm.edit": "修改", "task.tidy": "清理", "left": "剩 {n} 个", "kind.x": "一种", "a.one": "一", "a.two": "二"},
    "eavekit_shop/locales/en.json": {"plugin.title": "Shop", "perm.edit": "Edit", "task.tidy": "Clean up", "left": "{n, plural, one {# left} other {# left}}",
                                     "kind.x": "Kind", "a.one": "One", "a.two": "Two"},
    "web/package.json": {"files": ["index.js", "locales"]},
    "web/index.js": "// 注释\nconst a = t('hi', { n: 1 }), u = 'https://x' /* 也是\n注释 */\n"
                    "const b = t(`k.${a}`), c = t(a ? 'one' : 'two')\nconst d = '无' // i18n: 值\nsplit('中') // i18n: 分词\n",
    "web/locales/zh-CN.json": {"hi": "你好", "k.a": "甲", "one": "一", "two": "二"},
    "web/locales/en.json": {"hi": "Hi", "k.a": "A", "one": "One", "two": "Two"},
}


def shop(tmp_path, monkeypatch, **changes):
    i18n.load.cache_clear()
    for path, what in (GOOD | changes).items():
        if what is not None:
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(what if isinstance(what, str) else json.dumps(what, ensure_ascii=False), "utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "eavekit_shop", raising=False)
    from importlib import import_module
    return i18n_check.problems(import_module("eavekit_shop").Shop(), tmp_path / "eavekit_shop")


def test_check_passes_a_good_one(tmp_path, monkeypatch):
    assert shop(tmp_path, monkeypatch) == []


ZH, EN, CODE, WEB = "eavekit_shop/locales/zh-CN.json", "eavekit_shop/locales/en.json", "eavekit_shop/__init__.py", "web/index.js"


@pytest.mark.parametrize("path,what,why", [
    (EN, {k: v for k, v in GOOD[EN].items() if k != "left"}, "en.json 缺 left"),
    (EN, GOOD[EN] | {"more": "x"}, "en.json 多了 more"),
    (EN, GOOD[EN] | {"left": "{m} left"}, "left 参数和中文不一样：m、n"),
    (EN, GOOD[EN] | {"left": "{n"}, "left 格式不对"),
    (EN, GOOD[EN] | {"a.one": "一"}, "a.one 里还有中文"),
    (EN, GOOD[EN] | {"a.one": " "}, "a.one 是空的"),
    (EN, '{"a": "x", "a": "y"}', "a 写了两次"),
    (EN, None, "缺 eavekit_shop/locales/en.json"),
    (ZH, GOOD[ZH] | {"plugin.title": "店"}, "plugin.title 要和插件类里写的一样：商店"),
    (ZH, GOOD[ZH] | {"old": "旧"}, "old 没有用到"),
    (ZH, GOOD[ZH] | {"中文": "旧"}, "键 中文 要用英文"),
    (CODE, GOOD[CODE].replace('T("left", n=3)', 'T("lost")'), "缺 lost"),
    (CODE, GOOD[CODE].replace('T("left", n=3)', 'T("left", m=3)'), "left 的参数对不上：m、n"),
    (CODE, GOOD[CODE].replace('T("left", n=3)', 'f"剩{db}"'), "还有直接写着的中文：剩"),
    (CODE, GOOD[CODE].replace('T("left", n=3)', 'KitError(T("lost"))'), "缺 lost"),
    (CODE, GOOD[CODE].replace('T("left", n=3)', "T(db)"), "T 的键要直接写出来"),
    (CODE, GOOD[CODE].replace("  # i18n: 存在库里", ""), "还有直接写着的中文：开"),
    (WEB, GOOD[WEB] + "const e = `共 ${a} 个`\n", "web/index.js:7 还有直接写着的中文"),
    (WEB, GOOD[WEB] + "t(a)\n", "web/index.js:7 t 的键要直接写出来"),
    (WEB, GOOD[WEB] + "t('gone')\n", "缺 gone"),
    ("eavekit_shop/locales/zh_TW.json", {}, "文件名要写成"),
    ("pyproject.toml", "", "package-data 里没写 locales"),
    ("web/package.json", {"files": ["index.js"]}, "files 里没写 locales"),
])
def test_check_finds(tmp_path, monkeypatch, path, what, why):
    found = shop(tmp_path, monkeypatch, **{path: what})
    assert any(why in x for x in found), found


def test_other_languages_may_lack_some(tmp_path, monkeypatch):
    assert shop(tmp_path, monkeypatch, **{"eavekit_shop/locales/ja.json": {"a.one": "一"}}) == []


def test_old_plugin_is_left_alone(tmp_path):
    (tmp_path / "eavekit_old").mkdir()
    assert i18n_check.problems(Plugin(), tmp_path / "eavekit_old") == []
