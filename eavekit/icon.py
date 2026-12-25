"""插件图标。图标来自别人写的包，站点要直接嵌进页面才能跟着主题变色，所以嵌之前必须用 clean 过滤一遍。

只留下认识的元素和属性，重新写一份出来，不是在原文里挑坏的删。
"""

import re
from importlib import resources
from typing import Any
from xml.etree import ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
SHAPES = {"svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon"}
NUMBER = re.compile(r"-?[\d.]+%?")
DRAWING = re.compile(r"[-+\d.eE,\sMmZzLlHhVvCcSsQqTtAa]*")
MOVE = re.compile(r"((translate|rotate|scale|skewX|skewY|matrix)\([-\d.eE,\s]*\)\s*)*")
COLORS = re.compile(r"none|currentColor|var\(--eave-accent, ?currentColor\)")
RULES: dict[str, Any] = {
    **dict.fromkeys(("x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry", "width", "height"), NUMBER),
    **dict.fromkeys(("stroke-width", "stroke-miterlimit", "opacity", "fill-opacity", "stroke-opacity"), NUMBER),
    **dict.fromkeys(("d", "points", "viewBox", "stroke-dasharray", "stroke-dashoffset"), DRAWING),
    **dict.fromkeys(("fill", "stroke"), COLORS),
    **dict.fromkeys(("fill-rule", "clip-rule"), {"nonzero", "evenodd"}),
    "transform": MOVE,
    "stroke-linecap": {"butt", "round", "square"},
    "stroke-linejoin": {"miter", "round", "bevel"},
}


def look(text: str) -> tuple[str, list[str]]:
    """返回（能放心嵌进页面的图标，有哪些不合要求的）。一处不合要求，图标就是空的。"""
    if len(text.encode("utf-8", "replace")) > 4096:
        return "", ["超过 4 KB"]
    if "<!" in text.replace("<!--", "") or "<?" in text.removeprefix('<?xml version="1.0" encoding="UTF-8"?>'):  # 不许自己定义实体
        return "", ["有不该有的声明"]
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return "", ["不是完整的 SVG"]
    bad: list[str] = []

    def write(node: ET.Element, depth: int = 0) -> str:
        top = depth == 0
        if depth > 20:
            bad.append("套得太深")
            return ""
        tag = node.tag.removeprefix(f"{{{SVG}}}") if isinstance(node.tag, str) else "?"
        if tag not in SHAPES or (tag == "svg") != top:
            bad.append(f"不许有 {tag}")
            return ""
        if (node.text or "").strip() or (node.tail or "").strip():
            bad.append("不许有文字")
        attrs = ""
        for key, value in node.attrib.items():
            rule = RULES.get(key)
            if rule is None or not (value in rule if isinstance(rule, set) else rule.fullmatch(value)):
                bad.append(f"{tag} 上不许写 {key}" if rule is None else f"{tag} 的 {key} 写得不对")
            else:
                attrs += f' {key}="{value}"'
        inside = "".join(write(child, depth + 1) for child in node)
        return f"<{tag}{f' xmlns=\"{SVG}\"' if top else ''}{attrs}>{inside}</{tag}>"

    out = write(root)
    if root.get("viewBox") != "0 0 24 24":
        bad.append("要画在 0 0 24 24 的格子里")
    if "currentColor" not in text:
        bad.append("颜色要用 currentColor")
    return ("" if bad else out), list(dict.fromkeys(bad))


def clean(text: str) -> str:
    """站点嵌进页面之前调用。不合要求的返回空，用站点默认的图标。"""
    return look(text)[0]


def of(plugin: Any) -> str:
    """这个插件的图标，已经过滤过。没有或不合要求的返回空。"""
    try:
        return clean(resources.files(type(plugin).__module__.partition(".")[0]).joinpath("icon.svg").read_text("utf-8"))
    except (OSError, ModuleNotFoundError, TypeError, ValueError):
        return ""
