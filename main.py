"""程序入口：python main.py进入菜单；python main.py --test运行五类测试。"""

import argparse

from concurrency_tests import run_scenario, test_scenarios
from thread_safe_stack import ThreadSafeStack


MENU = """
======== 线程安全型栈 ========
1. 入栈          2. 出栈
3. 查找          4. 打印栈
5. 查询数量      6. 清空栈
7. 重新初始化    8. 运行五类测试
0. 退出
"""


def show_test_results() -> bool:
    """测试各自新建独立栈，不读取或清空用户在菜单中操作的栈。"""
    print("\n=== 五类功能与并发测试 ===")
    print("每项使用独立栈。并发用例在工作线程结束后核对结果。")
    scenarios = test_scenarios()
    total = len(scenarios)
    passed = 0
    for index, (name, task, scenario) in enumerate(scenarios, start=1):
        print(f"\n[{index}/{total}] {name}  {task}", flush=True)
        result = run_scenario(name, scenario)
        status = "通过" if result.passed else "失败"
        print(f"[{status}] {name}  {result.detail}")
        passed += result.passed
    print(f"\n通过 {passed}/{total} 项")
    return passed == total


def read_integer(prompt: str) -> int | None:
    """输入错误只给提示，不执行栈操作；0和负数是合法整数。"""
    try:
        return int(input(prompt))
    except ValueError:
        print("请输入有效整数，例如0、12或-3。")
        return None


def interactive_menu() -> int:
    stack = ThreadSafeStack()
    try:
        while True:
            print(MENU)
            choice = input("请选择：").strip()
            if choice == "0":
                break
            if choice == "1":
                parts = input("请输入入栈整数，多个数用空格分隔：").split()
                # 整行转换成功后才更新栈，避免输错一个值时只完成部分入栈。
                try:
                    values = [int(part) for part in parts]
                except ValueError:
                    values = []
                if not values:
                    print("请输入有效整数，例如 10 0 -20。")
                    continue
                for value in values:
                    stack.Push(value)
                print("入栈成功：" + " ".join(map(str, values)))
            elif choice == "2":
                value = stack.Pop()
                # 不能写if value：0也可能是成功弹出的合法数据。
                if value is None:
                    print("栈为空，无法出栈。")
                else:
                    print(f"弹出元素：{value}")
            elif choice == "3":
                value = read_integer("请输入要查找的整数：")
                if value is not None:
                    node = stack.Find(value)
                    if node is None:
                        print("未找到该元素。")
                    else:
                        print(f"查找成功：{node.value}（返回只读结点引用）")
            elif choice == "4":
                stack.Print()
            elif choice == "5":
                print(f"当前元素数量：{stack.Size()}")
            elif choice == "6":
                stack.Clear()
                print("栈已清空。")
            elif choice == "7":
                stack.InitStack()
                print("栈已重新初始化。")
            elif choice == "8":
                show_test_results()
            else:
                print("无效选择，请输入菜单中的编号。")
    except (EOFError, KeyboardInterrupt):
        # Ctrl+Z/输入结束或Ctrl+C都正常退出，不向初学者显示异常堆栈。
        print()
    print("程序已退出。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Python线程安全链式栈课程设计")
    parser.add_argument("--test", action="store_true", help="运行五类测试后退出")
    args = parser.parse_args()
    if args.test:
        # 自动检查可依据退出码判断成功或失败，不能只打印“通过”。
        return 0 if show_test_results() else 1
    return interactive_menu()


if __name__ == "__main__":
    raise SystemExit(main())
