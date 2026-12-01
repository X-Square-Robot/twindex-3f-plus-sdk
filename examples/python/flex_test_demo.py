#!/usr/bin/env python3
# 单轴测试示例：只让指定一路电机动起来（默认 M4 = 食指根部，往拇指方向），
# 分段前进再回位，其余 6 轴冻结在起点。
# 用途：观察该轴运动时对应手指各节是否跟随，判断是连杆联动、弹簧随动，还是根本没有驱动。
# 用法：PYTHONPATH=build/python python3 examples/python/flex_test_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号]
#       [轴号 1..7，默认 4] [最大目标 rad，默认取该轴量程的 80%] [--left | --right | --auto]
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 真机联调：python3 examples/python/flex_test_demo.py can0 4（只有食指根部会动，行程内勿有障碍物）；
#           python3 examples/python/flex_test_demo.py --bus ethercat --right 4（轴号仍是第一个位置参数）
#
# 做法：分成 5 段，每段前进 1/5、停 0.6 s，逐段打印目标 / 实测 / 速度 / 电流；
#       到最大目标位保持 2 s 后按同样分段回到起点，最后打印其余 6 轴的最大漂移。
# 位置下发是单向帧，手侧约 500 ms 无新目标即释放力矩，所以全程按 50 ms 周期重发。
# 退出码：0 = 完成，1 = 参数非法 / 建链 / 使能 / 下发失败。

import sys
import time

import dexhand
from dexhand import ControlMode

import sample_args

DEFAULT_AXIS_NO = 4       # M4：食指根部（往拇指方向）
DEFAULT_TRAVEL_RATIO = 0.8  # 默认最大目标 = 量程的 80%，两端留余量
SEGMENTS = 5

STEP_S = 0.05      # 下发 / 插值步长
ENABLE_SETTLE_S = 0.2  # 使能后取起点前的等待
MOVE_S = 0.40      # 每段插值时长
SETTLE_S = 0.60    # 每段到位后的保持与观察时间
TOP_HOLD_S = 2.0   # 最大目标位的保持时间
RETURN_S = 0.80    # 回程时长


def send_for(hand, target, seconds):
    """按 STEP_S 周期重发同一目标，持续 seconds。"""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not hand.set_positions(target):
            print(f"  [FAIL] set_positions: {hand.last_error()}")
            return False
        time.sleep(STEP_S)
    return True


def move_to(hand, current, target, seconds):
    steps = max(1, round(seconds / STEP_S))
    for k in range(1, steps + 1):
        alpha = k / steps
        pose = [c + (t - c) * alpha for c, t in zip(current, target)]
        if not hand.set_positions(pose):
            print(f"  [FAIL] set_positions: {hand.last_error()}")
            return False
        time.sleep(STEP_S)
    current[:] = target
    return True


def print_row(label, target, s, axis):
    """只打印被测这一路：目标 / 实测 / 误差 / 速度 / 电流。"""
    print(
        f"  {label:<10} {target:8.3f} {s.position_joint[axis]:8.3f}"
        f" {(s.position_joint[axis] - target) * 1000.0:9.1f}"
        f" {s.velocity_rad_s[axis]:10.3f} {s.current_ma[axis]:8d}"
    )


def print_other_axes_drift(s, origin, axis):
    worst = 0.0
    worst_axis = 0
    for i in range(dexhand.kMotorCount):
        if i == axis:
            continue
        drift = abs(s.position_joint[i] - origin[i])
        if drift > worst:
            worst = drift
            worst_axis = i
    print(
        f"\n其余 {dexhand.kMotorCount - 1} 轴最大漂移：M{worst_axis + 1}"
        f" {worst * 1000.0:.1f} mrad（应停在起点附近）"
    )


