#!/usr/bin/env python3
# open_canfd 样例：建立 CAN FD 连接（失败抛 dexhand.HandException）。
# 用法：PYTHONPATH=build/python python3 examples/python/open_canfd_demo.py [CAN 接口名，缺省自动识别] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 已 pip 安装 wheel 时无需 PYTHONPATH；真机联调把接口名换成 can0。

import sys

import dexhand

import sample_args


def main():
    args = sample_args.parse(
        sys.argv[1:], "建立 CAN FD 连接，并演示建链失败的异常口径（HandException）",
        buses=("canfd",),
    )
    interface = args.interface
    try:
        hand = sample_args.open_canfd(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {interface}：{e}")  # HandException 消息即含错误原因
        return 1

    print(f"[ OK ] 已连接 {interface}（{sample_args.side_name(hand.info().side)}）。"
          f"断开 = 对象销毁（尽力失能 + 关总线）。")
    del hand  # 提前演示析构；不显式 del 也会在离开作用域时触发
    return 0


if __name__ == "__main__":
    sys.exit(main())
