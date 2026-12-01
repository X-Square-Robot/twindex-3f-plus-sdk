#!/usr/bin/env python3
# all_interfaces_canfd_demo：CAN FD 总线全接口遍历（与 examples/cpp/all_interfaces_canfd_demo.cpp 同一流程）。
# 用法：PYTHONPATH=build/python python3 examples/python/all_interfaces_canfd_demo.py [CAN 接口名，缺省自动识别]
#       [--left | --right | --auto]
# 侧别缺省自动探测；左手加 --left，右手加 --right。两只同挂时须显式指定侧别。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 说明：遍历顺序即接口依赖顺序（使能 → 位置指令 → 遥测 → 阻尼 → 失能）。
#       末尾打印「接口 × 结果」表，有 FAIL 则退出码 1（SKIP 是环境差异，不算失败）。
#       单接口的细节与安全提示见 <接口>_demo.py；EtherCAT 侧对照 all_interfaces_ethercat_demo.py。
# ⚠️ 真机安全：遍历会让手真实动作（位置模式），阻尼模式下还会变"软"（外力可拖动）。
#    上真机前确认供电与急停可控，并按实机限位替换演示值。

import sys
import time

import dexhand
from dexhand import ControlMode, Error, Side

import sample_args

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
TAG = {PASS: "[ OK ]", FAIL: "[FAIL]", SKIP: "[SKIP]"}

POSE = [0.30, 0.30, 0.50, 0.30, 0.70, 0.80, 0.70]   # 限位内的演示姿态

STEPS = []  # [(接口, 判定, 结果)]


def record(api, verdict, result):
    print(f"{TAG[verdict]} {api:<20} {result}")
    STEPS.append((api, verdict, result))


def check(hand, api, returned, note=""):
    """期望成功：失败时把 last_error 一并记进表（控制类接口都是 bool + last_error 口径）。"""
    result = "true" if returned else f"false + {hand.last_error()}"
    if returned and note:
        result += f"（{note}）"
    record(api, PASS if returned else FAIL, result)


def traverse(hand):
    # 1) info：open 时已读取并缓存，读它不产生总线往返。
    info = hand.info()
    print(f"     boot=0x{info.bootloader_version:08X} fw=0x{info.firmware_version:08X} "
          f"hw=0x{info.hardware_version:08X} crc32=0x{info.firmware_crc32:08X} "
          f"side={'left(04)' if info.side == Side.LEFT else 'right(05)'}")
    print("     SN=" + "".join(f"{b:02X}" for b in info.sn))
    record("info", PASS, "open 时已缓存（查询类，不上总线）")

    # 2) last_error 两段式口径：未使能先发位置目标 → False + INVALID_STATE。
    early = hand.set_positions(POSE)
    early_err = hand.last_error()
    record("last_error", PASS if (not early and early_err == Error.INVALID_STATE) else FAIL,
           f"未使能下发 → false + {early_err}；成功调用后即清零")

    # 3) 使能（位置模式）：CAN 上使能由 41/07 infoType=0xFC 回读同步确认，wait_enabled 立即返回。
    enabled = hand.enable(ControlMode.POSITION)
    check(hand, "enable", enabled, "POSITION；跨模式切换 = 自动失能→切模式→使能")
    if not enabled:
        print("     使能失败：后续接口都依赖使能状态，遍历中止。")
        return
    check(hand, "wait_enabled", hand.wait_enabled(500), "等软件使能（≠电机到位）")

    # 4) 位置控制 + 遥测快照：CAN 是应答式协议，发一条指令才换回一帧 41/07。
    positions_ok = hand.set_positions(POSE)
    time.sleep(0.3)  # 等 41/07 入快照
    snapshot = hand.state()
    check(hand, "set_positions", positions_ok, "关节坐标 rad，越界目标整帧拒发（kOutOfRange）")
    print("     反馈 M1..M7(rad)：" + " ".join(f"{p:.3f}" for p in snapshot.position_joint))
    record("state", PASS,
           f"enabled={int(snapshot.enabled)} mode={int(snapshot.mode)} "
           f"fault={int(snapshot.any_fault)} wd={int(snapshot.watchdog_tripped)} "
           f"收包@{snapshot.received_at_ms}ms M1={snapshot.position_joint[0]:.3f} rad "
           f"{snapshot.current_ma[0]} mA")

    # 5) 分组只读观测：一次查询取一组，不发目标、不清错、不续期看门狗。
    detailed = hand.refresh_observations(dexhand.ObservationGroup.DETAILED, 100)
    joints = hand.refresh_observations(dexhand.ObservationGroup.JOINT_FAULTS, 100)
    board = hand.refresh_observations(dexhand.ObservationGroup.BOARD_FAULTS, 100)
    if detailed.status == joints.status == board.status == "ok":
        record("refresh_observations", PASS,
               f"DETAILED / JOINT_FAULTS / BOARD_FAULTS 均 ok，"
               f"序号 {detailed.source_seq} → {joints.source_seq} → {board.source_seq}")
    else:
        record("refresh_observations", FAIL,
               f"DETAILED={detailed.error} JOINT_FAULTS={joints.error} BOARD_FAULTS={board.error}")

    # 6) 控制状态读取：模式字节与七路使能位各有独立来源，不必靠 state().enabled 一个布尔推断。
    control = hand.read_control_state(100)
    bits = "".join(str(v) for v in control.enable_bits["value"] or [])
    ok = control.mode["status"] == "ok" and control.enable_bits["status"] == "ok"
    record("read_control_state", PASS if ok else FAIL,
           f"mode={control.mode['value']} enable_bits={bits}"
           + ("（位置控制实际状态）" if ok and control.mode["value"] == 0x01 and bits == "1111111" else ""))

    # 7) 回调式遥测：回调在 SDK 收包线程触发，随发指令的节奏来；callback=None 注销。
    count = [0]  # list 绕开闭包只读限制

    def on_state(_s):
        count[0] += 1

    hand.set_state_callback(on_state)
    for _ in range(5):
        hand.set_positions(POSE)
        time.sleep(0.1)
    during = count[0]
    hand.set_state_callback(None)
    for _ in range(5):
        hand.set_positions(POSE)
        time.sleep(0.1)
    record("set_state_callback", PASS if (during > 0 and count[0] == during) else FAIL,
           f"注册期 5 拍回调 {during} 次，注销后 {count[0]} 次（不再触发）")

    # 8) 清故障：下发 11/62 后主动查询关节故障位与板卡故障码确认，与使能状态无关。
    check(hand, "clear_faults", hand.clear_faults(), "下发 + 遥测观察确认")

    # 9) 阻尼模式（预留能力）：该模式下位置目标被固件忽略，但指令仍按周期下发。
    #    阻尼系数由固件固定、不可调（协议参数写入实测无效）；本步只验模式切换与保活。
    ok = hand.enable(ControlMode.DAMPING)
    hand.set_positions(POSE)
    time.sleep(0.2)
    check(hand, "enable(DAMPING)", ok, f"切入阻尼模式 mode={int(hand.state().mode)}")

    # 10) 失能（析构断开时还会尽力失能一次，幂等）。
    check(hand, "disable", hand.disable(), "析构时再尽力失能一次")


