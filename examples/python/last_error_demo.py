#!/usr/bin/env python3
# last_error 样例：两段式错误口径（成功即清零；只在返回 False 时读它）。
# 用法：PYTHONPATH=build/python python3 examples/python/last_error_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。

import sys

import dexhand
from dexhand import ControlMode, Error

import sample_args

POSE = [0.30, 0.30, 0.50, 0.30, 0.70, 0.80, 0.70]


def main():
    args = sample_args.parse(
        sys.argv[1:], "两段式错误口径：调用返回值 + last_error，成功即清零"
    )
    device = args.device_name
    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1

    # 未使能就下发目标 → False + INVALID_STATE。
    if not hand.set_positions(POSE):
        print(f"未使能下发目标：False，last_error={hand.last_error()}")
    else:
        print("[FAIL] 未使能竟下发成功？前置检查失效。")
        return 1

    # 使能后成功 → last_error 清零为 OK。
    if not hand.enable(ControlMode.POSITION):
        print(f"[FAIL] enable：{hand.last_error()}")
        return 1
    if not hand.set_positions(POSE):
        print(f"[FAIL] set_positions：{hand.last_error()}")
        return 1
    if hand.last_error() == Error.OK:
        print(f"使能后发目标：True，last_error={hand.last_error()}（成功即清零）")
    else:
        print(f"[FAIL] 成功后 last_error 未清零：{hand.last_error()}")
        return 1
    hand.disable()
    return 0


if __name__ == "__main__":
    sys.exit(main())
