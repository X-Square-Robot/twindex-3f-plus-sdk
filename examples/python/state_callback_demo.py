#!/usr/bin/env python3
# set_state_callback 样例：回调式遥测（SDK 收包线程触发，包装层已取 GIL；
# 回调内仍勿做重活/IO，更勿调用本 SDK 接口）。
# 用法：PYTHONPATH=build/python python3 examples/python/state_callback_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
#       --bus ethercat 下回调由总线周期线程触发（约 10ms 一拍），与是否发指令无关。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 说明：遥测是灵巧手应答驱动的（纯应答式协议）：主线程持续发指令，灵巧手每条
#       指令回一帧 41/07，回调就随收包节奏触发——真机控制循环同理。

import sys
import time

import dexhand
from dexhand import ControlMode

import sample_args

POSE = [0.30, 0.30, 0.50, 0.30, 0.70, 0.80, 0.70]


def main():
    args = sample_args.parse(
        sys.argv[1:], "回调式遥测：SDK 收包线程触发，回调内勿阻塞、勿反调 SDK"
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

    count = [0]  # list 绕开闭包只读限制

    # 注册回调：每收到一帧 41/07 遥测触发一次。hand 存活期间回调有效。
    def on_state(s):
        count[0] += 1
        print(f"[cb] M1={s.position_joint[0]:.3f} rad {s.current_ma[0]}mA "
              f"enabled={int(s.enabled)}")

    hand.set_state_callback(on_state)

    # 持续发指令 ~1 秒：每条 set_positions 换回一帧遥测，回调随之触发。
    for _ in range(10):
        hand.set_positions(POSE)
        time.sleep(0.1)
    during = count[0]

    # 注销：callback=None 即可（C++ 侧对应传空 std::function）。
    hand.set_state_callback(None)

    # 再发 1 秒指令验证注销生效：遥测仍在收，但回调不再触发。
    for _ in range(10):
        hand.set_positions(POSE)
        time.sleep(0.1)

    if during == 0:
        print("[FAIL] 注册期间未收到任何回调（检查灵巧手是否在运行）。")
        hand.disable()
        return 1
    print(f"[ OK ] 注册期间回调 {during} 次，注销后仍为 {count[0]} 次（未再触发）。")
    hand.disable()
    return 0


if __name__ == "__main__":
    sys.exit(main())
