"""样例公共参数：总线（CAN FD / EtherCAT）+ 接口名 / 从站位置 + 侧别（左手 04 / 右手 05）。

--bus canfd        （缺省）第一个位置参数是 CAN 接口名；不给则自动识别
--bus ethercat     EtherCAT，从站位置缺省 0
--bus ethercat:N   同上，N 为从站位置（0..65535；`:N` 也可写成 `=N`）
--ec-master N      EtherCAT 主站号（`ethercat master` 里的序号），缺省 0
--left / --right   显式指定发往哪只手
--auto             探测总线（缺省行为，仅 CAN FD）：恰好一只就用它，两只同挂则要求显式指定
-h / --help        打印"样例说明 + 用法 + 各选项含义"后退出（说明由各样例自己传入）
其余位置参数按出现顺序留在 Args.rest：CAN 下第一个位置参数是接口名，EtherCAT 下位置参数
全部归样例自身（从站位置只从 --bus ethercat:N 取，避免与样例行参抢位）。

用法：
    args = sample_args.parse(sys.argv[1:])
    hand = sample_args.open_hand(args)    # 抛 dexhand.HandException
    pose = sample_args.clamp_to_table(hand.state().position_joint)  # 下发前先夹进限位表

EtherCAT 侧别来自 SDO 2002:00（可用 detect_ethercat 预先探测），未显式指定时按右手打开，
传入值只用于与设备侧别交叉校验。
"""

import os
import sys
from collections import namedtuple

import dexhand
from dexhand import Side

USAGE_HINT = "支持 --bus / --ec-master / --left / --right / --auto"

SYS_CLASS_NET = "/sys/class/net"

CanInterface = namedtuple("CanInterface", "name real state")


class Args:
    def __init__(self):
        self.bus = "canfd"  # "canfd" | "ethercat"
        self.bus_explicit = False  # 是否显式给了 --bus（缺省 CAN FD 时要提示当前总线）
        self.interface = ""  # CAN：空 = 未指定，由 pick_interface 决定
        self.interface_given = False
        self.ec_position = 0  # EtherCAT：从站位置（--bus ethercat:N）
        self.ec_master = 0  # EtherCAT：主站号（--ec-master N）
        self.side = None  # None = 自动探测
        self.rest = []
        self.device_name = ""  # 打印用：CAN 接口名 或 "EtherCAT 从站 N"


def side_name(side):
    return "左(04)" if side == Side.LEFT else "右(05)"


def print_usage(summary=None, extra=None, buses=("canfd", "ethercat")):
    """打印公共用法：summary 是"这个样例做什么"（-h 首行），extra 是本样例独有的位置参数。

    buses 是本样例支持的总线：只支持 CAN FD 的样例不打印 EtherCAT 选项（给了会报错）。
    """
    ec = "ethercat" in buses
    if summary:
        print(summary)
    tail = ("[--bus canfd|ethercat[:从站位置]] [--ec-master 主站号]"
            if ec else "[--bus canfd]")
    print(f"用法：{sys.argv[0]} [CAN 接口名] {tail} [--left | --right | --auto]")
    if extra:
        print(f"      其余位置参数：{extra}")
    print("      --bus canfd       （缺省）CAN FD：第一个位置参数是接口名，不给则自动识别")
    if ec:
        print("      --bus ethercat    EtherCAT：从站位置缺省 0")
        print("      --bus ethercat:N  同上并指定从站位置（N=0..65535；`ethercat=N` 等价）")
        print("      --ec-master N     EtherCAT 主站号（`ethercat master` 里的序号），缺省 0")
    print("      --left / --right  显式指定发往哪只手（左 04 / 右 05）")
    print("      --auto            探测总线（缺省，仅 CAN FD）：恰好一只就用它，两只同挂须显式指定")
    print("      -h, --help        显示本说明并退出")
    if ec:
        print("      注：EtherCAT 侧别来自 SDO 2002:00；未指定时按右手，传入值只做交叉校验")
        print("          （可先用 detect_ethercat 探测从站位与侧别）")


