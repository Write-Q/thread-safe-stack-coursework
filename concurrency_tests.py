"""选题报告中的五类验证场景。

阅读顺序：先看run_push_test，再看_launch，最后看run_mixed_test。
线程执行顺序不确定，所以检查数据守恒，不猜测哪个线程先运行。
"""

from collections import Counter
from dataclasses import dataclass, field
from io import StringIO
from threading import Event, Thread
from time import monotonic, sleep
from typing import Callable

from thread_safe_stack import ThreadSafeStack


@dataclass
class WorkerRecord:
    """一条工作线程只写自己的记录；主线程join之后才读取。"""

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


def _require(condition: bool, message: str) -> None:
    # 不用可被python -O删除的assert，确保优化模式下也会真正核对结果。
    if not condition:
        raise AssertionError(message)


def _launch(actions: list[Callable[[WorkerRecord], None]]) -> list[WorkerRecord]:
    """统一启动、等待结束、上报异常；每个用例的栈由调用者单独创建。"""
    start = Event()
    records = [WorkerRecord() for _ in actions]

    def worker(action, record):
        start.wait()
        try:
            action(record)
        except Exception as error:
            # 子线程异常不会自动变成主线程异常，必须主动记录并上报。
            record.error = f"{type(error).__name__}: {error}"

    threads = [
        Thread(target=worker, args=(action, record),
               name=f"worker-{i + 1}", daemon=True)
        for i, (action, record) in enumerate(zip(actions, records))
    ]
    for thread in threads:
        thread.start()
    start.set()  # 所有线程都已创建，再统一放行；不保证实际执行的先后顺序。

    # 总共等待最多10秒。若实现发生死锁，测试应报失败而非一直卡住。
    # daemon只用于防止故障测试线程阻止退出；正常情况仍会join全部线程。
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


def _yield_sometimes(index: int) -> None:
    # 偶尔主动让出执行机会，增加交错机会；这不是保护共享栈的同步机制。
    if index % 64 == 0:
        sleep(0)


def _printed_values(text: str) -> list[int]:
    """读取Print的实际输出，供测试核对内容，而不只检查有没有文字。"""
    text = text.strip()
    if text == "栈为空。":
        return []
    prefix, suffix = "[栈顶] ", " [栈底]"
    _require(text.startswith(prefix) and text.endswith(suffix), "打印格式不正确")
    try:
        return [int(part) for part in text[len(prefix):-len(suffix)].split(" -> ")]
    except ValueError as error:
        raise AssertionError("打印包含非整数数据") from error


def run_basic_test() -> str:
    """先核对六个接口，再核对边界数据与清空后的状态。"""
    stack = ThreadSafeStack()
    for value in [1, 2, 3]:
        stack.Push(value)
    _require([stack.Pop(), stack.Pop(), stack.Pop()] == [3, 2, 1], "不满足后进先出")
    _require(stack.Pop() is None and stack.Size() == 0, "空栈出栈处理错误")
    for value in [0, -1, -1]:
        stack.Push(value)
    node = stack.Find(-1)
    _require(node is not None and node.value == -1, "查找已有元素失败")
    _require(stack.Find(99) is None, "查找不存在的元素应返回None")
    _require(stack.Snapshot() == [-1, -1, 0], "零、负数或重复值处理错误")
    output = StringIO()
    stack.Print(stream=output)
    _require(_printed_values(output.getvalue()) == [-1, -1, 0], "打印内容或次序不正确")
    stack.Clear()
    _require(stack.Size() == 0 and stack.Snapshot() == [], "清空后状态不正确")
    output = StringIO()
    stack.Print(stream=output)
    _require(_printed_values(output.getvalue()) == [], "空栈打印不正确")
    stack.Push(8)
    stack.InitStack()
    _require(stack.Pop() is None, "重新初始化没有清空栈")
    return "已检查六个接口、后进先出、空栈、零、负数、重复值及完整打印"


