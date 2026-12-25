from fastapi import HTTPException


class KitError(RuntimeError):
    """插件装得不对，启动时就报，不留到运行中。"""


class Refuse(HTTPException):
    """业务上做不成，原因能直接给人看。

    一直抛到接口就照 status 回给前端，所以检查函数在接口里、在别的插件的动作里都能用。
    调用能力的一方可以接住它；别的异常都是程序错误，不要接，让整件事撤回。"""

    def __init__(self, why: str, status: int = 400) -> None:
        super().__init__(status, why)
        self.why = why