def print_usage_ec(summary=None):
    """EtherCAT 样例用：没有 CAN 接口名，侧别也只能显式指定。"""
    if summary:
        print(summary)
    print(f"用法：{sys.argv[0]} [从站位置，默认 0] [--ec-master 主站号] [--left | --right（默认右）]")
    print("      --ec-master N     EtherCAT 主站号（`ethercat master` 里的序号），缺省 0")
    print("      --left / --right  显式指定侧别，仅用于与设备侧别交叉校验（EC 侧别来自 SDO 2002:00）")
    print("      -h, --help        显示本说明并退出")


def _read_text(path):
    try:
        with open(path, encoding="utf-8") as file:
            return file.read().strip()
    except OSError:
        return ""


def list_can_interfaces(root=SYS_CLASS_NET):
    """扫描 sysfs 列出 CAN 设备：type == 280（ARPHRD_CAN），可与 veth / docker0 区分。

    root 缺省是真实 sysfs；测试时可指向假目录。读不到目录返回 None。
    """
    try:
        names = os.listdir(root)
    except OSError:
        return None
    found = []
    for name in sorted(names):
        base = os.path.join(root, name)
        if _read_text(os.path.join(base, "type")) != "280":
            continue
        real = os.path.isdir(os.path.join(base, "device"))
        found.append(CanInterface(name, real, _read_text(os.path.join(base, "operstate")) or "未知"))
    return found


def pick_interface(program, how="", root=SYS_CLASS_NET, buses=("canfd", "ethercat"),
                   canfd_requested=False):
    """未显式给接口名时决定用哪个：本机恰好一个 CAN 设备就用它。

    多个候选不做猜测——选错总线会直接作用到真机上（使能 / 下发位置 / 烧固件）。
    how：失败示例里接口名前面的写法（如 "--interface "）；缺省按位置参数写。
    buses：本样例支持的总线。
    canfd_requested：用户是否显式要 CAN FD（--bus canfd）。没显式要、样例又支持 EtherCAT 时，
                     没有 CAN 接口就给 EtherCAT 的跑法。
    失败打印原因并退出（退出码 2）。
    """
    found = list_can_interfaces(root)
    if found is None:
        print(f"[FAIL] 读不到 {root}，无法自动识别 CAN 接口，请显式指定接口名")
        sys.exit(2)
    if not found:
        print("[FAIL] 本机没有 CAN FD 接口")
        if "ethercat" in buses and not canfd_requested:
            print(f"       若在测 EtherCAT：{program} --bus ethercat --ec-master <主站号> [--right]")
        sys.exit(2)
    if len(found) == 1:
        item = found[0]
        if "ethercat" in buses and not canfd_requested:
            print("[INFO] 总线：CAN FD（缺省；EtherCAT 用 --bus ethercat --ec-master N）")
        print(f"[INFO] 自动选择 CAN 接口：{item.name}"
              f"（{'真实适配器' if item.real else '虚拟'}，{item.state}）")
        return item.name
    print(f"[FAIL] 检测到 {len(found)} 个 CAN 接口，无法自动选择，请显式指定：")
    for item in found:
        print(f"       {item.name:<8}（{'真实适配器' if item.real else '虚拟'}，{item.state}）")
    print(f"       例：{program} {how}{found[0].name}")
    sys.exit(2)


