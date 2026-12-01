#!/usr/bin/env python3
# disable 样例：失能（对象销毁也会尽力失能，但显式 disable 语义更清晰）。
# 用法：PYTHONPATH=build/python python3 examples/python/disable_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。

import sys

import dexhand
from dexhand import ControlMode

import sample_args


def main():
    args = sample_args.parse(
        sys.argv[1:], "失能：下发失能并观察 state().enabled 翻转"
    )
    device = args.device_name
    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1

    if not hand.enable(ControlMode.POSITION):
        print(f"[FAIL] enable：{hand.last_error()}")
        return 1
    print(f"使能后 enabled={int(hand.state().enabled)}")

    if not hand.disable():
        print(f"[FAIL] disable：{hand.last_error()}")
        return 1
    print(f"失能后 enabled={int(hand.state().enabled)}")
    print("（断开=对象销毁也会尽力失能，但显式 disable 语义更清晰）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
