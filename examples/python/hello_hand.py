#!/usr/bin/env python3
# Python demo（与 C++ examples/cpp/hello_hand.cpp 同一流程）：
# 连接 → 设备信息/SN → 使能（位置模式）→ 预设姿态（握拳/张开，演示值，
# 2s 内按 50ms 步长插值下发）→ 状态 → 失能。
# 用法：PYTHONPATH=build/python python3 examples/python/hello_hand.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 真机联调：python3 examples/python/hello_hand.py can0（无需 mock）；
#           python3 examples/python/hello_hand.py --bus ethercat --right（从站位置缺省 0，/dev/EtherCAT0 需 root）
# 需先安装 wheel：pip install dist/dexhand_sdk-*.whl

import sys
import time

import dexhand
from dexhand import ControlMode, Side

import sample_args

FIST = [0.70, 0.75, 0.90, 0.55, 1.30, 1.45, 1.30]
OPEN_POSE = [0.05, -0.10, 0.10, 0.10, 0.15, 0.20, 0.15]

STEP_S = 0.05     # 插值步长；每步都下发目标
MOVE_S = 2.0      # 姿态过渡时长：满握/张开幅度大，分步下发避免全速冲击


def print_info(info):
    print(f"  boot=0x{info.bootloader_version:08X} fw=0x{info.firmware_version:08X} "
          f"hw=0x{info.hardware_version:08X} crc32=0x{info.firmware_crc32:08X}")
    print("  SN   = " + "".join(f"{b:02X}" for b in info.sn))
    print(f"  side = {'left(04)' if info.side == Side.LEFT else 'right(05)'}")


def print_state(s):
    print(f"  enabled={int(s.enabled)} mode={int(s.mode)} fault={int(s.any_fault)} "
          f"watchdog={int(s.watchdog_tripped)} received@{s.received_at_ms}ms")
    print("  motor   pos(rad)   cur(mA)  fault  temp(C)")
    for i in range(dexhand.kMotorCount):
        print(f"  M{i + 1}    {s.position_joint[i]:9.4f}  {s.current_ma[i]:7d}   "
              f"{s.fault[i]:5d}    {s.temperature_c[i]:4d}")


def move_to(hand, current, target, duration=MOVE_S):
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


def hold_pose(hand, current, pose):
    if not move_to(hand, current, pose):
        return False
    time.sleep(0.2)  # 等 41/07 入快照
    print_state(hand.state())
    return True


def main():
    args = sample_args.parse(
        sys.argv[1:], "端到端：建链 → 读设备信息 → 使能 → 预设姿态 → 失能"
    )
    device = args.device_name
    print(f"dexhand-sdk {dexhand.__version__} —— hello_hand（Python demo）")
    print(f"接口 {device}（{sample_args.open_hint(args)}）\n")

    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1

    print("1) 设备信息（open 时已读取缓存）")
    print_info(hand.info())

    print("2) 使能（位置模式）")
    if not hand.enable(ControlMode.POSITION):
        print(f"  [FAIL] enable: {hand.last_error()}")
        return 1
    if not hand.wait_enabled(500):
        print(f"  [FAIL] wait_enabled: {hand.last_error()}")
        return 1

    time.sleep(0.2)  # 等 41/07 入快照，取当前姿态作插值起点
    # 插值起点来自实测，可能贴在限位表外；首帧就会越界被整帧拒发，先夹进表内。
    current = sample_args.clamp_to_table(hand.state().position_joint)

    print("3) 预设姿态：握拳")
    if not hold_pose(hand, current, FIST):
        return 1

    print("4) 预设姿态：张开")
    if not hold_pose(hand, current, OPEN_POSE):
        return 1

    print("5) 失能")
    if not hand.disable():
        print(f"  [FAIL] disable: {hand.last_error()}")
        return 1

    print("\n完成（析构断开：尽力失能 + 关总线）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