def print_summary(bus):
    passed = sum(1 for _, v, _ in STEPS if v == PASS)
    failed = sum(1 for _, v, _ in STEPS if v == FAIL)
    skipped = sum(1 for _, v, _ in STEPS if v == SKIP)
    print(f"\n接口 × 结果（{bus} 总线）")
    for api, verdict, result in STEPS:
        print(f"{TAG[verdict]} {api:<22} {result}")
    print(f"共 {len(STEPS)} 项：通过 {passed}，跳过 {skipped}，失败 {failed}。")
    return 1 if failed else 0


def run(interface, requested_side):
    # 侧别探测（只读，也是本次要遍历的接口之一）：--left / --right 显式指定则照办；
    # 未指定时恰好一只就用探测结果，两只同挂须显式指定（与 sample_args.resolve 同口径）。
    try:
        sides = dexhand.DexterousHand.detect_canfd(interface)
    except dexhand.HandException as e:
        record("detect_canfd", FAIL, str(e))
        return print_summary("CAN FD")
    names = " ".join(sample_args.side_name(s) for s in sides)
    if not sides:
        record("detect_canfd", FAIL, "无手应答（未接线 / 未上电）")
        return print_summary("CAN FD")
    if requested_side is None and len(sides) > 1:
        record("detect_canfd", FAIL, f"探测到 {names}（左右手同挂，请用 --left / --right 指定）")
        return print_summary("CAN FD")
    record("detect_canfd", PASS, f"探测到 {names}")

    side = requested_side if requested_side is not None else sides[0]

    try:
        hand = dexhand.DexterousHand.open_canfd(interface, side)
    except dexhand.HandException as e:
        record("open_canfd", FAIL, str(e))
        return print_summary("CAN FD")
    record("open_canfd", PASS, f"{interface} 已连接（{sample_args.side_name(side)}）")

    traverse(hand)
    del hand  # 析构：尽力失能 + 关总线
    return print_summary("CAN FD")


def main():
    args = sample_args.parse(
        sys.argv[1:], "CAN FD 全接口遍历：按依赖顺序跑完该总线全部公开接口",
        buses=("canfd",),
    )
    interface = args.interface

    print(f"all_interfaces_canfd_demo —— CAN FD 全接口遍历（接口 {interface}）")
    print(f"无硬件先在另一终端跑 mock：./build/tests/mock_hand {interface}\n")

    return run(interface, args.side)


if __name__ == "__main__":
    sys.exit(main())
