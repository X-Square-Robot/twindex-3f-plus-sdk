#!/usr/bin/env python3
# 「握拳竖起大拇指」示例：建链 → 清故障 → 使能 → 张开 →
# 食指 / 中指收拢成拳、拇指保持伸直（保持 2s）→ 张开 → 失能。
# 用法：PYTHONPATH=build/python python3 examples/python/thumb_up_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0（mock 无左右之别）
# 真机联调：python3 examples/python/thumb_up_demo.py can0（手会实际运动，注意行程内无障碍）；
#           python3 examples/python/thumb_up_demo.py --bus ethercat --right（从站位置缺省 0，/dev/EtherCAT0 需 root）
#
# 关节口径（7 个电机 ≠ 7 个独立自由度，M3 一路带两个关节）：
#   M1 拇指根部 / M2 拇指根部（往内）/ M3 拇指中段 + 指尖（同一电机联动）
#   M4 食指根部（往拇指方向）/ M5 食指根部（往前）
#   M6 中指根部（外展）/ M7 中指根部（往前）
# 握拳 = M4..M7 收拢；竖拇指 = M1..M3 保持张开位。
#
# 位置下发是单向帧，手侧约 500 ms 无新目标即释放力矩，所以按 50 ms 周期插值 / 重发。
# 姿态为演示值；越界目标会被整帧拒发（kOutOfRange），所以插值起点先夹进限位表；
# 实际到位情况以 state() 反馈读数为准。
# 退出码：0 = 完成，1 = 建链 / 使能 / 下发失败。

import sys
import time

import dexhand
from dexhand import ControlMode

import sample_args

STEP_S = 0.05  # 插值步长；每步都下发目标
HOLD_S = 0.20  # 保持姿态时的重发间隔

# 预设姿态演示值（限位表内；实机标定后按整机行程调整）
OPEN_POSE = [0.05, -0.10, 0.10, 0.10, 0.15, 0.20, 0.15]
THUMB_UP_POSE = [0.05, -0.10, 0.10, 0.55, 1.30, 1.45, 1.30]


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


def show_pose(hand, target):
    """目标 vs 实测：位置下发是单向帧，末帧发出后手指还在走，先按 50ms 重发 300ms 再读，
    免得把跟踪滞后当成不到位。详细反馈由手主动上报，留一拍即可落快照。"""
    for _ in range(6):
        if not hand.set_positions(target):
            print(f"  [FAIL] set_positions: {hand.last_error()}")
            return
        time.sleep(STEP_S)
    time.sleep(0.2)
    s = hand.state()
    print("  关节     目标     实测   误差 mrad")
    for i in range(dexhand.kMotorCount):
        err_mrad = (s.position_joint[i] - target[i]) * 1000.0
        print(f"  M{i + 1:<4} {target[i]:8.3f} {s.position_joint[i]:8.3f} {err_mrad:10.1f}")


def act(hand, current, label, target, duration, hold_seconds=0.0):
    print(f"动作：{label}")
    if not move_to(hand, current, target, duration):
        return False
    if hold_seconds > 0.0 and not hold(hand, target, hold_seconds):
        return False
    show_pose(hand, target)
    return True


def main():
    args = sample_args.parse(
        sys.argv[1:], "握拳竖起大拇指：拇指三轴保持张开、食指与中指收拢"
    )
    device = args.device_name
    print(f"dexhand-sdk {dexhand.__version__} —— thumb_up_demo（握拳竖拇指）")
    print(f"接口 {device}（{sample_args.open_hint(args)}）\n")

    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1
    info = hand.info()
    print(f"[ OK ] 已连接 {device}（{sample_args.side_name(info.side)}，"
          f"fw 0x{info.firmware_version:08X}）\n")

    # 板卡故障里的触觉链路状态不阻塞运行，清故障失败不作为中止条件
    if not hand.clear_faults():
        print(f"[WARN] clear_faults 返回 false（{hand.last_error()}），继续尝试使能")

    print("1) 使能（位置模式）")
    if not hand.enable(ControlMode.POSITION):
        print(f"  [FAIL] enable: {hand.last_error()}")
        return 1
    if not hand.wait_enabled(1000):
        error = hand.last_error()
        hand.disable()
        print(f"  [FAIL] wait_enabled: {error}")
        return 1

    time.sleep(0.2)  # 等反馈入快照，取当前姿态作插值起点
    # 插值起点来自实测，可能贴在限位表外；首帧就会越界被整帧拒发，先夹进表内。
    current = sample_args.clamp_to_table(hand.state().position_joint)

    print("2) 动作序列（50ms 插值下发）")
    ok = (
        act(hand, current, "张开", OPEN_POSE, 0.6)
        and act(hand, current, "握拳竖起大拇指（保持 2s）", THUMB_UP_POSE, 1.0, hold_seconds=2.0)
        and act(hand, current, "张开", OPEN_POSE, 1.0)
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