def main():
    args = sample_args.parse(
        sys.argv[1:],
        "单轴运动测试：只让指定一路电机动起来（默认 M4 食指根部）",
        "[轴号 1..7，默认 4] [最大目标 rad，默认取该轴量程的 80%]",
    )
    device = args.device_name
    axis_no = int(args.rest[0]) if len(args.rest) > 0 else DEFAULT_AXIS_NO
    if not 1 <= axis_no <= dexhand.kMotorCount:
        print(f"[FAIL] 轴号须在 1..{dexhand.kMotorCount} 之间，"
              f"当前 {args.rest[0] if len(args.rest) > 0 else ''}")
        return 1
    axis = axis_no - 1

    # 限位取 HandConfig 内置默认值（实机覆盖配置后此处以下发值为准）
    limits = dexhand.HandConfig()
    lower = limits.joint_lower_limit[axis]
    upper = limits.joint_upper_limit[axis]
    max_target = (
        float(args.rest[1])
        if len(args.rest) > 1
        else lower + (upper - lower) * DEFAULT_TRAVEL_RATIO
    )
    if not lower <= max_target <= upper:
        print(f"[FAIL] M{axis_no} 目标须在 [{lower:.3f}, {upper:.3f}] rad 内，当前 {max_target}")
        return 1

    print(f"dexhand-sdk {dexhand.__version__} —— flex_test_demo（单轴 M{axis_no} 运动测试）")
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

    time.sleep(ENABLE_SETTLE_S)  # 等反馈入快照，取起点
    measured = list(hand.state().position_joint)
    origin = sample_args.clamp_to_table(measured)  # 起点越表时夹到边界，否则整帧被拒发
    current = list(origin)
    for i in range(dexhand.kMotorCount):
        if origin[i] != measured[i]:
            print(f"起点 M{i + 1} {measured[i]:+.4f} 越出限位 "
                  f"[{limits.joint_lower_limit[i]:+.4f}, {limits.joint_upper_limit[i]:+.4f}]，"
                  f"夹到 {origin[i]:+.4f}（否则整帧会被拒发）")
    print(
        f"\n起点 M{axis_no} = {origin[axis]:+.3f} rad（量程 [{lower:+.3f}, {upper:+.3f}]），"
        f"其余轴冻结在此姿态；目标 {max_target:+.3f} rad"
    )
    print("\n  段         目标     实测   误差 mrad   速度 rad/s   电流 mA")
    print_row("起点", origin[axis], hand.state(), axis)

    print(f"2) 分段运动（每段前进 1/{SEGMENTS}，停 {SETTLE_S:.1f} s）")
    ok = True
    for seg in range(1, SEGMENTS + 1):
        target = list(origin)
        target[axis] = origin[axis] + (max_target - origin[axis]) * seg / SEGMENTS
        ok = move_to(hand, current, target, MOVE_S) and send_for(hand, target, SETTLE_S)
        if not ok:
            break
        print_row("前进", target[axis], hand.state(), axis)

    if ok:
        print(f"\n3) 最大目标位保持 {TOP_HOLD_S:.1f} s")
        top = list(origin)
        top[axis] = max_target
        ok = send_for(hand, top, TOP_HOLD_S)
        if ok:
            print_row("保持", max_target, hand.state(), axis)

    if ok:
        print("\n4) 分段回位")
        for seg in range(SEGMENTS - 1, -1, -1):
            target = list(origin)
            target[axis] = origin[axis] + (max_target - origin[axis]) * seg / SEGMENTS
            ok = move_to(hand, current, target, RETURN_S) and send_for(hand, target, SETTLE_S)
            if not ok:
                break
            print_row("回位", target[axis], hand.state(), axis)

    print("\n5) 失能")
    final_state = hand.state()
    if not ok:
        hand.disable()
        return 1
    print_other_axes_drift(final_state, origin, axis)
    if not hand.disable():
        print(f"  [FAIL] disable: {hand.last_error()}")
        return 1

    print("\n完成（析构断开：尽力失能 + 关总线）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
