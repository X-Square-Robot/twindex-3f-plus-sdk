#!/usr/bin/env python3
# info 样例：读取设备标识（open 时缓存）。
# 用法：PYTHONPATH=build/python python3 examples/python/info_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。

import sys

import dexhand
from dexhand import Side

import sample_args


def main():
    args = sample_args.parse(
        sys.argv[1:], "读取设备标识（固件 / 硬件版本、SN、侧别；open 时已缓存）"
    )
    device = args.device_name
    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1

    info = hand.info()
    enc = (
        dexhand.VersionEncoding.DECIMAL_BYTE
        if args.bus == "canfd"
        else dexhand.VersionEncoding.BCD_PACKED
    )
    bootloader_text = dexhand.format_version(info.bootloader_version, enc)
    firmware_text = dexhand.format_version(info.firmware_version, enc)
    hardware_text = dexhand.format_version(
        info.hardware_version, dexhand.VersionEncoding.DECIMAL_BYTE
    )
    print(f"bootloader=0x{info.bootloader_version:08X}  {bootloader_text}")
    print(f"firmware  =0x{info.firmware_version:08X}  {firmware_text}")
    print(f"hardware  =0x{info.hardware_version:08X}  {hardware_text}")
    print(f"crc32     =0x{info.firmware_crc32:08X}")
    print("SN        =" + "".join(f"{b:02X}" for b in info.sn))
    print(f"side      ={'left(04)' if info.side == Side.LEFT else 'right(05)'}")
    print("注意：CAN FD 与 EtherCAT 的版本字段编码口径不同，数值不可直接比较。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