def parse_bus(value, args):
    """解析 --bus 的取值；EC 允许带从站位置后缀（`ethercat:N` / `ethercat=N`）。

    位置只能从这里给，位置参数一律留给样例自身，否则样例自己的行参会被吃掉。
    """
    cut = len(value)
    for mark in (":", "="):
        index = value.find(mark)
        if index >= 0:
            cut = min(cut, index)
    name = value[:cut]
    if name in ("canfd", "can"):
        if cut != len(value):
            print(f"[FAIL] CAN FD 不接受从站位置：{value}")
            return False
        args.bus = "canfd"
        args.bus_explicit = True
        return True
    if name not in ("ethercat", "ec"):
        print(f"[FAIL] 未知总线 {value}（支持 canfd | ethercat[:从站位置]）")
        return False
    args.bus = "ethercat"
    args.bus_explicit = True
    if cut == len(value):
        return True  # 缺省从站位置 0
    digits = value[cut + 1:]
    if not (digits.isascii() and digits.isdecimal()) or int(digits) > 65535:
        print(f"[FAIL] EtherCAT 从站位置须为 0..65535 的整数：{value}")
        return False
    args.ec_position = int(digits)
    return True


def parse_ec_master(value):
    """解析 --ec-master：IgH 主站序号（`ethercat master` 列出的 MasterN）。"""
    if not (value.isascii() and value.isdecimal()) or int(value) > 255:
        print(f"[FAIL] EtherCAT 主站号须为 0..255 的整数：{value}")
        sys.exit(2)
    return int(value)


def parse(argv, summary=None, extra=None, buses=("canfd", "ethercat")):
    """解析命令行；-h / --help 打印用法后退出（退出码 0），参数错退出（退出码 2）。

    buses 是本样例支持的总线：只支持 CAN FD 的样例传 ("canfd",)，给 --bus ethercat 直接报错。
    """
    args = Args()
    for arg in argv:
        if arg in ("-h", "--help"):
            print_usage(summary, extra, buses)
            sys.exit(0)

    # 总线决定第一个位置参数的含义（CAN 接口名 / EC 从站位置），先定总线再解析。
    index = 0
    while index < len(argv):
        arg = argv[index]
        index += 1
        if arg == "--bus":
            if index >= len(argv):
                print("[FAIL] --bus 需要一个值（canfd | ethercat）")
                sys.exit(2)
            value = argv[index]
            index += 1
        elif arg.startswith("--bus="):
            value = arg[len("--bus="):]
        else:
            continue
        if not parse_bus(value, args):
            sys.exit(2)
    if args.bus not in buses:
        print(f"[FAIL] 本样例不支持该总线：--bus {args.bus}（支持 {' / '.join(buses)}）")
        sys.exit(2)

    index = 0
    while index < len(argv):
        arg = argv[index]
        index += 1
        if arg == "--bus":
            index += 1  # 值已在预扫描里处理
        elif arg.startswith("--bus="):
            pass
        elif arg == "--ec-master":
            if index >= len(argv):
                print("[FAIL] --ec-master 需要一个值（主站号）")
                sys.exit(2)
            args.ec_master = parse_ec_master(argv[index])
            index += 1
        elif arg.startswith("--ec-master="):
            args.ec_master = parse_ec_master(arg[len("--ec-master="):])
        elif arg == "--left":
            args.side = Side.LEFT
        elif arg == "--right":
            args.side = Side.RIGHT
        elif arg == "--auto":
            args.side = None
        elif arg.startswith("-") and len(arg) > 1:
            print(f"[FAIL] 未知选项 {arg}（{USAGE_HINT}）")
            sys.exit(2)
        elif args.bus == "canfd" and not args.interface_given:
            args.interface = arg
            args.interface_given = True
        else:
            args.rest.append(arg)

    if args.bus == "ethercat":
        args.device_name = f"EtherCAT 从站 {args.ec_position}"
        return args
    if not args.interface_given:
        args.interface = pick_interface(sys.argv[0], buses=buses,
                                        canfd_requested=args.bus_explicit)
    args.device_name = args.interface
    return args


