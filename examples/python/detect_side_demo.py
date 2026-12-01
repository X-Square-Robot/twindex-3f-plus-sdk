#!/usr/bin/env python3
# detect_canfd 样例：先探测总线上挂着的灵巧手，再按探测结果打开。
# 用法：PYTHONPATH=build/python python3 examples/python/detect_side_demo.py [CAN 接口名，缺省自动识别]
# 无硬件时先在另一终端运行 mock 灵巧手（缺省模拟右手）：./build/tests/mock_hand vcan0
# 说明：探测是"只读"的——分别向左（04）、右（05）地址读设备信息，有应答即判定该侧在场；
#       缺席的那只约付一个请求超时（含重试约 400 ms），因此整次探测最多慢不到 1 秒。

import sys

import dexhand
from dexhand import Side

import sample_args

NAMES = {Side.LEFT: "左(04)", Side.RIGHT: "右(05)"}


def print_usage():
    print("探测总线上挂着哪只灵巧手（只读），再按探测结果打开")
    print(f"用法：{sys.argv[0]} [CAN 接口名，缺省自动识别]")
    print("      CAN 接口名  不给则在本机唯一的 CAN 接口上自动选择")
    print("  -h, --help  显示本说明并退出")


def main():
    argv = sys.argv[1:]
    if any(arg in ("-h", "--help") for arg in argv):
        print_usage()
        return 0
    if any(arg.startswith("-") and len(arg) > 1 for arg in argv):
        print_usage()
        return 2
    interface = argv[0] if argv else sample_args.pick_interface(sys.argv[0], buses=("canfd",))

    try:
        sides = dexhand.DexterousHand.detect_canfd(interface)
    except dexhand.HandException as e:
        print(f"[FAIL] 探测 {interface}：{e}")
        return 1

    if not sides:
        print(f"未探测到灵巧手（{interface}）：检查接线、供电与波特率。")
        return 1
    print(f"探测到 {len(sides)} 只灵巧手：" + " ".join(NAMES[s] for s in sides))

    # 用探测结果选侧别打开；info().side 回读须与所选一致（CAN 上侧别即地址）。
    picked = sides[0]
    try:
        hand = dexhand.DexterousHand.open_canfd(interface, picked)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {interface}：{e}")
        return 1

    info = hand.info()
    print(f"已打开 {interface}：fw=0x{info.firmware_version:08X} "
          f"hw=0x{info.hardware_version:08X} side={NAMES[info.side]}"
          f"（回读一致={'是' if info.side == picked else '否'}）")
    print("（双手同挂一条总线时两只都会列出，由调用方决定用哪只。）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
