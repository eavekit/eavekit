"""后台的活：提交后的事排一队按先后做；定时任务到没到点，怎么跑，上次跑得怎么样。

定时任务有两种跑法。run_all 在调用的线程里逐个跑；tick 每个任务各用一个会话，慢的不耽误别的，同一个不会叠着跑。"""

import atexit
import logging
import threading
import time
import weakref
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import i18n
from .errors import KitError
from .plugin import Task
from .tables import clock

if TYPE_CHECKING:
    from .kit import Kit

log = logging.getLogger("eavekit")
T = i18n.of("eavekit")
_lines: "weakref.WeakSet[Line]" = weakref.WeakSet()


@atexit.register
def _finish() -> None:
    """没有调 kit.stop() 就退出的，例如命令行：提交后的事做完再走，最多等 30 秒。"""
    until = time.monotonic() + 30
    for line in list(_lines):
        if not line.settle(until):
            line.close()  # 记下来哪件没做完


@dataclass(frozen=True)
class TaskState:
    """一个任务最近的情况，只在内存里，重启就没了。"""

    name: str
    running: bool = False
    started: datetime | None = None  # 最近一次什么时候开始
    seconds: float = 0  # 最近一次跑完的用了多久
    error: str = ""  # 最近一次跑完的出了什么错，只有错误的种类，详细的在日志里
    failed: int = 0  # 连着失败了几次


class Line:
    """一个线程按先后做提交后的事。"""

    slow = 5.0  # 超过几秒记一条警告：后面的都在等它

    def __init__(self) -> None:
        self._todo: deque[tuple[str, Callable[[], None]]] = deque()
        self._now = ""  # 正在做哪一件
        self._change = threading.Condition()
        self._thread: threading.Thread | None = None
        self._open = True

    def add(self, name: str, run: Callable[[], None]) -> None:
        with self._change:
            if not self._open:
                log.warning("服务正在关闭，提交后的一件事没有做：%s", name)
                return
            self._todo.append((name, run))
            if self._thread is None:
                _lines.add(self)
                self._thread = threading.Thread(target=self._work, name="eavekit-after", daemon=True)
                self._thread.start()
            self._change.notify_all()

    def _work(self) -> None:
        while True:
            with self._change:
                self._now = ""
                self._change.notify_all()
                self._change.wait_for(lambda: self._todo or not self._open)
                if not self._todo:
                    self._thread = None
                    return
                self._now, run = self._todo.popleft()
            begin = time.monotonic()
            try:
                run()
            except Exception:  # noqa: BLE001
                log.exception("提交后的事 %s 出错", self._now)
            if (took := time.monotonic() - begin) > self.slow:
                log.warning("提交后的事 %s 做了 %.1f 秒，后面的都在等它，久的请改用定时任务", self._now, took)

    def settle(self, until: float | None = None) -> bool:
        """等都做完，包括做的过程中又冒出来的。到了 until 还没完就返回假。"""
        if threading.current_thread() is self._thread:
            log.warning("在提交后的事 %s 里等提交后的事做完，等不到，直接往下走", self._now)
            return False
        with self._change:
            return self._change.wait_for(lambda: not self._todo and not self._now, None if until is None else max(0, until - time.monotonic()))

    def open(self) -> None:
        with self._change:
            self._open = True

    def close(self) -> None:
        with self._change:
            self._open = False
            if self._now or self._todo:
                log.warning("提交后的事 %s 还没做完，不等了，后面还有 %d 件没做", self._now, len(self._todo))
                self._todo.clear()
            self._change.notify_all()


