"""设置的值：转成声明的类型，核对范围。读的时候宽，看不懂用默认值；存的时候严，原因说给人看。"""

import math
import re
from typing import Any

from . import i18n
from .errors import KitError, Refuse
from .plugin import Setting

T = i18n.of("eavekit")

WORDS = {**dict.fromkeys(("true", "1", "on", "yes", "是", "开", "开启", "打开"), True),
         **dict.fromkeys(("false", "0", "off", "no", "否", "关", "关闭", ""), False)}

WHOLE = re.compile(r"[-+]?[0-9]+")


def typed(default: Any, got: str) -> Any:
    """文字转成和默认值一样的类型，看不懂就抛 KeyError 或 ValueError。"""
    if isinstance(default, str):
        return got
    word = got.strip().lower()
    if isinstance(default, bool):
        return WORDS[word]
    if not word:
        return default  # 清空了就是没填
    if isinstance(default, int) and WHOLE.fullmatch(word):
        return int(word)  # 不经过小数，很大的数才不会差一点
    n = float(word)
    if not math.isfinite(n) or isinstance(default, int) and n != int(n):
        raise ValueError(got)
    return int(n) if isinstance(default, int) else n


def split(got: str) -> list[str]:
    """用逗号隔开的多项，去掉两头空格和空项，中文逗号也认。"""
    return [x for part in got.replace("，", ",").split(",") if (x := part.strip())]


def wrong(s: Setting, value: Any) -> str:
    """值已经是对的类型了，哪里不合要求；没有就是空文字。"""
    if s.choices:
        for x in split(value) if s.many else [value]:
            if x not in s.choices:
                return T("setting.choices", name=s.name, choices=[s.labels.get(c, str(c)) for c in s.choices])  # 先写成文字，1.0 才不会变成 1
    if s.least is not None and value < s.least:
        return T("setting.least", name=s.name, limit=f"{s.least}{s.unit}")
    if s.most is not None and value > s.most:
        return T("setting.most", name=s.name, limit=f"{s.most}{s.unit}")
    return ""


def read(s: Setting, got: Any) -> Any:
    """站点存着的值 → 插件用的值。不合要求就抛 KeyError 或 ValueError，用 fallback(s) 顶上。"""
    if got is None:
        return fallback(s, False)
    if s.many and isinstance(got, list | tuple):
        got = ",".join(map(str, got))
    if isinstance(got, str):
        value = typed(s.default, got)
    elif isinstance(s.default, bool):
        value = WORDS[str(got).lower()]
    elif isinstance(s.default, str):
        value = str(got)
    elif isinstance(got, int | float) and not isinstance(got, bool):
        value = got  # 站点给的数字不动
    else:
        raise ValueError(got)
    if why := wrong(s, value):
        raise ValueError(why)
    return split(value) if s.many else value


def fallback(s: Setting, wrong: bool = True) -> Any:
    """没填或看不懂时用什么。看不懂的开关一律当关：本来想关却写错字的，不能因为默认开就关不掉。"""
    if wrong and isinstance(s.default, bool):
        return False
    return split(s.default) if s.many else s.default


def clean(s: Setting, value: Any) -> Any:
    """设置页交上来的值 → 该存的值。不合要求就抛 Refuse，原因能直接给人看，里面不带填的值。"""
    kind = "switch" if isinstance(s.default, bool) else "whole" if isinstance(s.default, int) else "number" if isinstance(s.default, float) else "text"
    if value is None or isinstance(value, list | tuple) and not s.many or not isinstance(value, bool | int | float | str | list | tuple):
        raise Refuse(T(f"setting.kind.{kind}", name=s.name), 422)
    if s.many:
        value = ",".join(split(value if isinstance(value, str) else ",".join(map(str, value))))
    try:
        if isinstance(value, bool) and not isinstance(s.default, bool):
            raise ValueError
        value = typed(s.default, value if isinstance(value, str) else str(value))
    except (KeyError, ValueError):
        raise Refuse(T(f"setting.kind.{kind}", name=s.name), 422) from None
    if why := wrong(s, value):
        raise Refuse(why, 422)
    return value


def is_careful(s: Setting, value: Any) -> bool:
    """改成这个值之前，要不要重新验证身份。保密的总是要。"""
    if s.secret or s.careful is True:
        return True
    return any(x in s.careful for x in (split(value) if s.many else [value])) if s.careful else False


def check(plugin: str, s: Setting) -> None:
    """声明本身写得对不对，启动时就说。"""
    def no(why: str) -> KitError:
        return KitError(T("setting.bad", name=plugin, key=s.key, why=why))

    if not isinstance(s.default, bool | int | float | str):
        raise no(T("setting.bad.default"))
    number = isinstance(s.default, int | float) and not isinstance(s.default, bool)
    if (s.least is not None or s.most is not None) and not number:
        raise no(T("setting.bad.number"))
    if s.many and not isinstance(s.default, str):
        raise no(T("setting.bad.many"))
    if s.secret and s.default != "":
        raise no(T("setting.bad.secret"))
    if isinstance(s.choices, str) or isinstance(s.careful, str):
        raise no(T("setting.bad.group"))
    if odd := [x for x in s.labels if x not in s.choices]:
        raise no(T("setting.bad.labels", odd=odd))
    if why := wrong(s, s.default):
        raise no(T("setting.bad.own", why=why))
