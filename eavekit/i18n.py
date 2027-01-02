"""多语言。文字放在包里的 locales/zh-CN.json、locales/en.json，代码里只写键，格式是 ICU MessageFormat 的一部分。

    from eavekit import i18n
    T = i18n.of(__package__)
    raise Refuse(T("item.full", most=100))

T(...) 给出的就是中文，存库、记日志都和以前一样，另外记着键和参数，要别的语言时再换。规矩见协议第 3 节。
前端的那一半在 web/i18n.js，两边的结果由 tests/i18n-cases.json 一起核对。"""

import dataclasses
import json
import logging
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache, lru_cache
from importlib.resources import files
from typing import Any

log = logging.getLogger("eavekit")
SOURCE = "zh-CN"  # 一定有的那一种，别的语言缺了就用它
_now: ContextVar[str] = ContextVar("eavekit_language", default=SOURCE)
_NAME = re.compile(r"\s*([A-Za-z_]\w*)\s*([,}])", re.A)
_KIND = re.compile(r"\s*(number|plural|select)\s*([,}])")
_CASE = re.compile(r"\s*(=\d+|\w+)\s*\{")
_END = re.compile(r"\s*\}")
_COUNTS = {"zero", "one", "two", "few", "many", "other"}


# ---------------- 格式 ----------------

@dataclasses.dataclass(frozen=True)
class Arg:
    """文字里要填的一处。name 是 # 时指外面那个 plural 的数。"""

    name: str
    kind: str = ""
    cases: tuple[tuple[str, tuple[Any, ...]], ...] = ()


@lru_cache(4096)
def parse(text: str) -> tuple[Any, ...]:
    """拆成文字和要填的地方，写错了抛 ValueError。"""
    return _parts(text, 0, False, False)[0]


def _parts(s: str, i: int, deep: bool, counting: bool) -> tuple[tuple[Any, ...], int]:
    out: list[Any] = []
    said = ""
    special = "{}#" if counting else "{}"
    while i < len(s):
        c, after = s[i], s[i + 1:i + 2]
        if c == "'" and after == "'":
            said, i = said + "'", i + 2
        elif c == "'" and after and after in special:  # 引起来的照原样，里面两个单引号算一个
            i += 1
            while i < len(s) and (s[i] != "'" or s[i + 1:i + 2] == "'"):
                said, i = said + s[i], i + (2 if s[i] == "'" else 1)
            if i >= len(s):
                raise ValueError("单引号没有成对")
            i += 1
        elif c == "{" or c == "#" and counting:
            if said:
                out.append(said)
            said = ""
            arg, i = _arg(s, i + 1, counting) if c == "{" else (Arg("#"), i + 1)
            out.append(arg)
        elif c == "}":
            if not deep:
                raise ValueError("多了一个 }")
            break
        else:
            said, i = said + c, i + 1
    else:
        if deep:
            raise ValueError("少了一个 }")
    return tuple([*out, said] if said else out), i


def _arg(s: str, i: int, counting: bool) -> tuple[Arg, int]:
    if not (m := _NAME.match(s, i)):
        raise ValueError("{ 后面要写参数名")
    name, i = m[1], m.end()
    if m[2] == "}":
        return Arg(name), i
    if not (m := _KIND.match(s, i)):
        raise ValueError(f"{name} 的类型只能是 number、plural、select")
    kind, i = m[1], m.end()
    if (kind == "number") != (m[2] == "}"):
        raise ValueError(f"{name} 的 {kind} 写法不对")
    if kind == "number":
        return Arg(name, kind), i
    cases: dict[str, tuple[Any, ...]] = {}
    while m := _CASE.match(s, i):
        if m[1] in cases:
            raise ValueError(f"{name} 的 {m[1]} 写了两次")
        if kind == "plural" and m[1][0] != "=" and m[1] not in _COUNTS:
            raise ValueError(f"{name} 的 {m[1]} 不是复数的写法")
        cases[m[1]], i = _parts(s, m.end(), True, counting or kind == "plural")
        i += 1
    if not (m := _END.match(s, i)):
        raise ValueError(f"{name} 的 {kind} 没有写完")
    if "other" not in cases:
        raise ValueError(f"{name} 的 {kind} 要有 other")
    return Arg(name, kind, tuple(cases.items())), m.end()


def names(text: str) -> set[str]:
    """一条文字里要填哪些参数。"""
    def walk(parts: Sequence[Any]) -> Iterator[str]:
        for x in parts:
            if isinstance(x, Arg):
                if x.name != "#":
                    yield x.name
                for _, inside in x.cases:
                    yield from walk(inside)

    return set(walk(parse(text)))