class Jobs:
    retries, retry_after = 3, 600.0  # 固定钟点的任务失败了，再试几次，隔几秒

    def __init__(self, kit: "Kit") -> None:
        self._kit = kit
        self._ran: dict[str, float] = {}
        self._days: dict[str, str] = {}  # 固定钟点的任务，库里记着做到哪天
        self._states: dict[str, TaskState] = {}
        self._busy: set[str] = set()  # 排着的和正在跑的
        self._again: set[str] = set()  # 跑着的时候又有人叫，跑完再来一次
        self._lock = threading.Lock()
        self._idle = threading.Condition(self._lock)
        self._seats = threading.Semaphore(kit.task_threads)  # 同时最多跑几个，免得占光数据库连接
        self._open = True
        self._retry: dict[str, tuple[str, int, float]] = {}  # 固定钟点的任务失败了：(哪天, 失败几次, 什么时候再试)

    def _live(self) -> list[Task]:
        return self._kit._tasks(self._kit.live())

    def states(self) -> list[TaskState]:
        tasks = self._live()  # 可能要查库，不拿着锁去问
        with self._lock:
            return [self._states.get(t.name) or TaskState(t.name) for t in tasks]

    # ---------------- 到没到点 ----------------

    def due(self, t: Task) -> bool:
        if t.at:
            return self._due_at(t)
        now = time.monotonic()
        last = self._ran.get(t.name)
        if last is not None and now - last < t.minutes * 60 - 1:
            return False
        self._ran[t.name] = now
        return True

    def _due_at(self, t: Task) -> bool:
        """每天过了钟点跑一次，记在库里，重启不会再跑。那会儿没开着的，当天开了就补；隔天的不补。

        失败了隔 10 分钟再试，连第一次一共最多 4 次，过了当天就算了。再试的记录只在内存里，重启了就不再试。

        第一次见到时已经过了今天的钟点，从明天开始，免得刚装上就跑。"""
        now = self._kit.host.now()
        today, passed = now.date().isoformat(), now.strftime("%H:%M") >= t.at
        day, _, when = self._retry.get(t.name, ("", 0, 0.0))
        if day == today and time.monotonic() >= when:
            return True
        if self._days.get(t.name) == today or not passed and t.name in self._days:
            return False
        try:
            with self._kit.host.background() as db:
                day = db.scalar(select(clock.c.day).where(clock.c.name == t.name))
                if day is None:
                    day = today if passed else (now.date() - timedelta(days=1)).isoformat()
                    db.execute(insert(clock).values(name=t.name, day=day))
                    db.commit()
                    self._days[t.name] = day
                    return False
                # 几个进程同时来，只有一个改得动
                mine = passed and day < today and db.execute(
                    update(clock).where(clock.c.name == t.name, clock.c.day < today).values(day=today)).rowcount == 1
                db.commit()
                self._days[t.name] = today if passed else day
                return mine
        except IntegrityError:
            return False  # 别的进程刚记下，下一轮再看
        except Exception:  # noqa: BLE001
            log.exception("定时任务 %s 看不出到没到点", t.name)
            return False

    # ---------------- 跑 ----------------

    def _run(self, t: Task, db: Session) -> None:
        with self._lock:
            old = self._states.get(t.name) or TaskState(t.name)
            self._states[t.name] = replace(old, running=True, started=self._kit.host.now())
        begin, error = time.monotonic(), ""
        try:
            t.run(db)
        except Exception as e:  # noqa: BLE001
            error = type(e).__name__
            log.exception("定时任务 %s 失败", t.name)
        finally:
            self._plan_retry(t, bool(error))
            with self._lock:
                self._states[t.name] = replace(self._states[t.name], running=False, seconds=round(time.monotonic() - begin, 3),
                                               error=error, failed=old.failed + 1 if error else 0)
            try:
                db.rollback()
            except Exception:  # noqa: BLE001
                log.exception("定时任务 %s 之后撤回不了", t.name)  # 连接断了，别连累这一轮剩下的

    def _plan_retry(self, t: Task, failed: bool) -> None:
        if not t.at:
            return
        today = self._kit.host.now().date().isoformat()
        day, tries, _ = self._retry.pop(t.name, ("", 0, 0.0))
        tries = tries + 1 if day == today else 1
        if failed and tries <= self.retries:
            self._retry[t.name] = (today, tries, time.monotonic() + self.retry_after)

    def run_all(self, db: Session) -> None:
        for t in self._live():
            if self._open and not self._is_busy(t.name) and self._kit.due(t) and self._take(t):
                try:
                    self._run(t, db)
                finally:
                    self._give_back(t)

    def tick(self, patience: float) -> None:
        until = time.monotonic() + patience
        for last in (False, True):
            names = [t.name for t in self._live() if t.last is last and not self._is_busy(t.name) and self._kit.due(t) and self._begin(t)]
            self._wait(set(names), until, closing=True)  # 开始关闭了就不等了，由关闭的一方等

    def wake(self, name: str) -> None:
        if all(t.name != name for t in self._kit.tasks):
            raise KitError(T("kit.task.none", name=name))
        t = next((t for t in self._live() if t.name == name), None)
        if t is None:
            return
        if not t.at:
            self._ran[name] = time.monotonic()
        self._begin(t, again=True)

    def _is_busy(self, name: str) -> bool:
        with self._lock:
            return name in self._busy

    def _wait(self, names: set[str], until: float, closing: bool = False) -> bool:
        with self._idle:
            return self._idle.wait_for(lambda: not names & self._busy or closing and not self._open, max(0, until - time.monotonic()))

    def _begin(self, t: Task, again: bool = False) -> bool:
        if not self._take(t, again):
            return False
        # 守护线程：关闭时等够了就走，不会被一个卡住的任务拖着
        threading.Thread(target=self._work, args=(t,), name=f"eavekit-task-{t.name}", daemon=True).start()
        return True

    def _take(self, t: Task, again: bool = False) -> bool:
        """占住这个任务。again：正在跑的，跑完再来一次。看和记在同一把锁里，几个线程同时叫也不会漏。"""
        with self._lock:
            if again and t.name in self._busy:
                self._again.add(t.name)
            if not self._open or t.name in self._busy:
                return False
            self._busy.add(t.name)
            return True

    def _give_back(self, t: Task) -> None:
        """在调用的线程里跑完了。跑着的时候有人叫过，另起一个线程再跑。"""
        with self._idle:
            again = t.name in self._again
            self._again.discard(t.name)
            self._busy.discard(t.name)
            self._idle.notify_all()
        if again:
            self._begin(t)

    def _work(self, t: Task) -> None:
        while True:
            try:
                with self._seats:
                    if self._open and any(x.name == t.name for x in self._live()):  # 排着的时候可能刚被停用
                        with self._kit.host.background() as db:
                            self._run(t, db)
            except Exception:  # noqa: BLE001
                log.exception("定时任务 %s 执行失败", t.name)  # 连会话都开不了
            with self._idle:
                again = t.name in self._again and self._open
                self._again.discard(t.name)
                if not again:
                    self._busy.discard(t.name)
                    self._idle.notify_all()
                    return

    def open(self) -> None:
        self._open = True

    def close(self, until: float) -> None:
        """不再开新的，排着的不跑了，正在跑的等它跑完，最多等到 until。"""
        with self._idle:
            self._open = False
            names = set(self._busy)
            self._idle.notify_all()
        if not self._wait(names, until):
            with self._lock:
                log.warning("定时任务 %s 还没跑完，不等了", "、".join(sorted(names & self._busy)))
