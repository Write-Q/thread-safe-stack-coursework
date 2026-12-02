from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import TextIO


@dataclass(frozen=True, slots=True, eq=False)
class Node:
    """冻结结点。eq=False 保留身份比较，避免沿链表递归比较。"""

    value: int
    next: Node | None = field(default=None, repr=False)


class ThreadSafeStack:
    def __init__(self) -> None:
        # 同一个栈始终使用同一把锁，清空时不换锁。
        self._lock = Lock()
        self._top: Node | None = None
        self._size = 0

    @staticmethod
    def _check_value(value: int) -> None:
        # 排除 bool，因为它是 int 的子类。
        if type(value) is not int:
            raise TypeError("栈只接受整数，不能传入布尔值或其他类型")

    def InitStack(self) -> None:
        self.Clear()

    def Push(self, value: int) -> None:
        self._check_value(value)
        with self._lock:
            # 从读取旧栈顶到更新计数都持有同一把锁。
            self._top = self._make_push_node(value, self._top)
            self._size += 1

    def _make_push_node(self, value: int, old_top: Node | None) -> Node:
        """对照实验通过这里在读取旧栈顶后加入停顿。"""
        return Node(value=value, next=old_top)

    def Pop(self) -> int | None:
        """出栈并返回整数；空栈返回None，区分合法数据0。"""
        with self._lock:
            # 判空和弹出必须放在同一次加锁中。
            if self._top is None:
                return None
            old_top = self._top
            self._top = old_top.next
            self._size -= 1
            return old_top.value

    def Clear(self) -> None:
        with self._lock:
            self._top = None
            self._size = 0

    def Find(self, value: int) -> Node | None:
        """返回首个匹配的只读结点，未找到返回 None。结点离栈后，旧引用仍可读取。"""
        self._check_value(value)
        with self._lock:
            node = self._top
            while node is not None:
                if node.value == value:
                    return node
                node = node.next
            return None

    def Size(self) -> int:
        with self._lock:
            return self._size

    def Snapshot(self) -> list[int]:
        with self._lock:
            values = []
            node = self._top
            while node is not None:
                values.append(node.value)
                node = node.next
            return values

    def Print(self, stream: TextIO | None = None) -> None:
        """输出栈快照。测试可传入 stream 捕获输出。"""
        # Snapshot 在锁内复制，终端输出在释放锁后进行。
        values = self.Snapshot()
        if values:
            print("[栈顶] " + " -> ".join(map(str, values)) + " [栈底]", file=stream)
        else:
            print("栈为空。", file=stream)
