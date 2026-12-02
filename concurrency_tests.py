from collections import Counter
from io import StringIO
from typing import Callable

from test_support import (
    PUSH_THREAD_COUNT,
    PUSHES_PER_THREAD,
    launch,
    require,
    run_parallel_pushes,
    yield_sometimes,
)
from thread_safe_stack import ThreadSafeStack


def _printed_values(text: str) -> list[int]:
    text = text.strip()
    if text == "栈为空。":
        return []
    prefix, suffix = "[栈顶] ", " [栈底]"
    require(text.startswith(prefix) and text.endswith(suffix), "打印格式不正确")
    try:
        return [int(part) for part in text[len(prefix):-len(suffix)].split(" -> ")]
    except ValueError as error:
        raise AssertionError("打印包含非整数数据") from error


def run_basic_test() -> str:
    stack = ThreadSafeStack()
    for value in [1, 2, 3]:
        stack.Push(value)
    require([stack.Pop(), stack.Pop(), stack.Pop()] == [3, 2, 1], "不满足后进先出")
    require(stack.Pop() is None and stack.Size() == 0, "空栈出栈处理错误")
    for value in [0, -1, -1]:
        stack.Push(value)
    node = stack.Find(-1)
    require(node is not None and node.value == -1, "查找已有元素失败")
    require(stack.Find(99) is None, "查找不存在的元素应返回None")
    require(stack.Snapshot() == [-1, -1, 0], "零、负数或重复值处理错误")
    output = StringIO()
    stack.Print(stream=output)
    require(_printed_values(output.getvalue()) == [-1, -1, 0], "打印内容或次序不正确")
    stack.Clear()
    require(stack.Size() == 0 and stack.Snapshot() == [], "清空后状态不正确")
    output = StringIO()
    stack.Print(stream=output)
    require(_printed_values(output.getvalue()) == [], "空栈打印不正确")
    stack.Push(8)
    stack.InitStack()
    require(stack.Pop() is None, "重新初始化没有清空栈")
    return "已检查六个接口、后进先出、空栈、零、负数、重复值及完整打印"


