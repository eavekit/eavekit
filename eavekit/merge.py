"""插件交来的接口：核对过的那些单独留一份，合进站点的就是这一份。

新的 FastAPI 合并时只记着原来的 APIRouter，后来再往里加的也会跟着打得开。所以不能直接合插件手里的那一个。
认不出的一律当成没交代清楚，不靠 FastAPI 内部的名字放行。"""

import copy
from collections.abc import Iterator
from typing import Any

import fastapi.routing
from fastapi import APIRouter
from starlette.routing import BaseRoute

_ELSEWHERE = ("routes", "callbacks")  # 一个是普通接口，另一个只写进接口文档，不会被请求到


def _inner(route: Any) -> Any:
    """嵌套着合进来的那个 APIRouter。旧的 FastAPI 合并时就摊开了，没有这一层。"""
    return getattr(route, "original_router", None)


def aside(router: APIRouter) -> list[Any]:
    """不在 routes 里、却能被请求到的，例如 frontend() 放的网页。"""
    return [x for k, v in vars(router).items() if k not in _ELSEWHERE
            for x in (v if isinstance(v, list | tuple) else v.values() if isinstance(v, dict) else [v]) if isinstance(x, BaseRoute)]


def held(router: APIRouter) -> list[Any]:
    """现在一共有哪些，嵌套的也算。用来看出后来又加了什么。"""
    out = aside(router)
    for route in router.routes:
        out += [route] if _inner(route) is None else held(_inner(route))
    return out


def frozen(router: APIRouter) -> APIRouter:
    """照现在的样子留一份，以后往原来那个里加什么都和它无关。"""
    out = copy.copy(router)
    for k, v in vars(router).items():
        if isinstance(v, list | dict):
            setattr(out, k, v.copy())
        elif getattr(v, "__self__", None) is router:  # 记着的是原来那个的方法，换成这一份的
            setattr(out, k, getattr(out, v.__name__))
    out.routes = [r if _inner(r) is None else type(r)(original_router=frozen(_inner(r)), include_context=r.include_context) for r in router.routes]  # type: ignore[call-arg]
    return out


def flat(router: APIRouter) -> Iterator[Any]:
    """照合进站点以后的样子一个个给，嵌套的摊开，地址和依赖都算上外面几层的。

    FastAPI 合并时按 dependencies 重做一遍，插件只改在 route.dependant 上的会丢，所以不能看插件手里原来的。
    旧的 FastAPI 合并时会悄悄丢掉挂上去的子应用，这种先照原样给出去，好让人知道。"""
    yield from (r for r in held(router) if not hasattr(r, "dependant"))
    probe = APIRouter()
    probe.include_router(router)
    for route in probe.routes:
        if _inner(route) is not None and hasattr(fastapi.routing, "iter_route_contexts"):
            yield from fastapi.routing.iter_route_contexts([route])
        else:
            yield route


def every(router: APIRouter) -> Iterator[APIRouter]:
    """它自己和嵌套在里面的。"""
    yield router
    for route in router.routes:
        if _inner(route) is not None:
            yield from every(_inner(route))
