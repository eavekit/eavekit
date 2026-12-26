"""cache 能力自带的那一份：放在这个进程的内存里，重启就没了。以后装了 Redis 之类的插件，由它顶上，用的一方不用改。"""

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from . import after

type Value = str | bytes | int | float | bool
SMALL = 200  # 一样东西除了内容，自己还要占这么多字节上下


class Memory:
    """most 是一共最多占多少字节，满了先丢最久没用过的。一样东西超过十分之一的不存。"""

    def __init__(self, most: int = 8_000_000, clock: Callable[[], float] = time.monotonic) -> None:
        self.most, self.clock, self.size = most, clock, 0
        self._lock = threading.Lock()
        self._have: OrderedDict[tuple[str, str], tuple[Value, float, int]] = OrderedDict()  # 值、什么时候过期、多大

    def get(self, space: str, key: str) -> Value | None:
        with self._lock:
            got = self._have.get((space, key))
            if got is None:
                return None
            if got[1] <= self.clock():
                self._forget((space, key))
                return None
            self._have.move_to_end((space, key))
            return got[0]

    def put(self, space: str, key: str, value: Value, minutes: float) -> None:
        if not isinstance(value, str | bytes | int | float):
            raise TypeError(f"缓存只放文字、字节和数字，不能放 {type(value).__name__}，先 json.dumps")
        size = len(key.encode()) + SMALL + (len(value) if isinstance(value, bytes) else len(value.encode()) if isinstance(value, str) else 0)
        with self._lock:
            if (space, key) in self._have:
                self._forget((space, key))
            if size > self.most // 10 or minutes <= 0:
                return
            self._have[space, key] = value, self.clock() + minutes * 60, size
            self.size += size
            while self.size > self.most:
                self._forget(next(iter(self._have)))

    def drop(self, space: str, key: str | None = None, db: Session | None = None) -> None:
        """不写 key 就是这个 space 全部丢掉。给了 db，等它提交成功再丢，撤回了就不丢。"""
        if db is not None:
            return after.later(db, ("eavekit.cache", space, key), lambda: self.drop(space, key))
        with self._lock:
            for k in [(space, key)] if key is not None else [k for k in self._have if k[0] == space]:
                if k in self._have:
                    self._forget(k)

    def _forget(self, k: Any) -> None:
        self.size -= self._have.pop(k)[2]
