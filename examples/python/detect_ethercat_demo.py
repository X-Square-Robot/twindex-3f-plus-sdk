#!/usr/bin/env python3
# detect_ethercat 样例：只读探测 EtherCAT 主站上挂着的灵巧手（从站位 + 侧别 + SN）。
# 用法：PYTHONPATH=build/python python3 examples/python/detect_ethercat_demo.py [--ec-master 主站号]
# 说明：探测只请求主站、读扫描表与 SDO，不注册从站、不激活，探完即释放；
#       侧别来自设备 SDO 2002:00（0 右 / 1 左），可直接把 position 传给 open_ethercat。
# 前置：宿主已编译安装 IgH 主站且主站已启动（`ethercat master` 能看到 MasterN）。

import sys

import dexhand
from dexhand import Error, Side

NAMES = {Side.LEFT: "左(04)", Side.RIGHT: "右(05)"}


def print_usage():
    print("探测 EtherCAT 主站上挂着的灵巧手（只读，不建链）")
    print(f"用法：{sys.argv[0]} [--ec-master 主站号]")
    print("      --ec-master N  EtherCAT 主站号（`ethercat master` 里的序号），缺省 0")
    print("      -h, --help     显示本说明并退出")
    print(f"示例：{sys.argv[0]} --ec-master 0")


def main():
    argv = sys.argv[1:]
    ec_master = 0
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-h", "--help"):
            print_usage()
            return 0
        if arg == "--ec-master":
            if index + 1 >= len(argv):
                print("[FAIL] --ec-master 需要一个值（主站号）")
                return 2
            try:
                ec_master = int(argv[index + 1])
            except ValueError:
                print(f"[FAIL] 主站号须为整数：{argv[index + 1]}")
                return 2
            index += 2
            continue
        print(f"[FAIL] 未知选项 {arg}（支持 --ec-master / -h）")
        print_usage()
        return 2

    try:
        found = dexhand.DexterousHand.detect_ethercat(ec_master)
    except dexhand.HandException as e:
        if e.error == Error.NOT_SUPPORTED:
            print("[SKIP] 本机 SDK 未编译 EtherCAT 支持（缺 IgH ecrt）。")
            print("       安装 IgH 后重编 SDK 即可启用，步骤见 README「EtherCAT 支持」。")
            return 0  # SKIP 是预期结果（环境差异），不算失败
        print(f"[FAIL] 探测主站 {ec_master}：{e}")
        if e.error == Error.SOCKET:
            print(f"       检查：`ethercat master` 是否有 Master{ec_master}、"
                  "本进程是否已被别的 open_ethercat 句柄占用。")
        return 1

    if not found:
        print(f"主站 {ec_master} 上未探测到 dexhand 灵巧手：检查从站接线与主站扫描表。")
        return 1
    print(f"主站 {ec_master} 上探测到 {len(found)} 只灵巧手：")
    for hand in found:
        sn = "".join(f"{byte:02X}" for byte in hand.sn)
        print(f"  从站位 {hand.position}  {NAMES[hand.side]}  SN={sn}")
    print("（侧别取自设备 SDO 2002:00；用上面的从站位与侧别调 open_ethercat 即可接入。）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
