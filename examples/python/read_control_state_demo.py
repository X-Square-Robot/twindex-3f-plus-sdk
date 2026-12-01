#!/usr/bin/env python3
# read_control_state 样例：独立读取"模式字节 + 七路使能位"，分三段核对：未使能 → 使能 → 失能。
# 用法：PYTHONPATH=build/python python3 examples/python/read_control_state_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 说明：该接口只读——不发目标、不清错、不续期看门狗，也不改 last_error()。
#       全 1 且模式为 1 才构成位置控制的实际状态；全零 enable_bits 可确认失能；
#       模式保留原始字节（包括尚未设置的 0），不按"未知即位置模式"猜测。
#       使能段用实测位姿做保持目标（每 100 ms 重发），样例不会移动手指。
#       EtherCAT：模式字节来自周期 TxPDO 回显；使能位在 EC 侧只有一个整手布尔量，
#       没有逐关节位，enable_bits 恒为 NOT_SUPPORTED（样例只核对模式，使能/失能
#       由 enable() / disable() 自己等回显确认）。EC 查询不启动总线，所以段 1 在
#       打开后、首次控制调用之前预期 mode=BUS_NOT_UP。
# 退出码：0 = 使能 / 失能两段与预期一致，1 = 有偏差或调用失败。

import sys
import time

import dexhand
from dexhand import ControlMode

import sample_args

TIMEOUT_MS = 100


def print_control(state):
    print(f"  status={state.status:<7} 起 {state.started_at_ms} ms 终 {state.completed_at_ms} ms")

    mode = state.mode
    line = f"  mode        error={mode['error']!s:<13} value={mode['value']}"
    if mode["status"] == "ok":
        line += f" 收包 @{mode['received_at_ms']} ms 序号 {mode['source_seq']}"
    print(line)

    bits = state.enable_bits
    values = " ".join(str(v) for v in bits["value"]) if bits["value"] is not None else "—"
    print(f"  enable_bits error={bits['error']!s:<13} value= {values}")


def all_enabled(state):
    return state.enable_bits["value"] is not None and all(
        bit == 1 for bit in state.enable_bits["value"]
    )


def all_disabled(state):
    return state.enable_bits["value"] is not None and all(
        bit == 0 for bit in state.enable_bits["value"]
    )


def main():
    args = sample_args.parse(
        sys.argv[1:], "独立读取模式字节与七路使能位（未使能 / 使能 / 失能三段）"
    )
    device = args.device_name
    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}（{e.error}）")
        return 1
    print(f"[ OK ] 已连接 {device}")
    ec = args.bus == "ethercat"

    # ---- 段 1：打开后未使能。这里只打印，不当作断言：上一进程可能留下使能状态。 ----
    print("\n==== 段 1：打开后（未由本进程使能）====")
    if ec:
        print("[INFO] EtherCAT 查询不启动总线：本段预期 mode=BUS_NOT_UP"
              "（段 2 使能时才会起链）")
    print_control(hand.read_control_state(TIMEOUT_MS))

    # ---- 段 2：使能位置模式，保持实测位姿，再读一次。 ----
    print("\n==== 段 2：使能位置模式后 ====")
    if not hand.enable(ControlMode.POSITION):
        print(f"[FAIL] enable：{hand.last_error()}")
        return 1
    # 位置下发是单向帧，反馈靠 41/07 应答；用实测位姿做目标，手不会动。
    anchor = hand.state()
    if anchor.received_at_ms == 0:
        print("[FAIL] 使能后仍未取到状态数据，无法保持位姿")
        hand.disable()
        return 1
    hold = list(anchor.position_joint)
    for _ in range(3):
        hand.set_positions(hold)  # 同时按周期下发
        time.sleep(0.1)
    enabled = hand.read_control_state(TIMEOUT_MS)
    print_control(enabled)
    if ec:
        # EC 没有逐关节使能位：只核对模式回显，使能本身已由 enable() 等过回显。
        ok = (
            enabled.mode["status"] == "ok"
            and enabled.mode["value"] == 0x01
            and enabled.enable_bits["error"] == dexhand.Error.NOT_SUPPORTED
            and hand.state().enabled
        )
        if not ok:
            print("[FAIL] 期望 mode=1、使能位报 NOT_SUPPORTED、整手已使能")
    else:
        ok = (
            enabled.mode["status"] == "ok"
            and enabled.enable_bits["status"] == "ok"
            and enabled.mode["value"] == 0x01
            and all_enabled(enabled)
        )
        if not ok:
            print("[FAIL] 期望 mode=1 且七路使能位全为 1")

    # ---- 段 3：确认式失能，再读一次（全零可确认失能；模式不确定不代表位置模式）。 ----
    print("\n==== 段 3：失能后 ====")
    if not hand.disable():
        print(f"[FAIL] disable：{hand.last_error()}")
        return 1
    disabled = hand.read_control_state(TIMEOUT_MS)
    print_control(disabled)
    if ec:
        if (disabled.enable_bits["error"] != dexhand.Error.NOT_SUPPORTED
                or hand.state().enabled):
            print("[FAIL] 期望使能位报 NOT_SUPPORTED 且整手已失能")
            ok = False
    elif disabled.enable_bits["status"] != "ok" or not all_disabled(disabled):
        print("[FAIL] 期望七路使能位全为 0")
        ok = False

    print(f"\n{'[ OK ]' if ok else '[FAIL]'} 使能 / 失能两段核对{'一致' if ok else '有偏差'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
