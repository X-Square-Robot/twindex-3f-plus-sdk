#!/usr/bin/env python3
# Python demo（动作编排示例）：
# 使能（位置模式）后完成一组连续动作：张开 → 半握 → 握拳并保持 → 张开 →
# 逐关节弯曲（M1..M7 依次单独弯曲后复位）→ 张开 → 失能。
# 姿态为演示值；真机请按整机标定调整行程，并确认行程内无障碍物。
# 用法：PYTHONPATH=build/python python3 examples/python/actions_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 真机联调：python3 examples/python/actions_demo.py can0（无需 mock）；
#           python3 examples/python/actions_demo.py --bus ethercat --right（从站位置缺省 0，/dev/EtherCAT0 需 root）

import sys
import time

import dexhand
from dexhand import ControlMode

import sample_args

OPEN_POSE = [0.05, -0.10, 0.10, 0.10, 0.15, 0.20, 0.15]
HALF_POSE = [0.30, 0.30, 0.50, 0.30, 0.70, 0.80, 0.70]
FIST = [0.70, 0.75, 0.90, 0.55, 1.30, 1.45, 1.30]

STEP_S = 0.05  # 插值步长；每步都下发目标
HOLD_S = 0.20  # 保持姿态时的重发间隔


def move_to(hand, current, target, duration):
    steps = max(1, round(duration / STEP_S))
    for k in range(1, steps + 1):
        alpha = k / steps
        pose = [c + (t - c) * alpha for c, t in zip(current, target)]
        if not hand.set_positions(pose):
            print(f"  [FAIL] set_positions: {hand.last_error()}")
            return False
        time.sleep(STEP_S)
    current[:] = target
    return True


def hold(hand, pose, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not hand.set_positions(pose):
            print(f"  [FAIL] set_positions: {hand.last_error()}")
            return False
        time.sleep(HOLD_S)
    return True


def show_feedback(hand):
    time.sleep(0.2)  # 等 41/07 入快照
    s = hand.state()
    print("  反馈  M1..M7：" + " ".join(f"{v:.3f}" for v in s.position_joint))


def act(hand, current, label, target, duration, hold_seconds=0.0):
    print(f"动作：{label}")
    if not move_to(hand, current, target, duration):
        return False
    if hold_seconds > 0.0 and not hold(hand, target, hold_seconds):
        return False
    show_feedback(hand)
    return True


def act_joint_wave(hand, current):
    print("动作：逐关节弯曲（M1..M7 依次单独弯曲后复位，按关节序号演示）")
    for i in range(dexhand.kMotorCount):
        target = list(OPEN_POSE)
        target[i] = FIST[i]
        print(f"  M{i + 1} 弯曲 → 复位")
        if not move_to(hand, current, target, 0.3):
            return False
        if not hold(hand, target, 0.4):
            return False
        if not move_to(hand, current, OPEN_POSE, 0.3):
            return False
    show_feedback(hand)
    return True


def main():
    args = sample_args.parse(
        sys.argv[1:], "动作编排：插值下发完成张开 / 半握 / 握拳 / 逐关节弯曲"
    )
    device = args.device_name
    print(f"dexhand-sdk {dexhand.__version__} —— actions_demo（动作编排，Python demo）")
    print(f"接口 {device}（{sample_args.open_hint(args)}）\n")

    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1

    print("1) 使能（位置模式）")
    if not hand.enable(ControlMode.POSITION):
        print(f"  [FAIL] enable: {hand.last_error()}")
        return 1
    if not hand.wait_enabled(500):
        print(f"  [FAIL] wait_enabled: {hand.last_error()}")
        return 1

    time.sleep(0.2)  # 等 41/07 入快照，取当前姿态作插值起点
    # 插值起点来自实测，可能贴在限位表外；首帧就会越界被整帧拒发，先夹进表内。
    current = sample_args.clamp_to_table(hand.state().position_joint)

    print("2) 动作序列（50ms 插值下发）")
    ok = (
        act(hand, current, "张开", OPEN_POSE, 0.6)
        and act(hand, current, "半握", HALF_POSE, 0.8)
        and act(hand, current, "握拳（保持 2s）", FIST, 1.0, hold_seconds=2.0)
        and act(hand, current, "张开", OPEN_POSE, 1.0)
        and act_joint_wave(hand, current)
        and act(hand, current, "张开", OPEN_POSE, 0.6)
    )
    if not ok:
        hand.disable()
        return 1

    print("3) 失能")
    if not hand.disable():
        print(f"  [FAIL] disable: {hand.last_error()}")
        return 1

    print("\n完成（析构断开：尽力失能 + 关总线）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