def run_push_test() -> str:
    stack = ThreadSafeStack()
    records = run_parallel_pushes(stack)
    snapshot = stack.Snapshot()
    pushed = [value for record in records for value in record.values]
    total = PUSH_THREAD_COUNT * PUSHES_PER_THREAD
    require(len(pushed) == total, "入栈线程没有完成全部任务")
    require(stack.Size() == len(snapshot) == total, "栈计数与实际结点数不一致")
    require(Counter(snapshot) == Counter(range(total)), "并发入栈发生丢失或重复")
    for thread_id, record in enumerate(records):
        start = thread_id * PUSHES_PER_THREAD
        expected = list(range(start, start + PUSHES_PER_THREAD))
        require(record.values == expected, f"入栈线程{thread_id + 1}的任务记录不完整")
        # 只检查各线程内部的后进先出顺序。
        own_values = [value for value in snapshot if value // PUSHES_PER_THREAD == thread_id]
        require(own_values == expected[::-1], f"入栈线程{thread_id + 1}的后进先出次序错误")
    return f"实测栈内{len(snapshot)}个元素，无丢失或重复，各线程入栈次序正确"


def run_pop_test() -> str:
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
            yield_sometimes(index)

    records = launch([consumer] * 4)
    popped = [value for record in records for value in record.values]
    empty = sum(record.empty_count for record in records)
    require(empty == 0, "预置数据足够，不应出现空栈返回")
    require(Counter(popped) == Counter(range(4000)), "并发出栈发生丢失或重复")
    require(stack.Size() == 0 and stack.Snapshot() == [], "出栈结束后栈不为空")
    for thread_id, record in enumerate(records, start=1):
        require(len(record.values) == 1000, f"出栈线程{thread_id}没有完成1000次任务")
        # 其他线程可能取走中间值，同一线程的结果允许跳号。
        descending = all(left > right for left, right in zip(record.values, record.values[1:]))
        require(descending, f"出栈线程{thread_id}的后进先出次序错误")
    return f"成功弹出{len(popped)}个，空栈返回{empty}次，最终为空，各线程出栈次序正确"


def run_mixed_test() -> str:
    stack = ThreadSafeStack()

    def producer(thread_id):
        def action(record):
            for index in range(1000):
                value = thread_id * 1000 + index
                stack.Push(value)
                record.values.append(value)
                yield_sometimes(index)
        return action

    def consumer(record):
        for index in range(1000):
            value = stack.Pop()
            if value is None:
                record.empty_count += 1
            else:
                record.values.append(value)
            yield_sometimes(index)

    records = launch([producer(0), producer(1), consumer, consumer])
    pushed = records[0].values + records[1].values
    popped = records[2].values + records[3].values
    empty = records[2].empty_count + records[3].empty_count
    remaining = stack.Snapshot()
    require(Counter(pushed) == Counter(range(2000)), "入栈任务不完整")
    require(len(popped) + empty == 2000, "出栈尝试次数不正确")
    require(len(pushed) == len(popped) + stack.Size(), "不满足数量守恒")
    require(stack.Size() == len(remaining), "计数不等于实际结点数")
    require(Counter(popped + remaining) == Counter(pushed), "元素丢失或重复")
    for thread_id, record in enumerate(records[:2], start=1):
        require(len(record.values) == 1000, f"混合场景入栈线程{thread_id}任务不完整")
    for thread_id, record in enumerate(records[2:], start=1):
        attempts = len(record.values) + record.empty_count
        require(attempts == 1000, f"混合场景出栈线程{thread_id}尝试次数不正确")
    # 消费者可能先运行，此时允许遇到空栈。
    return (
        f"入栈{len(pushed)}个 = 成功出栈{len(popped)}个 + 剩余{len(remaining)}个，"
        f"空栈返回{empty}次，逐值核对通过"
    )


def run_query_test() -> str:
    stack = ThreadSafeStack()
    for value in range(500):
        stack.Push(value)
    stable_values = list(range(499, -1, -1))

    def modifier(record):
        for index in range(1000):
            value = 500 + index
            stack.Push(value)
            popped = stack.Pop()
            require(popped == value, "只有一个修改线程，其刚入栈的值应能弹出")
            record.values.append(popped)
            yield_sometimes(index)

    def reader(record):
        output = StringIO()
        for index in range(200):
            node = stack.Find(index)
            # 只查预置且不会被移除的结点。
            require(node is not None and node.value == index, "查找已有元素失败")
            record.query_count += 1
            if index % 20 == 0:
                previous_length = output.tell()
                stack.Print(stream=output)
                require(output.tell() > previous_length, "打印没有产生输出")
                printed = _printed_values(output.getvalue()[previous_length:])
                # 快照只允许在原数据上方多一个临时栈顶。
                require(len(printed) in (500, 501), "打印的元素数量不正确")
                require(printed[-500:] == stable_values, "打印遗漏元素或栈内次序错误")
                if len(printed) == 501:
                    require(500 <= printed[0] < 1500, "打印的临时栈顶超出输入范围")
                record.print_count += 1
            yield_sometimes(index)

    records = launch([modifier, reader, reader])
    require(stack.Size() == 500, "查询场景结束后数量改变")
    require(Counter(stack.Snapshot()) == Counter(range(500)), "原有数据被改变")
    queries = sum(record.query_count for record in records)
    prints = sum(record.print_count for record in records)
    require(queries == 400 and prints == 20, "查询线程没有完成全部任务")

    # 先保留引用，再从另一线程移走结点。
    reference_stack = ThreadSafeStack()
    reference_stack.Push(7)
    reference_stack.Push(42)
    old_node = reference_stack.Find(42)

    def remove_node(record):
        record.values.append(reference_stack.Pop())
        reference_stack.Clear()

    removed = launch([remove_node])
    require(removed[0].values == [42], "另一线程没有弹出目标结点")
    require(old_node is not None and old_node.value == 42, "离栈引用不能读取")
    require(old_node.next is not None and old_node.next.value == 7, "旧链接被修改")
    require(reference_stack.Find(42) is None, "引用可读不代表结点仍在栈内")
    return f"完成查找{queries}次、打印{prints}次，快照完整有序，离栈引用仍可读"


def test_scenarios() -> list[tuple[str, str, Callable[[], str]]]:
    return [
        ("基本操作", "压入1、2、3并依次弹出，再检查空栈及其余接口。", run_basic_test),
        ("并发入栈", "4个线程各入栈1000次，汇总后检查数量、内容与次序。", run_push_test),
        ("并发出栈", "预置4000个元素，4个线程各出栈1000次。", run_pop_test),
        ("混合操作", "2个线程入栈、2个线程出栈，各执行1000次，核对数据守恒。", run_mixed_test),
        ("并发查询", "预置500个元素，1个线程反复入栈和出栈，2个线程查找和打印。", run_query_test),
    ]
