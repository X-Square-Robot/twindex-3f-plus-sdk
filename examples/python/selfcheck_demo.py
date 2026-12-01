#!/usr/bin/env python3
# 端到端自检：建链 → 清故障 → 使能 → 逐轴小步往返 → 全轴小步往返 → 失能。
# 用法：PYTHONPATH=build/python python3 examples/python/selfcheck_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号]
#       [步长 rad，默认 0.10] [--left | --right | --auto]
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0（mock 无左右之别）
# 真机联调：python3 examples/python/selfcheck_demo.py can0（手会实际运动，注意行程内无障碍）；
#           python3 examples/python/selfcheck_demo.py --bus ethercat --right 0.05（步长仍是第一个位置参数）
#
# 侧别由参数决定（缺省自动探测）：样例发往本侧地址，对侧手不会应答。其余接口用法相同。
# 与 set_positions_demo 的区别：位置下发是单向帧，手侧约 500 ms 无新目标即释放力矩，
# 所以本示例按 50 ms 周期重发目标，逐段保持 1 s，并在每段结束后回原位。
#
# 安全口径：起点一律取 state() 实测读数，目标 = 起点 + 步长（不做绝对定位，不硬闯限位）；
# 越出限位表的目标会被 SDK 整帧拒发，所以本示例在主机侧先把目标夹进表内，
# 起点已贴上限的轴直接跳过。任一次下发失败立即失能。
# 退出码：0 = 全部轴到位，2 = 有轴未到位，1 = 建链或使能失败。

import sys
import time

import dexhand
from dexhand import ControlMode, Side

import sample_args

HOLD_MS = 1000            # 每段保持时长
RESEND_MS = 50            # 目标重发周期
SETTLE_MS = 100           # 保持结束后等末帧反馈落快照
# 到位 / 回位判定阈值：大屈曲起点（实测 M7 起点 +0.69 rad）带载时稳态误差约 12 mrad，
# 10 mrad 会把正常轴判成"未到位"；坏轴误差量级远大，15 mrad 仍足以区分。
PASS_MILLIRAD = 15.0
MOTORS = dexhand.kMotorCount


def print_info(info):
    print(f"boot =0x{info.bootloader_version:08X}")
    print(f"fw   =0x{info.firmware_version:08X}")
    print(f"hw   =0x{info.hardware_version:08X}")
    print("sn   =" + "".join(f"{b:02X}" for b in info.sn))
    print(f"side ={'left' if info.side == Side.LEFT else 'right'}")


def print_state(s):
    print(f"enabled={int(s.enabled)} watchdog={int(s.watchdog_tripped)} any_fault={int(s.any_fault)}")
    print("位置 rad：" + "".join(f" {p:8.4f}" for p in s.position_joint))
    print("速度 rad/s：" + "".join(f" {v:8.4f}" for v in s.velocity_rad_s))
    print("电流 mA：" + "".join(f" {c:5d}" for c in s.current_ma))
    print("温度 ℃：" + "".join(f" {t:4d}" for t in s.temperature_c))
    print("故障位：" + "".join(f" 0x{f:04X}" for f in s.fault))
    print(f"板卡故障：0x{s.board_fault:08X}")


def hold(hand, target):
    """按 RESEND_MS 周期重发同一目标，持续 HOLD_MS。"""
    elapsed = 0
    while elapsed < HOLD_MS:
        if not hand.set_positions(target):
            return False
        time.sleep(RESEND_MS / 1000.0)
        elapsed += RESEND_MS
    return True


def read_positions(hand):
    """保持结束后的新读数：详细反馈由手主动上报，留一拍落快照即可。"""
    time.sleep(SETTLE_MS / 1000.0)
    return list(hand.state().position_joint)


def print_result(r):
    print(f"M{r['axis']}  起点 {r['origin']:+.4f} → 目标 {r['target']:+.4f}   "
          f"到位误差 {r['go_err_mrad']:6.2f} mrad   回位误差 {r['back_err_mrad']:6.2f} mrad"
          f"  {'OK' if r['ok'] else '未到位'}")


def print_limit_check(position):
    """起点已越出限位表的轴：其目标会被本示例夹回表内，逐轴环节可能整段跳过。
    限位取 HandConfig 内置默认值（实机覆盖后此处仅为参考）。"""
    limits = dexhand.HandConfig()
    lower, upper = limits.joint_lower_limit, limits.joint_upper_limit
    print("\n==== 起点对照限位表（内置默认值）====")
    out = [(i + 1, position[i], lower[i], upper[i]) for i in range(MOTORS)
           if position[i] < lower[i] or position[i] > upper[i]]
    if not out:
        print("7 轴均在内")
    for axis, pos, lo, hi in out:
        print(f"M{axis}  当前 {pos:+.4f}  限位 [{lo:+.4f}, {hi:+.4f}]")


