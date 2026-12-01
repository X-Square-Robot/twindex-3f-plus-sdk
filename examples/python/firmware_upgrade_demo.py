#!/usr/bin/env python3
# firmware_upgrade_demo 样例：先本地校验升级包，确认后再写入设备。
# 用法：PYTHONPATH=build/python python3 examples/python/firmware_upgrade_demo.py \
#           <升级包路径> [--bus canfd|ethercat[:从站位置]] [--interface <CAN 接口名>] \
#           [--ec-master 主站号] [--left | --right | --auto（默认自动探测）] [--yes]
# CAN 下接口名要用 --interface 给：第一个位置参数是升级包路径，裸写接口名会被当成包路径。
# 不带 --yes 时只做本地校验（不打开总线）：打印版本 / CRC32 / 载荷大小 / 布局 / 工程标识。
# 带 --yes 才会真正升级：内部先失能 → 写入整包 → 等重启 → 核对版本/CRC32。
# CAN FD 走 B0..B4 分片；EtherCAT 走 FoE 整包（只收标准 FPK，约 30 s，需
# /dev/EtherCAT<主站号> 写权限；升级会重启主站，同总线另一只手短暂停控）。
# 警示：升级期间手不受控，失败可能变砖；真机务必先跑本地校验、并确认包与设备型号匹配。
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0

import sys

import dexhand

import sample_args


