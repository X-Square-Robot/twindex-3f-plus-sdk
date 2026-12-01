#!/usr/bin/env python3
# clear_faults 样例：故障清除（CAN 11/62 下发 + 双源遥测确认，最多观察 3 次）。
# 用法：PYTHONPATH=build/python python3 examples/python/clear_faults_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
#       --bus ethercat 下走 SDO 2003 序号 + 周期遥测确认（CAN FD 走 11/62 + 41/07 0x03）。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 说明：清除后由 SDK 主动查询关节故障位（41/07 0x03）与板卡故障码（11/02），
#       与使能状态无关，故障未排除时无需先使能。mock 灵巧手不带故障，本样例
#       恒成功；真机上若 state().any_fault=True，先排除故障根因（过流/超温等）
#       再清除，清不掉说明故障仍然存在。

import sys

import dexhand

import sample_args


def main():
    args = sample_args.parse(
        sys.argv[1:], "故障清除：下发清故障并用关节 / 板卡双源遥测确认"
    )
    device = args.device_name
    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1

    print(f"清除前 any_fault={int(hand.state().any_fault)}")
    if not hand.clear_faults():
        print(f"[FAIL] clear_faults：{hand.last_error()}")
        return 1
    print(f"清除后 any_fault={int(hand.state().any_fault)}")

    if hand.state().any_fault:
        print("故障仍在：逐电机故障位 = " + " ".join(str(f) for f in hand.state().fault))
        print("（位定义见 docs/sdk_api.md 的 state() 故障位表；先排根因再清）")
    else:
        print("[ OK ] 无残留故障。")
    hand.disable()
    return 0


if __name__ == "__main__":
    sys.exit(main())
