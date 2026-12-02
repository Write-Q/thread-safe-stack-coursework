from dataclasses import dataclass, field
from threading import Event, Thread
from time import monotonic, sleep
from typing import Callable

from thread_safe_stack import ThreadSafeStack

PUSH_THREAD_COUNT = 4
PUSHES_PER_THREAD = 1000


@dataclass
class WorkerRecord:
    """每条线程写自己的记录，主线程在 join 后读取。"""

    values: list[int] = field(default_factory=list)
    empty_count: int = 0
    query_count: int = 0
    print_count: int = 0
    error: str | None = None


@dataclass(frozen=True)
class TestResult:
    name: str
    passed: bool
    detail: str


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def launch(actions: list[Callable[[WorkerRecord], None]]) -> list[WorkerRecord]:
    start = Event()
    records = [WorkerRecord() for _ in actions]

    def worker(action, record):
        start.wait()
        try:
            action(record)
        except Exception as error:
            # 记录子线程异常，由主线程统一报出。
            record.error = f"{type(error).__name__}: {error}"

    threads = [
        Thread(target=worker, args=(action, record),
               name=f"worker-{i + 1}", daemon=True)
        for i, (action, record) in enumerate(zip(actions, records))
    ]
    for thread in threads:
        thread.start()
    start.set()  # 创建完所有线程后统一放行。

    # 所有线程共用一个等待截止时间。
    # 守护线程在测试超时后不会阻塞程序退出。
    deadline = monotonic() + 10
    for thread in threads:
        thread.join(timeout=max(0.0, deadline - monotonic()))
    alive = [thread.name for thread in threads if thread.is_alive()]
    if alive:
        raise RuntimeError("线程等待超时，可能存在死锁或运行环境过慢：" + ", ".join(alive))
    errors = [f"线程{i + 1}: {record.error}" for i, record in enumerate(records) if record.error]
    if errors:
        raise RuntimeError("；".join(errors))
    return records


def yield_sometimes(index: int) -> None:
    # 偶尔让出执行机会，增加线程交错。
    if index % 64 == 0:
        sleep(0)


def run_parallel_pushes(stack: ThreadSafeStack) -> list[WorkerRecord]:
    def producer(thread_id):
        # 每次调用工厂函数都绑定当前线程编号。
        def action(record):
            for offset in range(PUSHES_PER_THREAD):
                value = thread_id * PUSHES_PER_THREAD + offset
                stack.Push(value)
                record.values.append(value)
                yield_sometimes(offset)
        return action

    return launch([producer(i) for i in range(PUSH_THREAD_COUNT)])


def run_scenario(name: str, scenario: Callable[[], str]) -> TestResult:
    try:
        return TestResult(name, True, scenario())
    except Exception as error:
        return TestResult(name, False, f"{type(error).__name__}: {error}")
