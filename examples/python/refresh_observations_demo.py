#!/usr/bin/env python3
# refresh_observations 样例：分组只读观测——不使能、不发目标、不清错、不续期看门狗。
# 用法：PYTHONPATH=build/python python3 examples/python/refresh_observations_demo.py [CAN 接口名]
#       [--bus canfd|ethercat[:从站位置]] [--ec-master 主站号] [--left | --right | --auto]
# 无硬件时先在另一终端运行 mock 灵巧手：./build/tests/mock_hand vcan0
# 侧别缺省自动探测；左手加 --left，右手加 --right。
# 说明：三组各查一次：DETAILED（位置 / 速度 / 电流 / 温度，各 7 值）、
#       JOINT_FAULTS（七路故障位掩码）、BOARD_FAULTS（板卡位掩码）。
#       timeout_ms 是这次查询的总等待预算（含内部子查询与重试），不按每项重新计时。
#       查询既不改 last_error()，也不给看门狗续期：启用看门狗（watchdog_timeout_ms > 0）
#       时，已使能的手长时间只读会被失能，控制循环里要照常按周期发目标。
#       EtherCAT：周期反馈能给的组（DETAILED / JOINT_FAULTS）都支持，故障位按 EC
#       的 bit0..8 定义；BOARD_FAULTS 无源，返回 NOT_SUPPORTED（计为不支持，不算失败）。
#       EC 查询不启动总线（查询不得变成指令），所以本样例先下发一次失能把总线拉起。
# 退出码：0 = 支持的组都成功，1 = 有组失败。

import sys

import dexhand

import sample_args

TIMEOUT_MS = 100


def print_reading(reading):
    name = getattr(reading.group, "name", str(reading.group).rsplit(".", 1)[-1])
    print(f"{name:<13} error={reading.error!s:<13} "
          f"起 {reading.started_at_ms} ms 终 {reading.completed_at_ms} ms", end="")
    if reading.status == "ok":
        print(f" 收包 @{reading.received_at_ms} ms 序号 {reading.source_seq}")
    else:
        print()
        return
    value = reading.value
    if "position_rad" in value:
        print("       位置 rad   ：" + " ".join(f"{v:8.4f}" for v in value["position_rad"]))
        print("       速度 rad/s ：" + " ".join(f"{v:8.4f}" for v in value["velocity_rad_s"]))
        print("       电流 mA    ：" + " ".join(f"{v:6d}" for v in value["current_ma"]))
        print("       温度 ℃     ：" + " ".join(f"{v:4d}" for v in value["temperature_c"]))
    elif "fault" in value:
        print("       故障位掩码 ：" + " ".join(f"0x{v:04X}" for v in value["fault"]))
    else:
        print(f"       板卡位掩码 ：0x{value['board_fault']:08X}")


def main():
    args = sample_args.parse(
        sys.argv[1:], "分组只读观测：一次查询取回位置 / 故障 / 板卡故障分组"
    )
    device = args.device_name
    try:
        hand = sample_args.open_hand(args)
    except dexhand.HandException as e:
        print(f"[FAIL] 打开 {device}：{e}（{e.error}）")
        return 1
    print(f"[ OK ] 已连接 {device}——只读，不使能、不发目标")

    if args.bus == "ethercat":
        # EC 惰性激活：查询不会自己拉起总线，先下发一次失能（只失能、不使能）。
        print("[INFO] EtherCAT 查询不启动总线：先下发一次失能把总线拉起"
              "（首次起链约 7–15 s）")
        if not hand.disable():
            print(f"[FAIL] 拉起 EtherCAT 总线（disable）：{hand.last_error()}")
            return 1

    failed = 0
    for group in (
        dexhand.ObservationGroup.DETAILED,
        dexhand.ObservationGroup.JOINT_FAULTS,
        dexhand.ObservationGroup.BOARD_FAULTS,
    ):
        reading = hand.refresh_observations(group, TIMEOUT_MS)
        print_reading(reading)
        if reading.status == "ok":
            continue
        if (args.bus == "ethercat"
                and group == dexhand.ObservationGroup.BOARD_FAULTS
                and reading.error == dexhand.Error.NOT_SUPPORTED):
            print("       [SKIP] EC 周期反馈没有板卡故障源（CAN 11/02 专有）")
            continue
        failed += 1

    # 只读性：这一路查询不改最近控制错误（控制类调用失败后才需要读它）。
    print(f"last_error 仍为 {hand.last_error()}（查询不写它）")
    print(f"{'[ OK ]' if failed == 0 else '[FAIL]'} 三组查询：{failed} 组失败")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