def main():
    args = sample_args.parse(
        sys.argv[1:],
        "端到端自检：逐轴 / 全轴小步往返并打印到位误差表",
        "[步长 rad，默认 0.10]",
    )
    device = args.device_name
    step = float(args.rest[0]) if len(args.rest) > 0 else 0.10
    if not 0.0 < step <= 0.5:
        print(f"[FAIL] 步长须在 (0, 0.5] rad 内，当前 {args.rest[0] if len(args.rest) > 0 else ''}")
        return 1

    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1
    print(f"[ OK ] 已连接 {device}（{sample_args.side_name(hand.info().side)}）")
    print_info(hand.info())

    # 板卡故障里的触觉传感器链路状态不阻塞运行，清故障失败不作为中止条件。
    if not hand.clear_faults():
        print(f"[WARN] clear_faults 返回 false（{hand.last_error()}），继续尝试使能")
    if not hand.enable(ControlMode.POSITION):
        print(f"[FAIL] enable：{hand.last_error()}")
        return 1
    if not hand.wait_enabled(1000):
        print(f"[FAIL] wait_enabled 超时：{hand.last_error()}")
        hand.disable()
        return 1
    print("[ OK ] 已使能（位置模式）")
    print_limit_check(hand.state().position_joint)

    aborted = False
    results = []

    # ---- 逐轴小步往返：一次只动一路，便于定位单轴问题 ----
    print(f"\n==== 逐轴 +{step:.3f} rad 往返（阈值 {PASS_MILLIRAD:.0f} mrad）====")
    for axis in range(1, MOTORS + 1):
        idx = axis - 1
        origin = read_positions(hand)
        target = list(origin)
        target[idx] += step
        target = sample_args.clamp_to_table(target)
        r = {"axis": axis, "origin": origin[idx], "target": target[idx],
             "go_err_mrad": 0.0, "back_err_mrad": 0.0, "ok": False, "skipped": False}
        if r["target"] <= r["origin"]:  # 起点已贴上限：加步长被夹回，本轴不动
            print(f"M{axis}  起点 {r['origin']:+.4f} 已贴上限 {r['target']:+.4f}，跳过")
            r["skipped"] = True
            results.append(r)
            continue

        if not hold(hand, target):
            print(f"[FAIL] set_positions（M{axis}）：{hand.last_error()}")
            aborted = True
            break
        r["go_err_mrad"] = (read_positions(hand)[idx] - r["target"]) * 1000.0

        if not hold(hand, sample_args.clamp_to_table(origin)):
            print(f"[FAIL] set_positions（M{axis} 回原位）：{hand.last_error()}")
            aborted = True
            break
        r["back_err_mrad"] = (read_positions(hand)[idx] - r["origin"]) * 1000.0
        r["ok"] = (abs(r["go_err_mrad"]) <= PASS_MILLIRAD
                   and abs(r["back_err_mrad"]) <= PASS_MILLIRAD)
        print_result(r)
        results.append(r)

    # ---- 全轴同时往返：检查多轴并发时各路是否互相牵连 ----
    if not aborted:
        print(f"\n==== 全轴同时 +{step:.3f} rad 往返（阈值 {PASS_MILLIRAD:.0f} mrad）====")
        origin = read_positions(hand)
        target = sample_args.clamp_to_table([p + step for p in origin])
        if not hold(hand, target):
            print(f"[FAIL] set_positions（全轴）：{hand.last_error()}")
            aborted = True
        else:
            moved = read_positions(hand)
            print("到位误差 mrad：" + "".join(
                f" {(moved[i] - target[i]) * 1000.0:6.2f}" for i in range(MOTORS)))
            hold(hand, sample_args.clamp_to_table(origin))
            back = read_positions(hand)
            print("回位误差 mrad：" + "".join(
                f" {(back[i] - origin[i]) * 1000.0:6.2f}" for i in range(MOTORS)))

    print("\n失能前最后状态：")
    print_state(hand.state())
    if not hand.disable():
        print(f"[FAIL] disable：{hand.last_error()}")
    else:
        print("[ OK ] 已失能")

    passed = sum(1 for r in results if r["ok"])
    skipped = sum(1 for r in results if r["skipped"])
    msg = f"\n==== 自检结果：{passed}/{MOTORS - skipped} 轴到位（阈值 {PASS_MILLIRAD:.0f} mrad）"
    if skipped:
        msg += f"，{skipped} 轴跳过（起点已贴限位）"
    print(msg + " ====")
    for r in results:
        if not r["ok"] and not r["skipped"]:
            print(f"  未到位：M{r['axis']}")
    if aborted:
        return 1
    return 0 if passed + skipped == MOTORS else 2


if __name__ == "__main__":
    sys.exit(main())
