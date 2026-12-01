#!/usr/bin/env python3
# all_interfaces_ethercat_demo：EtherCAT 总线全接口遍历
# （与 examples/cpp/all_interfaces_ethercat_demo.cpp 同一流程）。
# 用法：PYTHONPATH=build/python python3 examples/python/all_interfaces_ethercat_demo.py [从站序号，默认 0]
#       [--ec-master 主站号] [--left | --right（默认右）]
# 侧别只能显式指定：EtherCAT 无 CAN 总线可探测，侧别由设备 SDO 2002:00 决定，
# 传入值仅用于交叉校验，不匹配会抛 hand side mismatch。
# 前置：宿主已装 IgH 主站（master）并重编本 SDK，且主站已启动（对应 /dev/EtherCAT<N>
#       存在、ethercat.conf 的主站网卡指向接手的网卡、主站服务已拉起），灵巧手从站在位——
#       见 README「EtherCAT 支持」。
#       建链失败时本样例打 [SKIP] 并退出 0：Python 侧 HandException 不暴露 error() 检视口，
#       无法区分"未编译 IgH"与"主站未启动"，故统一按环境差异处理（异常消息即含原因）；
#       C++ 侧同一样例能区分这两种情况。
# 说明：遍历顺序即接口依赖顺序（使能 → 位置指令 → 遥测 → 失能）。
#       末尾打印「接口 × 结果」表，有 FAIL 则退出码 1。
#       与 CAN FD 侧的差异：①遥测由 10ms 周期线程刷新，不发指令也在更新（回调同理）；
#       ②阻尼模式的 B 参数没有 EtherCAT 写入口，模式可进但阻尼力矩恒为 0。
#       单接口细节见 <接口>_demo.py；CAN FD 侧对照 all_interfaces_canfd_demo.py。
# ⚠️ 真机安全：遍历会进入位置模式，手会真实动作。上真机前确认供电与急停可控，
#    并按实机限位替换演示值。

import sys
import time

import dexhand
from dexhand import ControlMode, Side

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
    # 1) info：open 时经 SDO 读取并缓存，读它不产生总线往返。
    info = hand.info()
    print(f"     boot=0x{info.bootloader_version:08X} fw=0x{info.firmware_version:08X} "
          f"hw=0x{info.hardware_version:08X} crc32=0x{info.firmware_crc32:08X} "
          f"side={'left(04)' if info.side == Side.LEFT else 'right(05)'}")
    print("     SN=" + "".join(f"{b:02X}" for b in info.sn))
    print("     注意：版本字段的编码口径与 CAN FD 侧不同，两总线数值不可直接比较。")
    record("info", PASS, "open 时已缓存（查询类，不上总线）")

    # 2) last_error 两段式口径：未使能先发位置目标 → False + INVALID_STATE。
    early = hand.set_positions(POSE)
    early_err = hand.last_error()
    record("last_error", PASS if (not early and early_err == dexhand.Error.INVALID_STATE) else FAIL,
           f"未使能下发 → false + {early_err}；成功调用后即清零")

    # 3) 使能（位置模式）：首次控制类调用触发总线 activate（懒启动），
    #    同一主站下的全部从站应先 open 再开始控制。
    enabled = hand.enable(ControlMode.POSITION)
    check(hand, "enable", enabled, "POSITION；首次控制调用触发总线 activate")
    if not enabled:
        print("     使能失败：后续接口都依赖使能状态，遍历中止。")
        return
    check(hand, "wait_enabled", hand.wait_enabled(500),
          "等软件使能（≠电机到位）；本总线为异步路径，等待有实际意义")

    # 4) 位置控制 + 遥测快照：本总线遥测由周期线程刷新，不发指令也在更新。
    positions_ok = hand.set_positions(POSE)
    time.sleep(0.2)
    first = hand.state()
    time.sleep(0.2)  # 期间不发任何指令
    second = hand.state()
    check(hand, "set_positions", positions_ok, "关节坐标 rad，越界目标整帧拒发（kOutOfRange）")
    print("     反馈 M1..M7(rad)：" + " ".join(f"{p:.3f}" for p in second.position_joint))
    refreshed = second.received_at_ms > first.received_at_ms
    record("state", PASS if refreshed else FAIL,
           f"enabled={int(second.enabled)} mode={int(second.mode)} "
           f"fault={int(second.any_fault)} wd={int(second.watchdog_tripped)} "
           f"M1={second.position_joint[0]:.3f} rad {second.current_ma[0]} mA；"
           f"{second.received_at_ms - first.received_at_ms}ms 内未发指令收包时间仍前进="
           f"{'是（周期驱动）' if refreshed else '否'}")
    print("     故障位定义与 CAN 不同：本总线 bit0..8（bit8=MOS 过温），语义见 docs/sdk_api.md 的 state() 故障位表。")

    # 5) 回调式遥测：回调由周期线程触发（约 10ms 一拍），与是否发指令无关；
    #    callback=None 注销。中间仍按周期发指令。
    count = [0]  # list 绕开闭包只读限制

    def on_state(_s):
        count[0] += 1

    hand.set_state_callback(on_state)
    for _ in range(3):
        time.sleep(0.1)
        hand.set_positions(POSE)
    during = count[0]
    hand.set_state_callback(None)
    for _ in range(3):
        time.sleep(0.1)
        hand.set_positions(POSE)
    record("set_state_callback", PASS if (during > 0 and count[0] == during) else FAIL,
           f"注册期回调 {during} 次（周期驱动），注销后 {count[0]} 次（不再触发）")

    # 6) 清故障：本总线走 SDO 2003 序号 + 周期遥测确认（CAN FD 侧走 41/67 0xFF 复位）。
    check(hand, "clear_faults", hand.clear_faults(), "SDO 下发 + 遥测观察确认")

    # 7) 失能（析构断开时还会尽力失能一次，幂等）。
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


