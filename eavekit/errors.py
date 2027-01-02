from fastapi import HTTPException

from .i18n import local


class KitError(RuntimeError):
    """插件装得不对，启动时就报，不留到运行中。

    plugin 是出在哪个插件身上，站点自己写错的是空的。lacks 是它缺什么：短名、项目名或能力。
    why 是原因，用 T() 写的能换语言；str(e) 是中文，记日志用。"""

    def __init__(self, why: str, plugin: str = "", lacks: str = "", clash: bool = False) -> None:
        """clash 是两个插件撞在一起了，说不清怪谁，要站点来定，任何时候都不跳过。"""
        super().__init__(why)
        self.why = why
        self.plugin, self.lacks, self.clash = plugin, lacks, clash


class Refuse(HTTPException):
    """业务上做不成，原因能直接给人看。

    一直抛到接口就照 status 回给前端，所以检查函数在接口里、在别的插件的动作里都能用。
    调用能力的一方可以接住它；别的异常都是程序错误，不要接，让整件事撤回。
    回给前端的 detail 按这次请求的语言，why 保持原样，存库和记日志用 why。"""

    def __init__(self, why: str, status: int = 400) -> None:
        super().__init__(status, local(why))
        self.why = why