def _plain(x: Any) -> str:
    """和 JS 写成一样：3.0 写成 3。"""
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def _number(n: Any) -> str:
    """中文和英文的写法一样：三位一个逗号，最多三位小数。"""
    if isinstance(n, bool) or not isinstance(n, int | float):
        return str(n)
    return f"{n:,}" if isinstance(n, int) else f"{n:,.3f}".rstrip("0").rstrip(".")


def _count(lang: str, n: Any) -> str:
    """复数的哪一种。只管中文和英文，加别的语言时在这里加。"""
    return "one" if n == 1 and base(lang) != "zh" else "other"


def render(text: str, lang: str = SOURCE, args: Mapping[str, Any] | None = None) -> str:
    """把参数填进一条文字。少给的参数原样留着 {名字}，不为它出错。"""
    args = args or {}

    def value(name: str) -> Any:
        got = args[name] if name in args else f"{{{name}}}"
        if isinstance(got, list | tuple):  # 几个名字：中文用顿号，别的用逗号
            return ("、" if base(lang) == "zh" else ", ").join(x.to(lang) if isinstance(x, Text) else _plain(x) for x in got)
        return got.to(lang) if isinstance(got, Text) else got

    def say(parts: Sequence[Any], count: Any = None) -> str:
        out = ""
        for x in parts:
            if isinstance(x, str):
                out += x
            elif x.name == "#":
                out += _number(count)
            elif x.kind == "number":
                out += _number(value(x.name))
            elif x.kind:
                got, cases = args.get(x.name, value(x.name)), dict(x.cases)
                if x.kind == "plural":
                    out += say(next((cases[k] for k in (f"={_plain(got)}", _count(lang, got)) if k in cases), cases["other"]), got)
                else:
                    out += say(cases.get(str(got), cases["other"]), count)
            else:
                out += _plain(value(x.name))
        return out

    return say(parse(text))


# ---------------- 选语言 ----------------

def base(lang: str) -> str:
    return lang.partition("-")[0].lower()


def near(lang: str, have: Sequence[str]) -> str:
    """have 里最接近的一种：先找一样的，再找同一种语言的。没有就是空。"""
    return next((x for x in have if x.lower() == lang.lower()), "") or next((x for x in have if base(x) == base(lang)), "")


def pick(asked: str, have: Sequence[str]) -> str:
    """照请求头 Accept-Language 的写法，从站点开着的语言里选一种，都没有就是第一种。"""
    want: list[tuple[float, str]] = []
    for part in asked.split(","):
        tag, _, more = part.strip().partition(";")
        m = re.fullmatch(r"\s*q=([01](?:\.\d{0,3})?)\s*", more) if more else None
        if tag and (weight := float(m[1]) if m else 0.0 if more else 1.0) > 0:
            want.append((weight, tag.strip()))
    for _, tag in sorted(want, key=lambda x: -x[0]):
        if got := near(tag, have):
            return got
    return have[0] if have else SOURCE


def current() -> str:
    """这次请求用哪种语言。不在请求里时是中文。"""
    return _now.get()


def use(lang: str) -> None:
    """定下这次请求用哪种语言。框架在 kit.router() 里调，站点自己的接口要用也可以调。"""
    _now.set(lang)


@contextmanager
def speaking(lang: str) -> Iterator[None]:
    """with 里面换成这种语言，出来就恢复。"""
    token = _now.set(lang)
    try:
        yield
    finally:
        _now.reset(token)


# ---------------- 取文字 ----------------

class Text(str):
    """一条能换语言的文字。它本身就是中文，拼接、存库、转成 JSON 都当普通文字用，那时就不能再换了。"""

    catalog: "Mapping[str, Mapping[str, str]]"
    key: str
    args: Mapping[str, Any]

    def to(self, lang: str) -> str:
        """换成这种语言。没有翻译的用中文。"""
        got = near(lang, tuple(self.catalog))
        text = self.catalog.get(got, {}).get(self.key)
        return str(self) if text is None or got == SOURCE else _safe(text, got, self.args)


def _safe(text: str, lang: str, args: Mapping[str, Any]) -> str:
    try:
        return render(text, lang, args)
    except ValueError as e:
        log.warning("文字“%s”的格式不对：%s", text, e)
        return text


