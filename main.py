import argparse

from console import interactive_menu, show_lock_comparison, show_test_results


def main() -> int:
    parser = argparse.ArgumentParser(description="Python线程安全链式栈课程设计")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--test", action="store_true", help="运行五类测试后退出")
    modes.add_argument("--compare-lock", action="store_true", help="运行有锁与无锁入栈对照后退出")
    args = parser.parse_args()
    if args.test:
        return 0 if show_test_results() else 1
    if args.compare_lock:
        return 0 if show_lock_comparison() else 1
    return interactive_menu()


if __name__ == "__main__":
    raise SystemExit(main())
