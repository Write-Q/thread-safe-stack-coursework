from collections import Counter
from contextlib import nullcontext
from time import sleep

from test_support import PUSHES_PER_THREAD, PUSH_THREAD_COUNT, require, run_parallel_pushes
from thread_safe_stack import Node, ThreadSafeStack


class _DemoStack(ThreadSafeStack):

    def _make_push_node(self, value: int, old_top: Node | None) -> Node:
        # 两组都在读旧栈顶后暂停，有锁组在暂停期间仍持锁。
        if value % 10 == 0:
            sleep(0.001)
        return super()._make_push_node(value, old_top)


def run_lock_comparison() -> str:
    total = PUSH_THREAD_COUNT * PUSHES_PER_THREAD
    expected = Counter(range(total))
    locked_stack = _DemoStack()
    unlocked_stack = _DemoStack()
    # 用空上下文替换无锁组的互斥锁，继续复用 Push。
    unlocked_stack._lock = nullcontext()
    groups = (
        ("有锁组", locked_stack),
        ("无锁组", unlocked_stack),
    )
    lines = [f"每组 {PUSH_THREAD_COUNT} 个线程，各入栈 {PUSHES_PER_THREAD} 次，输入范围 0 至 {total - 1}。"]
    lines.append("两组都在读到旧栈顶后短暂停顿，每个线程每 10 次入栈安排一次。")
    for label, stack in groups:
        records = run_parallel_pushes(stack)
        attempted = [value for record in records for value in record.values]
        values = stack.Snapshot()
        actual = Counter(values)
        missing = len(expected - actual)
        size = stack.Size()
        detail = (
            f"{label}：尝试 {len(attempted)}，实际结点 {len(values)}，丢失 {missing}，"
            f"内部计数 {size}，保留率 {len(values) / total:.1%}。"
        )
        require(Counter(attempted) == expected, f"线程任务不完整。{detail}")
        require(not (actual - expected), f"出现意外元素或重复。{detail}")
        if stack is locked_stack:
            require(missing == 0 and size == total, detail)
        lines.append(detail)
    return "\n".join(lines)