@cache
def load(package: str) -> dict[str, dict[str, str]]:
    """这个包的 locales 里的全部文字：{语言: {键: 文字}}。"""
    from .errors import KitError

    def no(what: str, file: str, **args: Any) -> str:
        """框架自己的文字坏了就没法查了，直接写是哪个文件。"""
        if package == "eavekit":
            return f"{package} locales/{file}"
        T = of("eavekit")
        return T(f"kit.locales.{what}", package=package, file=file, **args)

    out: dict[str, dict[str, str]] = {}
    folder = files(package).joinpath("locales")
    for file in sorted(folder.iterdir(), key=lambda x: x.name) if folder.is_dir() else ():
        if file.name.endswith(".json"):
            try:
                got = json.loads(file.read_text("utf-8"))
            except ValueError as e:
                raise KitError(no("json", file.name, why=e)) from e
            if not isinstance(got, dict) or not all(isinstance(x, str) for x in got.values()):
                raise KitError(no("flat", file.name))
            out[file.name[:-5]] = got
    if SOURCE not in out:
        raise KitError(no("none", SOURCE))
    return out


def of(package: str) -> Callable[..., Text]:
    """这个包取文字的函数，写 T = i18n.of(__package__)。检查工具按 T 这个名字找，不要改叫别的。"""
    catalog = load(package)

    def say(key: str, /, **args: Any) -> Text:
        text = catalog[SOURCE].get(key)
        if text is None:
            log.warning("%s 的 locales/%s.json 里没有 %s", package, SOURCE, key)
        out = Text(key if text is None else _safe(text, SOURCE, args))
        out.catalog, out.key, out.args = catalog, key, args
        return out

    return say


def local(value: Any, lang: str = "") -> Any:
    """把里面能换语言的文字都换好，接口返回前用。认列表、元组、字典的值和 dataclass，别的原样。

    不写 lang 就用这次请求的语言。站点的权限页、设置页这样用：i18n.local(kit.settings)。"""
    lang = lang or current()

    def turn(x: Any) -> Any:
        if isinstance(x, Text):
            return x.to(lang)
        if isinstance(x, dict):
            return {k: turn(v) for k, v in x.items()}
        if type(x) in (list, tuple):
            return type(x)(map(turn, x))
        if dataclasses.is_dataclass(x) and not isinstance(x, type):
            new = {f.name: got for f in dataclasses.fields(x) if f.init and (got := turn(was := getattr(x, f.name))) is not was and got != was}
            return dataclasses.replace(x, **new) if new else x
        return x

    return turn(value)


# ---------------- 存起来 ----------------

class Words(Text):
    """各种语言都已经写好的文字，例如从库里读回来的。

    插件里有同样的类，认的时候看有没有 words，不用 isinstance。"""

    words: Mapping[str, str]

    def to(self, lang: str) -> str:
        return self.words.get(near(lang, (SOURCE, *self.words)), str(self))


def _langs(text: str) -> list[str]:
    if not isinstance(text, Text):
        return []
    return [k for k in (text.words if hasattr(text, "words") else text.catalog) if k != SOURCE]


def words(text: str, others: Mapping[str, str]) -> str:
    """text 是中文，others 是 {语言: 文字}。没有别的语言就还是原来的。"""
    if not text or not (others := {k: x for k, x in others.items() if k != SOURCE and x}):
        return text
    out = Words(text)
    out.words = others
    return out


def told(text: str) -> str | None:
    """这句话的其他语言，写成 JSON，另存一列。只有中文的是空。

    库里原来那一列照样存中文，读出来再用 again 接上，当时是哪句话以后就还是哪句话。"""
    other = {k: said for k in _langs(text) if (said := text.to(k)) != text}  # type: ignore[attr-defined]
    return json.dumps(other, ensure_ascii=False, sort_keys=True) if other else None


def again(text: str, said: str | None) -> str:
    """把 told 存的接回去。"""
    return words(text, json.loads(said)) if said else text


def every(text: str) -> set[str]:
    """这句话各种语言的写法，找东西、查重名时用。"""
    return {str(text), *(text.to(k) for k in _langs(text))}  # type: ignore[attr-defined]


def join(some: Iterable[str], by: str = "\n") -> str:
    """几句连成一段，空的不要，各种语言各连各的。by 也可以能换语言。"""
    have = [x for x in some if x]
    langs = dict.fromkeys(k for x in (*have, by) for k in _langs(x))
    return words(by.join(have), {k: local(by, k).join(local(x, k) for x in have) for k in langs})


def about(plugin: Any) -> tuple[str, str]:
    """插件的名字和简介，能换语言。没有 locales 的就是它写着的。"""
    said = plugin.title, plugin.about
    try:
        catalog = load(type(plugin).__module__.partition(".")[0])
    except Exception:  # noqa: BLE001  单个文件的插件、老插件
        return said
    out = []
    for key, text in zip(("plugin.title", "plugin.about"), said, strict=True):
        new = Text(text)
        new.catalog, new.key, new.args = catalog, key, {}
        out.append(new)
    return out[0], out[1]