def run_push_test() -> str:
    """数量、逐值次数与各生产线程的入栈次序分别核对。"""
    stack = ThreadSafeStack()

    def producer(thread_id):
        # 工厂函数固定thread_id，避免循环创建闭包时全部引用同一个最终编号。
        def action(record):
            for offset in range(1000):
                value = thread_id * 1000 + offset
                stack.Push(value)
                record.values.append(value)
                _yield_sometimes(offset)
        return action

    records = _launch([producer(i) for i in range(4)])
    snapshot = stack.Snapshot()
    pushed = [value for record in records for value in record.values]
    _require(len(pushed) == 4000, "入栈线程没有完成全部任务")
    _require(stack.Size() == len(snapshot) == 4000, "栈计数与实际结点数不一致")
    # Counter同时核对每个值及其次数，能发现“少一个值、多一个重复值”的错误。
    _require(Counter(snapshot) == Counter(range(4000)), "并发入栈发生丢失或重复")
    for thread_id, record in enumerate(records):
        expected = list(range(thread_id * 1000, (thread_id + 1) * 1000))
        _require(record.values == expected, f"入栈线程{thread_id + 1}的任务记录不完整")
        # 线程之间允许任意交错；同一线程先入的值必须位于后入值的下方。
        # 只筛选该线程的值检查，不能要求四个线程遵守某个固定全局顺序。
        own_values = [value for value in snapshot if value // 1000 == thread_id]
        _require(own_values == expected[::-1], f"入栈线程{thread_id + 1}的后进先出次序错误")
    return f"实测栈内{len(snapshot)}个元素，无丢失或重复，各线程入栈次序正确"


def run_pop_test() -> str:
    """预置有序数据，检查出栈完整性及每个消费者的局部次序。"""
    stack = ThreadSafeStack()
    for value in range(4000):
        stack.Push(value)

    def consumer(record):
        for index in range(1000):
            value = stack.Pop()
            if value is None:
                record.empty_count += 1
            else:
                record.values.append(value)
            _yield_sometimes(index)

    records = _launch([consumer] * 4)
    popped = [value for record in records for value in record.values]
    empty = sum(record.empty_count for record in records)
    _require(empty == 0, "预置数据足够，不应出现空栈返回")
    _require(Counter(popped) == Counter(range(4000)), "并发出栈发生丢失或重复")
    _require(stack.Size() == 0 and stack.Snapshot() == [], "出栈结束后栈不为空")
    for thread_id, record in enumerate(records, start=1):
        _require(len(record.values) == 1000, f"出栈线程{thread_id}没有完成1000次任务")
        # 其他线程可能取走中间值，因此本线程的结果可以跳号，但必须递减。
        descending = all(left > right for left, right in zip(record.values, record.values[1:]))
        _require(descending, f"出栈线程{thread_id}的后进先出次序错误")
    return f"成功弹出{len(popped)}个，空栈返回{empty}次，最终为空，各线程出栈次序正确"


def run_mixed_test() -> str:
    """允许空栈返回，分别检查线程任务、数量守恒与逐值守恒。"""
    stack = ThreadSafeStack()

    def producer(thread_id):
        def action(record):
            for index in range(1000):
                value = thread_id * 1000 + index
                stack.Push(value)
                record.values.append(value)
                _yield_sometimes(index)
        return action

    def consumer(record):
        for index in range(1000):
            value = stack.Pop()
            if value is None:
                record.empty_count += 1
            else:
                record.values.append(value)
            _yield_sometimes(index)

    records = _launch([producer(0), producer(1), consumer, consumer])
    pushed = records[0].values + records[1].values
    popped = records[2].values + records[3].values
    empty = records[2].empty_count + records[3].empty_count
    remaining = stack.Snapshot()
    _require(Counter(pushed) == Counter(range(2000)), "入栈任务不完整")
    _require(len(popped) + empty == 2000, "出栈尝试次数不正确")
    _require(len(pushed) == len(popped) + stack.Size(), "不满足数量守恒")
    _require(stack.Size() == len(remaining), "计数不等于实际结点数")
    _require(Counter(popped + remaining) == Counter(pushed), "元素丢失或重复")
    for thread_id, record in enumerate(records[:2], start=1):
        _require(len(record.values) == 1000, f"混合场景入栈线程{thread_id}任务不完整")
    for thread_id, record in enumerate(records[2:], start=1):
        attempts = len(record.values) + record.empty_count
        _require(attempts == 1000, f"混合场景出栈线程{thread_id}尝试次数不正确")
    # 空栈返回可能发生：消费者可能早于生产者运行，这不属于数据错误。
    return (
        f"入栈{len(pushed)}个 = 成功出栈{len(popped)}个 + 剩余{len(remaining)}个，"
        f"空栈返回{empty}次，逐值核对通过"
    )


def run_query_test() -> str:
    """在持续修改栈顶时检查查找、打印快照与旧结点引用的安全性。"""
    stack = ThreadSafeStack()
    for value in range(500):
        stack.Push(value)
    stable_values = list(range(499, -1, -1))

    def modifier(record):
        for index in range(1000):
            value = 500 + index
            stack.Push(value)
            popped = stack.Pop()
            _require(popped == value, "只有一个修改线程，其刚入栈的值应能弹出")
            record.values.append(popped)
            _yield_sometimes(index)

    def reader(record):
        # 每个读取线程拥有独立输出缓冲区，避免测试输出互相干扰。
        output = StringIO()
        for index in range(200):
            node = stack.Find(index)
            # 这里只查询0..199，它们属于预置数据，不会被修改线程移走。
            # 因此不能把“未找到”当作允许的调度差异，否则会产生假阳性。
            _require(node is not None and node.value == index, "查找已有元素失败")
            record.query_count += 1
            if index % 20 == 0:
                previous_length = output.tell()
                stack.Print(stream=output)
                _require(output.tell() > previous_length, "打印没有产生输出")
                printed = _printed_values(output.getvalue()[previous_length:])
                # 只有一个修改线程，快照要么是500个原值，要么多一个临时栈顶。
                # 不能拿稍后的Snapshot比较：两次调用之间，栈可能已经变化。
                _require(len(printed) in (500, 501), "打印的元素数量不正确")
                _require(printed[-500:] == stable_values, "打印遗漏元素或栈内次序错误")
                if len(printed) == 501:
                    _require(500 <= printed[0] < 1500, "打印的临时栈顶超出输入范围")
                record.print_count += 1
            _yield_sometimes(index)

    records = _launch([modifier, reader, reader])
    _require(stack.Size() == 500, "查询场景结束后数量改变")
    _require(Counter(stack.Snapshot()) == Counter(range(500)), "原有数据被改变")
    queries = sum(record.query_count for record in records)
    prints = sum(record.print_count for record in records)
    _require(queries == 400 and prints == 20, "查询线程没有完成全部任务")

    # 确定性步骤补充：先保留引用，再让另一线程移走结点，最后读取旧引用。
    reference_stack = ThreadSafeStack()
    reference_stack.Push(7)
    reference_stack.Push(42)
    old_node = reference_stack.Find(42)

    def remove_node(record):
        record.values.append(reference_stack.Pop())
        reference_stack.Clear()

    removed = _launch([remove_node])
    _require(removed[0].values == [42], "另一线程没有弹出目标结点")
    _require(old_node is not None and old_node.value == 42, "离栈引用不能读取")
    _require(old_node.next is not None and old_node.next.value == 7, "旧链接被修改")
    _require(reference_stack.Find(42) is None, "引用可读不代表结点仍在栈内")
    return f"完成查找{queries}次、打印{prints}次，快照完整有序，离栈引用仍可读"


def test_scenarios() -> list[tuple[str, str, Callable[[], str]]]:
    """按运行顺序列出用例名称、任务说明与执行函数。"""
    return [
        ("基本操作", "压入1、2、3并依次弹出，再检查空栈及其余接口。", run_basic_test),
        ("并发入栈", "4个线程各入栈1000次，汇总后检查数量、内容与次序。", run_push_test),
        ("并发出栈", "预置4000个元素，4个线程各出栈1000次。", run_pop_test),
        ("混合操作", "2个线程入栈、2个线程出栈，各执行1000次，核对数据守恒。", run_mixed_test),
        ("并发查询", "预置500个元素，1个线程反复入栈和出栈，2个线程查找和打印。", run_query_test),
    ]


def run_scenario(name: str, scenario: Callable[[], str]) -> TestResult:
    """记录本项结果，让后续用例继续运行。"""
    try:
        return TestResult(name, True, scenario())
    except Exception as error:
        return TestResult(name, False, f"{type(error).__name__}: {error}")
