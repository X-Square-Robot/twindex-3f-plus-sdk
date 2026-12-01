#!/usr/bin/env python3
# open_ethercat 样例：EtherCAT 接入 + 未装 IgH 时的异常处理。
# 用法：PYTHONPATH=build/python python3 examples/python/open_ethercat_demo.py [从站序号，默认 0]
#       [--ec-master 主站号] [--left | --right（默认右）]
# 侧别只能显式指定：EtherCAT 无 CAN 总线可探测，侧别由设备 SDO 2002:00 决定，
# 传入值仅用于交叉校验，不匹配会抛 hand side mismatch。
# 前置：宿主已编译安装 IgH 主站（master）且内核模块已加载（见 README「EtherCAT 支持」）；
#       无 IgH 的环境下本样例正好演示 HandException 的识别与提示。
# 注：Python 侧 HandException 不暴露 error() 检视口（消息文本即含原因），
#    故本样例对异常统一按 SKIP 处理。

import sys

import dexhand
from dexhand import Side

import sample_args


def main():
    requested_side, positional, ec_master = sample_args.parse_side_only(
        sys.argv[1:], "EtherCAT 接入，及未装 IgH 时的 kNotSupported 处理"
    )
    slave_position = int(positional[0]) if positional else 0
    # EC 侧别由设备 SDO 2002:00 决定，传入值仅用于交叉校验，不匹配抛 hand side mismatch。
    side = Side.RIGHT if requested_side is None else requested_side
    config = dexhand.HandConfig()
    config.ec_master_index = ec_master
    try:
        hand = dexhand.DexterousHand.open_ethercat(slave_position, side, config)
    except dexhand.HandException as e:
        print(f"[SKIP] EtherCAT 不可用：{e}")
        print("       安装 IgH、重编 SDK 并启动主站后即可启用，步骤见 README「EtherCAT 支持」。")
        return 0  # SKIP 是预期结果（环境差异），不算失败

    print(f"[ OK ] 已连接 EtherCAT 主站 {ec_master} 的从站 {slave_position}"
          f"（{sample_args.side_name(side)}）。")
    print("       总线懒激活：首次控制类调用才 activate；双手 = 同一主站下再 open 一个从站。")
    del hand
    return 0


if __name__ == "__main__":
    sys.exit(main())
