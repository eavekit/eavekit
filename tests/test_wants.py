"""插件依赖插件。"""

import pytest

from eavekit import Kit, KitError, Plugin, testing, wants

MAIL, POST = "eavekit/eavekit-plugin-mail", "else/eavekit-plugin-post"


def make(name_, **attrs) -> Plugin:
    return type(name_.title(), (Plugin,), {"name": name_, "protocol": "0.1", "version": "0.2.0", **attrs})()


@pytest.fixture
def host(tmp_path):
    it = testing.Site(tmp_path)
    yield it
    it.engine().dispose()


@pytest.mark.parametrize("rule, yes, no", [
    ("", "0.0.1", None), (">=0.2,<0.3", "0.2.9", "0.3.0"),
    (">=0.2", "0.10.0", "0.1.9"), ("==1.2.3", "1.2.3+eave", "1.2.4"), ("!=1.2.3", "1.2.4", "1.2.3"), (">1", "1.0.1", "1.0.0"), ("<= 2.0", "2.0.0", "2.0.1"),
])
def test_ranges(rule, yes, no):
    want = wants.parse(f"{MAIL} {rule}")
    assert want.allows(yes) and (no is None or not want.allows(no)) and wants.parse(str(want)) == want


@pytest.mark.parametrize("text", ["mail", "a/b/c", "a/b ~=1.0", "a/b >=1.x", "a/b >=1.0 <2.0", "a/b >=", "/b", ""])
def test_badly_written(host, text):
    with pytest.raises(ValueError):
        wants.parse(text)
    with pytest.raises(KitError, match="插件 a 的 depends 不对"):
        Kit(host, [make("a", depends=(text,))])


def test_order_and_what_goes_wrong(host):
    user, mail = make("a", depends=(f"{MAIL} >=0.2",), suggests=("x/y",)), make("mail", project=MAIL)
    assert [p.name for p in Kit(host, [user, mail]).plugins] == ["mail", "a"]
    with pytest.raises(KitError, match="插件 a 依赖 eavekit/eavekit-plugin-mail >=0.2，但没有装"):
        Kit(host, [user])
    with pytest.raises(KitError, match="已安装的是 0.1.0"):
        Kit(host, [user, make("mail", project=MAIL, version="0.1.0")])
    with pytest.raises(KitError, match="绕成了圈"):
        Kit(host, [make("a", project="x/a", depends=("x/b",)), make("b", project="x/b", depends=("x/a",))])
    with pytest.raises(KitError, match="同一个 project"):
        Kit(host, [mail, make("other", project=MAIL)])
    with pytest.raises(KitError, match="project 要写成"):
        Kit(host, [make("other", project="mail")])


def test_replacing(host):
    user, post = make("a", depends=(f"{MAIL} >=0.2",)), make("post", project=POST, version="0.0.1")
    with pytest.raises(KitError, match="没有装"):  # 装着别家的，也不自动换
        Kit(host, [user, post])
    assert [p.name for p in Kit(host, [user, post], replace={MAIL: POST}).plugins] == ["post", "a"]
    assert Kit(host, [user], replace={MAIL: "site"}).plugins == [user]
    with pytest.raises(KitError, match="依赖 else/eavekit-plugin-post，但没有装"):
        Kit(host, [user], replace={MAIL: POST})
