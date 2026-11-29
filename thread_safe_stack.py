"""线程安全链式栈：先读Node，再按Push、Pop、Find的顺序理解。

链式结构示例：_top -> Node(30) -> Node(20) -> Node(10) -> None。
所有共享状态都用同一把锁保护；列表仅用于复制快照，不用于实现栈。
方法名沿用课设要求，便于与选题报告逐项对应。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import TextIO


@dataclass(frozen=True, slots=True, eq=False)
class Node:
    """只读结点：value存整数，next指向后继；栈底的next为None。

    frozen限制普通属性赋值，避免Find的调用者直接改写结点。
    eq=False保留对象身份比较，避免比较两个长链表时递归访问后继。
    不通过object.__setattr__等特殊手段绕过只读约定。
    """

    value: int
    next: Node | None = field(default=None, repr=False)


class ThreadSafeStack:
    """供多个线程共享的栈；_top、_size、_lock是内部属性。"""

    def __init__(self) -> None:
        # 锁只在构造时创建一次。清空时换锁，会让不同线程拿着不同的锁。
        self._lock = Lock()
        self._top: Node | None = None
        self._size = 0

    @staticmethod
    def _check_value(value: int) -> None:
        # bool是int的子类，但True/False不属于本课设允许输入的整数数据。
        if type(value) is not int:
            raise TypeError("栈只接受整数，不能传入布尔值或其他类型")

    def InitStack(self) -> None:
        """重置为空栈，保留原互斥锁；可对已有栈再次调用。"""
        # 当前尚未持锁，因此可以调用会自行加锁的Clear，不会嵌套加锁。
        self.Clear()

    def Push(self, value: int) -> None:
        """入栈：新结点连到旧栈顶，再成为新的栈顶。"""
        self._check_value(value)
        with self._lock:
            # 必须把“读旧栈顶、连接、改栈顶、更新数量”作为整体保护。
            # 若两个线程都连到同一个旧栈顶，其中一个新结点可能被覆盖。
            self._top = Node(value=value, next=self._top)
            self._size += 1

    def Pop(self) -> int | None:
        """出栈并返回整数；空栈返回None，区分合法数据0。"""
        with self._lock:
            # 判断是否为空也必须放在锁内，不能判断后解锁再删除。
            if self._top is None:
                return None
            old_top = self._top
            self._top = old_top.next
            self._size -= 1
            # 不修改old_top.next：Find的调用者可能仍持有这个只读结点。
            return old_top.value

    def Clear(self) -> None:
        """清空当前栈；已返回的只读引用仍可读取旧结点。"""
        with self._lock:
            self._top = None
            self._size = 0
            # 内存由Python管理。外部引用仍存在时，不保证旧结点立即回收。

    def Find(self, value: int) -> Node | None:
        """返回从栈顶遇到的首个匹配结点；未找到返回None。

        返回值是只读对象引用，对应题目中用于访问结点的指针。
        解锁后结点可能已被别的线程弹出，所以“引用仍可读”不等于
        “它仍属于当前栈”。不要用此引用修改链接或判断实时成员关系。
        """
        self._check_value(value)
        with self._lock:
            node = self._top
            while node is not None:
                if node.value == value:
                    return node
                node = node.next
            return None

    def Size(self) -> int:
        """读取当前数量。读操作同样遵循共享栈的锁规则。"""
        with self._lock:
            return self._size

    def Snapshot(self) -> list[int]:
        """复制栈顶到栈底的数据，返回与共享栈独立的普通列表。"""
        with self._lock:
            values = []
            node = self._top
            while node is not None:
                values.append(node.value)
                node = node.next
            return values

    def Print(self, stream: TextIO | None = None) -> None:
        """打印快照。stream可用于测试捕获输出，正常使用无需传入。"""
        # Snapshot自行加锁；Print不先持锁，避免普通Lock被重复申请。
        values = self.Snapshot()
        # 到这里锁已释放。终端输出可能较慢，不应该阻塞其他线程操作栈。
        # 输出代表复制时的状态，未必等于输出结束时的实时状态。
        if values:
            print("[栈顶] " + " -> ".join(map(str, values)) + " [栈底]", file=stream)
        else:
            print("栈为空。", file=stream)