def run(slave_position, side, ec_master=0):
    # 从站枚举（只读，也是本次要遍历的接口之一）：列出主站上的本产品从站。
    # 与 CAN 侧 detect_canfd 对应，但侧别来自设备 2002:00，不靠逐地址试探。
    # 这里只做展示，从站位 / 侧别仍按命令行参数取（缺省 0 / 右）。
    try:
        detected = dexhand.DexterousHand.detect_ethercat(ec_master)
    except dexhand.HandException as e:
        if e.error == dexhand.Error.NOT_SUPPORTED:
            record("detect_ethercat", SKIP,
                   "本机 SDK 未编译 EtherCAT 支持（缺 IgH ecrt）；装 IgH 后重编即可")
            return print_summary("EtherCAT")
        record("detect_ethercat", FAIL, f"{e}")
        print("     排查：/dev/EtherCAT<主站号> 是否存在、主站服务是否已启动、\n"
              "          主站是否被别的进程占用、网线是否已接。")
        return print_summary("EtherCAT")
    if not detected:
        record("detect_ethercat", FAIL, f"主站 {ec_master} 上没有本产品从站")
        return print_summary("EtherCAT")
    record("detect_ethercat", PASS, "".join(
        f"从站 {found.position} {sample_args.side_name(found.side)}；" for found in detected
    ))

    config = dexhand.HandConfig()
    config.ec_master_index = ec_master
    try:
        hand = dexhand.DexterousHand.open_ethercat(slave_position, side, config)
    except dexhand.HandException as e:
        record("open_ethercat", SKIP, f"EtherCAT 不可用：{e}")
        print("     排查：本机 SDK 是否已装 IgH 后重编（缺 IgH 则 open 直接报不支持）、\n"
              "          /dev/EtherCAT<主站号> 是否存在、主站服务是否已启动、\n"
              "          ethercat.conf 的主站网卡指向是否正确、从站是否在位。")
        return print_summary("EtherCAT")
    record("open_ethercat", PASS,
           f"主站 {ec_master} 从站 {slave_position} 已连接（{sample_args.side_name(side)}）")

    traverse(hand)
    del hand  # 析构：尽力失能 + 退出总线（同主站最后一只手析构时停周期线程）
    return print_summary("EtherCAT")


def main():
    requested_side, positional, ec_master = sample_args.parse_side_only(
        sys.argv[1:], "EtherCAT 全接口遍历：按依赖顺序跑完该总线全部公开接口"
    )
    slave_position = int(positional[0]) if positional else 0
    # EC 侧别由设备 SDO 2002:00 决定，传入值仅用于交叉校验，不匹配抛 hand side mismatch。
    side = Side.RIGHT if requested_side is None else requested_side

    print(f"all_interfaces_ethercat_demo —— EtherCAT 全接口遍历"
          f"（主站 {ec_master}，从站 {slave_position}）")

    return run(slave_position, side, ec_master)


if __name__ == "__main__":
    sys.exit(main())
