#!/usr/bin/env python3
# state 样例：轮询方式读取状态快照（8 项上报中 5 项在 HandState 里）。
# 用法：PYTHONPATH=build/python python3 examples/python/state_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
#       --bus ethercat 下遥测由总线周期线程刷新（不依赖指令应答），样例仍按 CAN 节奏下发。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 说明：state() 返回最近一次遥测的快照，读它不发总线；但快照的来源是灵巧手
#       应答（纯应答式协议），所以要先发指令才有新遥测——本样例每轮先
#       set_positions 再读快照。看门狗默认关闭；置 watchdog_timeout_ms > 0 启用后，
#       只读不发会在超时后强制失能（enabled 掉 0、watchdog_tripped=True），须重新 enable。
#       下发目标取使能时读到的实测位姿（夹进限位表后下发，= 原地保持），样例不会移动手指。
#       position_joint=CAN 线上关节坐标（控制用），position_motor=编码器角度
#       （上报项）；内部电压轨取自 CAN 电压帧（逐电机上报，非零均值，
#       是手内稳压后的约 24 V 轨，不是外部供电电压）；
#       主控板卡温度协议未提供。

import sys
import time

import dexhand
from dexhand import ControlMode

import sample_args


def main():
    args = sample_args.parse(
        sys.argv[1:], "轮询读取状态快照（state()）"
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

    # 保持实测位姿：state() 的用途是读状态，不该顺手把手指掰到某个固定姿态。
    # 实测值可能贴在限位表外（静止位微越界），回发前先夹进表内——越界目标整帧拒发。
    anchor = hand.state()
    if anchor.received_at_ms == 0:
        print("[FAIL] 使能后仍未取到遥测，无法演示 state()")
        hand.disable()
        return 1
    pose = sample_args.clamp_to_table(anchor.position_joint)

    # 轮询 5 轮：每轮先发指令（灵巧手随之回 41/07 遥测），再读快照。
    # 控制循环里"下发+读状态"就是这样的固定搭配。
    for i in range(5):
        if not hand.set_positions(pose):
            print(f"[FAIL] set_positions：{hand.last_error()}")
            hand.disable()
            return 1
        time.sleep(0.1)  # 等 41/07 反馈入快照（首轮没有它读到的是空快照）
        s = hand.state()
        print(f"[{i}] enabled={int(s.enabled)} mode={int(s.mode)} fault={int(s.any_fault)} "
              f"wd={int(s.watchdog_tripped)} 收包@{s.received_at_ms}ms | "
              f"M1={s.position_joint[0]:.3f} rad {s.current_ma[0]}mA {s.temperature_c[0]}℃ "
              f"内部电压轨={s.bus_voltage_mv}mV")
        time.sleep(0.2)
    print("received_at_ms 是 steady 单调时钟，只用于同进程比新旧，不是墙钟。")
    hand.disable()
    return 0


if __name__ == "__main__":
    sys.exit(main())
