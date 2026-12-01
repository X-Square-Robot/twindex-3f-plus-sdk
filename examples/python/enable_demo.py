#!/usr/bin/env python3
# enable 样例：切模式 + 使能（含 wait_enabled；enable 与 wait_enabled 同一流程演示），
# 保持 3s 后失能；保持阶段每 200ms 重发一次当前位姿，持续下发、不依赖看门狗。
# 用法：PYTHONPATH=build/python python3 examples/python/enable_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0 [--left]
# 侧别缺省自动探测；左手加 --left，右手加 --right。

import sys
import time

import dexhand
from dexhand import ControlMode

import sample_args


def main():
    args = sample_args.parse(
        sys.argv[1:], "使能（位置模式）+ 等待使能确认 + 保持 3 s 后失能"
    )
    device = args.device_name
    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1

    # 同模式重复使能幂等成功；跨模式自动 失能→切换→使能。
    if not hand.enable(ControlMode.POSITION):
        print(f"[FAIL] enable：{hand.last_error()}")
        return 1
    if not hand.wait_enabled(500):  # CAN 同步确认立即返回；语义为 EC 异步路径保留
        print(f"[FAIL] wait_enabled：{hand.last_error()}")
        return 1

    snap = hand.state()
    print(f"[ OK ] 已使能（位置模式），state().enabled={int(snap.enabled)}")

    # 保持 3s：给肉眼观察指示灯 / 上位机状态的时间窗；期间持续重发当前位姿，
    # 重发的就是使能时读到的实测位姿（= 原地保持）。
    if snap.received_at_ms == 0:
        print("[WARN] 未取到实测位姿，无法安全重发目标，跳过保持阶段")
    else:
        # 实测位姿可能贴在限位表外（静止位微越界），原样回发会被整帧拒发。
        hold_pose = sample_args.clamp_to_table(snap.position_joint)
        print("[INFO] 保持使能 3s（每 200ms 重发当前位姿，Ctrl-C 可提前结束）")
        hold_until = time.monotonic() + 3.0
        while time.monotonic() < hold_until:
            if not hand.set_positions(hold_pose):
                print(f"[FAIL] set_positions：{hand.last_error()}")
                break
            time.sleep(0.2)
        print(f"[ OK ] 保持结束，enabled={int(hand.state().enabled)}")

    hand.disable()
    return 0


if __name__ == "__main__":
    sys.exit(main())