def parse_side_only(argv, summary=None):
    """EtherCAT 样例用：认侧别与主站号开关，返回 (side, 其余位置参数, 主站号)。

    EC 没有 CAN 接口名，也无法在不打开从站的情况下探测侧别（侧别来自 SDO 2002:00）。
    """
    side = None
    positional = []
    ec_master = 0
    index = 0
    while index < len(argv):
        arg = argv[index]
        index += 1
        if arg in ("-h", "--help"):
            print_usage_ec(summary)
            sys.exit(0)
        if arg == "--left":
            side = Side.LEFT
        elif arg == "--right":
            side = Side.RIGHT
        elif arg == "--auto":
            side = None
        elif arg == "--ec-master" or arg.startswith("--ec-master="):
            if arg == "--ec-master":
                if index >= len(argv):
                    print("[FAIL] --ec-master 需要一个值（主站号）")
                    sys.exit(2)
                text = argv[index]
                index += 1
            else:
                text = arg.split("=", 1)[1]
            try:
                ec_master = int(text)
            except ValueError:
                ec_master = -1
            if not 0 <= ec_master <= 255:
                print(f"[FAIL] EtherCAT 主站号须为 0..255 的整数：{text}")
                sys.exit(2)
        elif arg == "--bus" or arg.startswith("--bus="):
            print("[FAIL] 本样例只跑 EtherCAT，不需要 --bus"
                  "（从站位置用第一个位置参数）")
            sys.exit(2)
        elif arg.startswith("-") and len(arg) > 1:
            print(f"[FAIL] 未知选项 {arg}（支持 --ec-master / --left / --right）")
            sys.exit(2)
        else:
            positional.append(arg)
    return side, positional, ec_master


def resolve(interface, requested):
    """决定实际侧别；失败打印原因并退出（退出码 2）。"""
    if requested is not None:
        return requested
    try:
        found = dexhand.DexterousHand.detect_canfd(interface)
    except dexhand.HandException as e:
        print(f"[FAIL] 探测 {interface} 失败：{e}")
        sys.exit(2)
    if len(found) == 1:
        print(f"[INFO] 自动探测：{interface} 上是{side_name(found[0])}手")
        return found[0]
    if not found:
        print(f"[FAIL] {interface} 上没有探测到灵巧手（未接线 / 未上电？）")
        sys.exit(2)
    print(f"[FAIL] {interface} 上左右手同挂，请用 --left / --right 指定")
    sys.exit(2)


def resolve_side(args):
    """按 args 的总线解析侧别：EC 侧别来自设备 SDO，未显式指定时按右手。"""
    if args.bus == "ethercat":
        if args.side is None:
            print(f"[INFO] EtherCAT 侧别来自 SDO 2002:00，按{side_name(Side.RIGHT)}打开"
                  "（传入值只做交叉校验）")
            return Side.RIGHT
        return args.side
    return resolve(args.interface, args.side)


def open_hint(args):
    """打开前的环境提示：CAN FD 给 mock 回环入口，EtherCAT 给主站前置。"""
    if args.bus == "ethercat":
        return "需主站已启动：/dev/EtherCAT<主站号> 存在"
    return "无硬件先跑 mock：./build/tests/mock_hand"


def open_hand(args):
    """按 args 的总线建链（抛 dexhand.HandException）。"""
    side = resolve_side(args)
    if args.bus == "ethercat":
        config = dexhand.HandConfig()
        config.ec_master_index = args.ec_master
        return dexhand.DexterousHand.open_ethercat(args.ec_position, side, config)
    return dexhand.DexterousHand.open_canfd(args.interface, side)


def open_canfd(args):
    """只支持 CAN FD 的样例用：按 args 解析侧别并建链（抛 dexhand.HandException）。"""
    side = resolve(args.interface, args.side)
    return dexhand.DexterousHand.open_canfd(args.interface, side)


def clamp_to_table(pose):
    """把 7 轴姿态夹进限位表：set_positions 对越界目标整帧拒发，且整帧每一轴都会被
    校验，所以只夹目标轴不够，其余轴（通常是实测起点）也要夹。

    限位取 HandConfig 内置默认值——本目录样例都按默认配置打开，与 SDK 校验用同一张表。
    """
    limits = dexhand.HandConfig()
    lower, upper = limits.joint_lower_limit, limits.joint_upper_limit
    return [min(max(p, lower[i]), upper[i]) for i, p in enumerate(pose)]