def bcd_packed_version(version):
    # 十进制字节 → BCD 打包（EtherCAT 从站按 BCD 报版本）；任一字节 >99 返回 0。
    out = 0
    for shift in (24, 16, 8, 0):
        byte = (version >> shift) & 0xFF
        if byte > 99:
            return 0
        out = (out << 8) | ((byte // 10) << 4) | (byte % 10)
    return out


def same_firmware(device, image):
    # 同版本判据：版本按两种编码任一命中，且 CRC32 相等。
    return ((device.firmware_version == image.firmware_version
             or device.firmware_version == bcd_packed_version(image.firmware_version))
            and device.firmware_crc32 == image.crc32)


def usage(program):
    print("固件升级：先本地校验升级包，加 --yes 才真正写入设备（CAN FD / EtherCAT）")
    print(f"用法：{program} <升级包路径> [--bus canfd|ethercat[:从站位置]]")
    print("       [--interface <CAN 接口名>] [--ec-master 主站号]")
    print("       [--left | --right | --auto（默认自动探测）] [--yes]")
    print("      --bus canfd       （缺省）CAN FD：B0..B4 分片写入")
    print("      --bus ethercat    EtherCAT：FoE 整包写入（只收标准 FPK）")
    print("      --bus ethercat:N  同上并指定从站位置（N=0..65535；`ethercat=N` 等价）")
    print("      --interface <名>  CAN 接口名，不给则在本机唯一的 CAN 接口上自动选择")
    print("                        接口名必须用 --interface 给；第一个位置参数只认升级包路径")
    print("      --ec-master N     EtherCAT 主站号（`ethercat master` 里的序号），缺省 0")
    print("      --left / --right  显式指定发往哪只手（左 04 / 右 05）")
    print("      --auto            探测总线（缺省，仅 CAN FD）")
    print("      --yes             确认写入设备（不带则只做本地校验）")
    print("      -h, --help        显示本说明并退出")
    print("      注：EtherCAT 升级约 30 s，需 /dev/EtherCAT<主站号> 写权限；")
    print("          升级会重启主站，同总线另一只手会短暂停控。")


def progress(step):
    total = step.bytes_total
    percent = 0 if total == 0 else step.bytes_done * 100 // total
    print(f"  [{percent:3d}%] {str(step.stage):<14} {step.bytes_done}/{step.bytes_total} B")


def main():
    image_path = None
    args = sample_args.Args()  # 总线缺省 canfd
    confirmed = False
    argv = sys.argv[1:]
    i = 0
    while i < len(argv):
        arg = argv[i]
        i += 1
        if arg in ("-h", "--help"):
            usage(sys.argv[0])
            return 0
        elif arg == "--yes":
            confirmed = True
        elif arg == "--bus":
            if i >= len(argv):
                usage(sys.argv[0])
                return 2
            if not sample_args.parse_bus(argv[i], args):
                return 2
            i += 1
        elif arg.startswith("--bus="):
            if not sample_args.parse_bus(arg[len("--bus="):], args):
                return 2
        elif arg == "--ec-master":
            if i >= len(argv):
                usage(sys.argv[0])
                return 2
            args.ec_master = sample_args.parse_ec_master(argv[i])
            i += 1
        elif arg.startswith("--ec-master="):
            args.ec_master = sample_args.parse_ec_master(arg[len("--ec-master="):])
        elif arg == "--left":
            args.side = dexhand.Side.LEFT
        elif arg == "--right":
            args.side = dexhand.Side.RIGHT
        elif arg == "--auto":
            args.side = None
        elif arg == "--interface" or arg.startswith("--interface="):
            if arg == "--interface":
                if i >= len(argv):
                    usage(sys.argv[0])
                    return 2
                args.interface = argv[i]
                i += 1
            else:
                args.interface = arg[len("--interface="):]
            args.interface_given = True
        elif arg.startswith("-") and len(arg) > 1:
            usage(sys.argv[0])
            return 2
        elif image_path is None:
            image_path = arg
        else:
            usage(sys.argv[0])
            return 2

    if image_path is None:
        usage(sys.argv[0])
        return 2

    with open(image_path, "rb") as file:
        image = file.read()

    try:
        parsed = dexhand.DexterousHand.inspect_firmware_image(image)
    except dexhand.HandException as e:
        print(f"[FAIL] 升级包校验失败：{e}")
        return 1
    layout = "FPK（含 896 B 保留区）" if parsed.layout == dexhand.FirmwareLayout.FPK else "紧凑 OTA"
    print(f"包校验通过：{layout}  fw=0x{parsed.firmware_version:08X}  "
          f"crc32=0x{parsed.crc32:08X}  载荷={parsed.payload_size} B  "
          f"工程={parsed.project or '（未填）'}")
    if not confirmed:
        print("仅做本地校验，未连接设备（加 --yes 才会写入；升级会中断控制）。")
        return 0
    if args.bus == "ethercat" and parsed.layout != dexhand.FirmwareLayout.FPK:
        print("[FAIL] EtherCAT 只支持标准 FPK 整包，紧凑 OTA 请用 CAN FD。")
        return 1

    # 接口名留到真正写入前才解析：本地校验（无 --yes）不碰总线，本机没有 CAN 接口也能用。
    # EtherCAT 没有接口名，位置只从 --bus ethercat:N 取。
    if args.bus == "canfd":
        if not args.interface_given:
            args.interface = sample_args.pick_interface(sys.argv[0], how="--interface ",
                                                        canfd_requested=args.bus_explicit)
        args.device_name = args.interface
    else:
        args.device_name = f"EtherCAT 从站 {args.ec_position}"

    # 侧别与建链交给公共参数：CAN 未指定则探测总线，EC 侧别来自 SDO（未指定按右手）。
    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {args.device_name}：{e}")
        return 1

    before = hand.info()
    print(f"设备（{args.device_name}）：fw=0x{before.firmware_version:08X}  "
          f"crc32=0x{before.firmware_crc32:08X}  hw=0x{before.hardware_version:08X}")
    if same_firmware(before, parsed):
        print("设备已是该固件，无需升级。")
        return 0

    options = dexhand.UpgradeOptions()
    options.on_progress = progress
    result = hand.upgrade_firmware(image, options)
    status = result.status
    print(f"结果：{status}")

    if status == dexhand.UpgradeStatus.OK:
        after = hand.info()
        print(f"设备回读：fw=0x{after.firmware_version:08X}  "
              f"crc32=0x{after.firmware_crc32:08X}（须重新 enable 才能控制）")
        return 0
    if status == dexhand.UpgradeStatus.REJECTED:
        print(f"设备返回状态码 {result.device_status_code}（EtherCAT 下为 FoE 结果码）。")
        return 1
    if status == dexhand.UpgradeStatus.TRANSFER_FAILED:
        print("传输失败：设备并未切换固件，可重新运行本程序重试。")
        return 1
    if status == dexhand.UpgradeStatus.UNVERIFIED:
        print("未能核对版本：设备可能已在新固件上运行——请重新连接并读 "
              "info().firmware_version 确认，切勿自动重试升级。")
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
