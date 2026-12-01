#!/usr/bin/env python3
# set_positions 样例：位置控制（关节坐标 rad，目标须落在 V30 限位表内；反馈经 state() 快照）。
# 用法：PYTHONPATH=build/python python3 examples/python/set_positions_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 真机联调：python3 examples/python/set_positions_demo.py can0（手会实际运动，注意行程内无障碍）；
#           python3 examples/python/set_positions_demo.py --bus ethercat --right（从站位置缺省 0，/dev/EtherCAT0 需 root）
# 侧别缺省自动探测；左手加 --left，右手加 --right。

import sys
import time

import dexhand
from dexhand import ControlMode

import sample_args

POSE = [0.30, 0.30, 0.50, 0.30, 0.70, 0.80, 0.70]


def main():
    args = sample_args.parse(
        sys.argv[1:], "位置控制：关节角（rad）下发 + 反馈对照，目标须落在限位表内"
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

    if not hand.set_positions(POSE):
        print(f"[FAIL] set_positions：{hand.last_error()}")
        return 1
    time.sleep(0.1)  # 等 41/07 反馈入快照（mock 立即到达，真机位置逐渐逼近）

    feedback = hand.state().position_joint
    print("目标  M1..M7：" + " ".join(f"{v:.3f}" for v in POSE))
    print("反馈  M1..M7：" + " ".join(f"{v:.3f}" for v in feedback))
    print("反馈读数与目标的差值是位置环跟踪误差，以 state() 为准。")

    # 越界目标示例：任一轴超出限位表即整帧拒发，原因见 last_error()。
    too_far = list(POSE)
    too_far[0] = 2.0  # M1 上限 0.741
    if hand.set_positions(too_far):
        print("[WARN] 越界目标未被拒绝，与文档不符")
    else:
        print(f"越界目标（M1=2.0）→ 返回失败：{hand.last_error()}")
    hand.disable()
    return 0


if __name__ == "__main__":
    sys.exit(main())
