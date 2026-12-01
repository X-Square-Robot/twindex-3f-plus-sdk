# 灵巧手 SDK 开发者指南

## 关于本文

本文提供了 Linux x86_64 主机下接入灵巧手与 USB 相机的 SDK 接口和示例说明：覆盖 SDK 安装、硬件连接、样例与逐接口详解（附录 A），目前只提供 Python 接口。

---

## 0. 快速开始

开工前确认四项（判据与细节见 §1.1、§1.2）：

- **环境要求**：Linux x86_64，Python 3.8 及以上（任一 3.x 共用同一个 wheel），`python3 -m venv` 可用
- **通信协议**：CAN FD 与 EtherCAT 二选一，同包同接口，差异集中在建链、接线判读和少数能力边界，后文在分岔处标注。先按 §2 接好手与外部电源（24–48 V）；CAN FD 另需一个 USB-CAN FD 适配器；EtherCAT 不用适配器，一根网线接到已被 IgH（开源 EtherCAT 主站）接管的网口（整机出厂预装）
- **依赖**：无第三方 Python 依赖；但包链接 `libethercat.so.1`，即使只走 CAN FD 也要能加载（缺库判断与补装见附录 B）
- **安装**：离线装单个 wheel（`--no-index --no-deps`），完整说明见 §1.2

下面按实际接线选一条执行；命令都在 wheel 所在目录（`<交付目录>`）运行，样例用 `实际路径/` 占位。探测能列出在场的手，说明从装包到总线的链路已经通了。

### 0.1 CAN FD

`can0` 是 CAN 接口名，由 USB-CAN 适配器的驱动分配（相当于一块网卡）；实际名字用 `ip -br link show type can` 查，不同就替换——本节命令里共三处 `can0`。

```bash
# 进入 wheel 文件所在目录（样例路径按实际替换）
cd <交付目录>
# 需要 3.8 及以上；同一份 wheel 通用于所有 3.x
python3 -V
# 建独立虚拟环境，不碰系统 Python
python3 -m venv .venv

# 离线安装 SDK：--no-index 不联网、--no-deps 不解析依赖
.venv/bin/python -m pip install --no-index --no-deps \
    dexhand_sdk-1.1.1+both-py3-none-linux_x86_64.whl

# 先关闭 CAN 接口 can0（改速率前它必须处于关闭状态；本来就关着时会报错，已忽略）
sudo ip link set dev can0 down 2>/dev/null || true
# 配时序：仲裁段 1 Mbps、数据段 5 Mbps、采样点均 75%、开启 CAN FD
sudo ip link set dev can0 type can bitrate 1000000 sample-point 0.75 \
    dbitrate 5000000 dsample-point 0.75 fd on restart-ms 0
# 启用这个 CAN 接口（时序不持久，拔插 / 重启后要重配）
sudo ip link set dev can0 up

# 只读探测总线上有哪只手，不发控制、不使能
.venv/bin/python 实际路径/detect_side_demo.py
```

### 0.2 EtherCAT

主站号取 `ethercat master` 里显示的序号（`Master0` → `0`）；一台主站只接一只手时，从站位置保持缺省 `0`。

```bash
# 进入 wheel 文件所在目录（样例路径按实际替换）
cd <交付目录>
# 需要 3.8 及以上；同一份 wheel 通用于所有 3.x
python3 -V
# 建独立虚拟环境，不碰系统 Python
python3 -m venv .venv

# 离线安装 SDK：--no-index 不联网、--no-deps 不解析依赖
.venv/bin/python -m pip install --no-index --no-deps \
    dexhand_sdk-1.1.1+both-py3-none-linux_x86_64.whl

# 仅当 ldconfig -p | grep libethercat 无输出时才需要，<前缀> 换成库所在前缀（例：/usr/local/etherlab）
export LD_LIBRARY_PATH=<前缀>/lib

# 只读探测主站上挂着的灵巧手，不发控制、不使能
.venv/bin/python 实际路径/detect_ethercat_demo.py --ec-master 0
```

---

## 1. SDK 安装

### 1.1 前置条件

| 项 | 要求 | 不满足时 |
|---|---|---|
| 系统 | Linux **x86_64** | Windows / ARM 不在本包范围，需交叉构建 |
| Python | 3.8 及以上任一 3.x；包是 `py3-none-linux_x86_64` 通用 wheel，不按解释器次版本出包 | 低于 3.8 时装不上（包声明 `Requires-Python: >=3.8`）；换一个 3.8+ 的解释器 |
| venv 模块 | `python3.X -m venv` 可用（X 同所选解释器） | `sudo apt install python3.X-venv` |
| EtherCAT 主站 | IgH 已安装并在运行，`/dev/EtherCAT<N>` 存在且当前用户可读写 | **只用 CAN FD 时不需要主站**；走 EtherCAT 时由整机出厂系统预装（自建主机需自行安装主站），主站的配置与启停不要自行改动；缺主站 / 缺节点的判断见 §2.2，只是缺运行时库时按附录 B 补库（装库不等于启用主站） |
| 运行时库 | 本包直接链接 `libethercat.so.1`（IgH 主站的用户态库，随 IgH 装到 `/usr/local/lib`，不在本包内），**即使只走 CAN FD 也要能加载** | 缺库时 `import dexhand` 报 `libethercat.so.1: cannot open shared object file`；判断与补装见附录 B |
| sudo | 装 wheel、跑样例都不用；配置 **CAN FD 时序** 要用（§1.2 第 3 步） | 没有 sudo 时先只装包，把 §1.2 第 3 步的命令交给有权限的同事执行 |

四项只读检查，装包前先过一遍（都不改任何配置）：

```bash
# 仅 EtherCAT：主站服务在跑，列出接手的 MasterN，Phase: Idle、Active: no 属正常
ethercat master
# 仅 EtherCAT：设备节点存在且当前用户可读写（常见 crw-rw-rw-，读写 SDO 不需要 sudo）
ls -l /dev/EtherCAT*
# 两条总线都要：运行库在默认搜索路径里，有输出即不用设 LD_LIBRARY_PATH
ldconfig -p | grep libethercat
# 两条总线都要：解释器版本 3.8 及以上
python3 -V
```

### 1.2 安装（四步）

**第 1 步：建虚拟环境**（不碰系统 Python）

```bash
# 进入 wheel 文件所在目录
cd <交付目录>
# 确认是 3.8 及以上
python3 -V
# 建虚拟环境（路径也可换成任意可写目录）
python3 -m venv .venv
```

要指定解释器就换成 `python3.10 -m venv .venv` / `python3.12 -m venv .venv`；`.venv` 也可换成任意可写路径（如 `~/proj/.venv`），下文统一写作 `.venv`；`.venv` 绑定建它时的解释器，换 Python 版本要另建一个环境，不能复用。

**第 2 步：装 wheel**

```bash
# --no-index 只从本地文件装、--no-deps 不解析依赖、--upgrade 覆盖已装的旧版本
.venv/bin/python -m pip install --no-index --no-deps --upgrade \
    dexhand_sdk-1.1.1+both-py3-none-linux_x86_64.whl
```

**第 3 步：配 CAN FD 时序**（仅 CAN FD，走 EtherCAT 时跳过本步；先插好适配器，需要 sudo）

```bash
# 先关闭 CAN 接口 can0（改速率前它必须处于关闭状态；本来就关着时会报错，已忽略）
sudo ip link set dev can0 down 2>/dev/null || true
# 仲裁段 1 Mbps、数据段 5 Mbps、采样点均 75%、开启 CAN FD
sudo ip link set dev can0 type can \
    bitrate 1000000 sample-point 0.75 \
    dbitrate 5000000 dsample-point 0.75 fd on restart-ms 0
# 启用这个 CAN 接口（时序不持久）
sudo ip link set dev can0 up
```

这里的 **CAN 接口**就是适配器插上后多出的一块「网卡」（`ip link` 能看到，SocketCAN 用它收发帧），不是 SDK 的编程接口。`can0` 是它的名字，不同就按 `ip -br link show type can` 的实际输出替换。自检：

```bash
# 只读查看：state / bitrate / dbitrate / sample-point
ip -details link show dev can0
```

输出里应同时出现 `state ERROR-ACTIVE`、`bitrate 1000000`、`dbitrate 5000000`，且 `sample-point` 与 `dsample-point` 都是 `0.75`。采样点配不上（适配器时钟不是 80 MHz 时会出现）就改用显式时序：参数名与取值见 `ip link help can`。

**第 4 步：自检**

```bash
# 打印 SDK 运行时版本，期望 1.1.1
.venv/bin/python -c 'import dexhand; print(dexhand.__version__)'
# CAN FD：只读探测，没接硬件时跳过
.venv/bin/python 实际路径/detect_side_demo.py can0
# EtherCAT：只读探测主站 0，没接硬件或主站未起时跳过
.venv/bin/python 实际路径/detect_ethercat_demo.py --ec-master 0
```

能打印 `1.1.1` 即安装到位。

### 1.3 重装与升级

- **重装虚拟环境**：`import` 报错、装到一半中断这类说不清的问题，先 `rm -rf .venv` 后重做 §1.2 第 1–2 步。
- **升级 wheel**：新包放到 `<交付目录>`（原 wheel 所在目录），用新文件名重跑 §1.2 第 2 步。版本号变大时 `--upgrade` 直接替换；版本号没变（同版本重新打包）要加 `--force-reinstall`，否则 pip 会跳过。pip 认的是发行名 `dexhand-sdk`，不是模块名 `dexhand`。

---

## 2. 硬件连接

### 2.1 灵巧手（CAN FD）

![灵巧手 CAN FD 接线示意](images/hand-canfd-wiring.png)

| 项 | 要求 | 说明 |
|---|---|---|
| 主机侧连接 | USB-CAN FD 适配器，插上后被内核识别成一块 CAN 接口（相当于网卡，SocketCAN 用它收发帧） | 实测型号 **PEAK PCAN-USB FD** → 接口名 `can0`；其它支持 CAN FD 的 SocketCAN 适配器原理相同，未逐个验证 |
| 供电 | 外部可调稳压电源 **24–48 V**，电流 **5 A** | **实测**电压靠近下限（24 V）时会出现部分电机零电流、零位移（不是 SDK 缺陷）；调试建议 32 V 以上并把限流给足 |
| 侧别 | `Side.LEFT` / `Side.RIGHT`，建链时由 `open_canfd(接口名, side)` 传入 | 侧别指的**是这根 CAN 接口上挂的哪只手**，与接口名无关（默认 `RIGHT`）；一只手一个 CAN 接口，双手同时接需两个适配器；不确定就先用 `detect_canfd` 探测 |
| 关节数 | 7 路（三指共 9 个物理关节，2 个为联动关节，无独立电机） | 控制/状态数据都是 7 个值，不要按 9 个凑 |

接线后的逐级确认：

```bash
# 1) CAN 接口在不在（适配器插上后才有；插拔/休眠后会重建，名字可能变）
ip -br link show type can

# 2) 时序对不对（只读；不改任何配置）
ip -details link show dev can0

# 3) 只读探测总线上有哪只手（不发控制、不使能）
.venv/bin/python 实际路径/detect_side_demo.py can0
```

三条命令均只读，判读要点：

- **第 1 步** —— 一条都没有 = 适配器没插上或驱动没起：`lsusb` 能看到适配器（`0c72:0012`）而这里为空，通常是内核模块没加载，`sudo modprobe peak_usb` 后重查（缺模块时装 `linux-modules-extra-$(uname -r)`）；名字按输出实际值填，本机只有一块 CAN 接口时样例可省略，零块或多块必须显式写。
- **第 2 步** —— 应看到 `state ERROR-ACTIVE`、`bitrate 1000000`、`dbitrate 5000000`，`sample-point` 与 `dsample-point` 都是 `0.75`（手侧固件固定，主机侧只能对齐）。是 DOWN 或数值不对，回 §1.2 第 3 步重配；时序不持久，拔插、休眠、重启后都要重跑。
- **第 3 步** —— 打印 `探测到 1 只灵巧手：…` 一类行即链路通（右手显示 `右(05)`、左手 `左(04)`，侧别来自手的应答地址而非接线）。没探到，按序查：供电 → CAN H/L 接反 → 第 2 步数值 → 接口名。

### 2.2 灵巧手（EtherCAT）

![灵巧手 EtherCAT 接线示意](images/hand-ethercat-wiring.png)

| 项 | 要求 | 说明 |
|---|---|---|
| 主站 | IgH EtherCAT 主站已安装并处于运行状态 | 由整机出厂系统预装，本文不含主站的安装与启停步骤；自建主机需自行安装主站，缺库时按附录 B 补库。判定见本节接线后的两步确认 |
| 接线 | 手的 EtherCAT 口接「已绑主站」的网口，一根网线一只手 | 接到没有主站绑定的网口上，`detect_ethercat` 看不到它 |
| 侧别 | `Side.LEFT` / `Side.RIGHT`，建链时传入 | 传入的侧别与设备实际不符时，建链直接报错 |
| 供电 | 外部可调稳压电源 **24–48 V**、**5 A** | 与 CAN FD 相同，见 §2.1；欠压同样表现为部分电机不动 |
| 关节数 | 7 路 | 同 §2.1 |

接线后的逐级确认：

```bash
# 1) 主站服务是否在跑、每个主站绑哪块网口、该网口的物理链路
ethercat master

# 2) 只读探测：只请求主站扫描表并读侧别 SDO，不注册从站、不激活、不使能
.venv/bin/python 实际路径/detect_ethercat_demo.py --ec-master 0
```

两条命令都是只读的，分别对应下面两段：

- **第 1 步：主站状态** —— `ethercat master` 每个主站一段，段内看三行：
  - `Phase: Idle` / `Active: no`：服务在跑、总线空闲（SDK 在首帧控制指令时激活，进程退出后恢复）；
  - `Main: 03:00.0 (attached)`：绑定的网口，`attached` 表示已被主站接管；
  - `Link:`：只看物理层载波。接线的那一段应为 `UP`，没接线的那一段 `DOWN` 属正常；接线段若是 `DOWN`，先查网线、供电、网口是否被 down，别自行重启主站或改配置。
- **第 2 步：探没探到** —— 打印 `从站位 <位置>  <侧别>  SN=<序列号>` 一类行即链路通（右手显示 `右(05)`、左手 `左(04)`，侧别来自设备上报，不取决于接的是哪根线）。

- **接第二只手** —— 每只手接一个独立主站，不要两只手共用同一个主站号。

### 2.3 USB 相机

![USB 相机接线示意](images/usb-camera-wiring.png)

| 项 | 说明 |
|---|---|
| 连接 | 标准 UVC 相机，**Type-C 直插主机 USB 口**，内核 `uvcvideo` 免驱；每个相机建一个 `/dev/videoN` 采集节点，一只手上 2 路、各自一根线 |
| 枚举范围 | `enumerate()` 只列**本产品相机**（VID `1bcf` + 设备名 `SPCA2650` 前缀）；`open()` 不校验型号，已知节点可直接打开 |
| 链路 | **独立于手控制**，与总线（CAN FD / EtherCAT）互不影响，不需要先打开手 |
| 权限 | 本机图形界面登录后免 sudo；SSH 远程使用需把用户加入 `video` 组，或由管理员单独放开节点权限 |
| 独占 | 一个相机节点（`/dev/videoN`）同一时刻只能被一个程序打开：已有一个程序在取流时，另一个再打开会失败（抛 `CameraException`，`error` 为 `NOT_FOUND`）；两台相机是两个节点，可分别给不同程序 |

接线后的确认：

```bash
# 看相机节点在不在、属主与权限
ls -l /dev/video*
# 看每个节点驱动上报的设备名：本产品相机的设备名以 SPCA2650 开头
v4l2-ctl --list-devices
# 看节点被谁占着（没人占用时无输出；别的用户的进程可能要加 sudo 才显示）
fuser -v /dev/video0
# 只打印参数说明；去掉 -h 才打开相机取帧
.venv/bin/python 实际路径/camera_demo.py -h
```

`v4l2-ctl` 不在时用 `lsusb | grep -i 1bcf` 确认模组已插上；枚举为空但 `ls /dev/video*` 有节点，说明设备名不匹配本产品，不是链路故障。像素格式、默认参数与取流细节见 A.2。

---

## 3. 示例与接口速查

### 3.1 样例

所有样例都支持 `-h`：只打印参数说明，不连设备，退出码 0。

除本节末尾「总线专属样例」外，灵巧手样例默认走 CAN FD；换 EtherCAT 只加 `--bus ethercat[:从站位置]`（主站号非 `0` 时再加 `--ec-master N`），脚本不用改。通用参数如下：

- `--bus`：`canfd`（缺省）/ `ethercat` / `ethercat:N`，`N` 是 EtherCAT 从站位置、缺省 `0`；CAN FD 下写 `canfd:N` 会被拒绝。
- `--ec-master`：`0..255`，缺省 `0`，即 `ethercat master` 里的 `MasterN`。
- `--left` / `--right` / `--auto`：缺省 `--auto`；CAN FD 下先探测再决定，EtherCAT 下以设备上报的侧别为准，省略时按右手发起并核对，不一致报错（接左手须显式 `--left`）。

例（EtherCAT，主站 1、从站位置 0、左手）：`.venv/bin/python 实际路径/selfcheck_demo.py 0.10 --bus ethercat --ec-master 1 --left`

| 样例 | 对应接口 | 作用 |
|---|---|---|
| `open_canfd_demo.py` | `open_canfd` | 只读：建链并演示失败异常口径 |
| `detect_side_demo.py` | `detect_canfd` | 只读：探测总线上有哪只手，再按结果打开（额外参数：接口名） |
| `info_demo.py` | `info` | 只读：固件/硬件版本、SN、侧别（open 时已缓存）；版本以十六进制 + 文本双列显示 |
| `clear_faults_demo.py` | `clear_faults` | 只读：清故障 + 关节/板卡双源状态确认 |
| `refresh_observations_demo.py` | `refresh_observations` | 只读：三组各查一次——详细状态 / 关节故障 / 板卡故障（额外参数：接口名） |
| `enable_demo.py` | `enable` / `wait_enabled` | 位置模式使能，保持 3 s 后失能（微动） |
| `disable_demo.py` | `disable` | 失能并观察 `state().enabled` 翻转 |
| `read_control_state_demo.py` | `read_control_state` | 未使能 → 使能 → 失能三段回读模式与七路使能位（使能后保持实测位姿，不动手指） |
| `state_demo.py` | `state` | 使能后轮询状态数据（含看门狗行为说明），保持当前位姿 |
| `state_callback_demo.py` | `set_state_callback` | 状态回调 + 注销（下发固定演示姿态 `0.30/0.30/0.50/0.30/0.70/0.80/0.70`） |
| `set_positions_demo.py` | `set_positions` | 位置控制 + 反馈对照（同上，**明显动作**） |
| `last_error_demo.py` | `last_error` | 未使能下发（应失败）→ 使能后下发演示姿态、成功即清零 → 失能（同上，**明显动作**） |
| `hello_hand.py` | 端到端 | 建链 → 信息 → 使能 → 预设姿态 → 失能（小幅度张开姿态） |
| `actions_demo.py` | 端到端 | 插值完成张开 / 半握 / 握拳 / 逐关节弯曲（**动作幅度最大**） |
| `thumb_up_demo.py` | 端到端 | 握拳竖拇指，保持 2 s（食指中指收拢） |
| `selfcheck_demo.py` | 端到端自检 | 逐轴 + 全轴小步往返，打印到位/回位误差表；参数 `[步长 rad，默认 0.10]` |
| `flex_test_demo.py` | 单轴测试 | 只让指定一路电机动（默认 M4 食指根部），分段前进再回位、其余 6 轴冻结；参数 `[轴号 1..7，默认 4]`（轴号从 1 起计，比 A.1.9 的下标大 1）、`[最大目标 rad]` |
| `firmware_upgrade_demo.py` | `inspect_firmware_image` / `upgrade_firmware` | 校验/写入固件镜像：不带 `--yes` 只做本地校验（不碰总线），加 `--yes` 才写入（写入期间手不受控、不能断电）；升级包由固件侧提供（本包不含 `.fpk`），失败可能变砖。 |

**USB 相机（与手控制无关，可单独跑）**

| 样例 | 对应接口 | 作用 |
|---|---|---|
| `camera_demo.py` | `enumerate` / `open` / `read_frame` | 连续取帧，打印尺寸/步长/时间戳/实测帧率，可落盘灰度 PGM |
| `camera_snapshot_demo.py` | `enumerate` / `open` / `read_frame` | 单帧转 RGB 存 PNG / JPEG；**需要 Pillow**（`pip install pillow`，仅示例需要，需联网） |
| `camera_record_demo.py` | `enumerate` / `open` / `read_frame` | 录指定时长成 AVI（MJPG）；**需要 Pillow**（同上） |

**总线专属样例**：`open_canfd_demo.py`、`detect_side_demo.py` 只跑 CAN FD；`open_ethercat_demo.py`、`detect_ethercat_demo.py` 只跑 EtherCAT。这些样例不认 `--bus`，给了不支持的总线会直接报错退出。

### 3.2 接口速查

**灵巧手 `dexhand.DexterousHand`（18 个接口）**

「总线」列：**两** = CAN FD 与 EtherCAT 都可用；**CAN** / **EC**（EtherCAT）= 只有该总线有；**—** = 与总线无关（本地格式化，不建链）。

| 接口 | 总线 | 作用 | 关键参数 | 返回 / 失败口径 |
|---|---|---|---|---|
| `open_canfd` | CAN | 建立 CAN FD 连接 | 接口名、`Side`、`HandConfig` | 手对象；失败抛 `HandException` |
| `detect_canfd` | CAN | 只读探测总线上的手 | 接口名 | `list[Side]`，空 = 无应答；接口打不开抛 `HandException` |
| `open_ethercat` | EC | 建立 EtherCAT 连接（首次控制调用才激活） | 从站位置、`Side`、`HandConfig`（含主站号） | 手对象；失败抛 `HandException` |
| `detect_ethercat` | EC | 只读探测主站上的手（从站位 / 侧别 / SN） | 主站号 | `list[DetectedHand]`，空 = 无本产品从站；主站打不开抛 `HandException` |
| `info` | 两 | 版本 / SN / 侧别（open 时缓存） | 无 | `HandInfo` |
| `enable` | 两 | 切模式并使能 | `ControlMode` | `bool` |
| `disable` | 两 | 失能 | 无 | `bool` |
| `wait_enabled` | 两 | 等软件使能反馈（≠电机到位） | 超时 ms | `bool` |
| `set_positions` | 两 | 位置目标（关节坐标 rad） | 7 个 | `bool`；越界 `OUT_OF_RANGE` 整帧拒发 |
| `clear_faults` | 两 | 清故障并确认 | 无 | `bool` |
| `state` | 两 | 最近一次状态数据（只读缓存） | 无 | `HandState` |
| `set_state_callback` | 两 | 注册 / 注销状态回调 | 回调或 `None` | 无 |
| `last_error` | 两 | 最近一次错误码 | 无 | `Error` |
| `inspect_firmware_image` | 两 | 本地校验升级包（不碰总线） | 包字节 | `FirmwareImageInfo`；失败抛 `HandException` |
| `upgrade_firmware` | 两 | 写固件并核对版本 | 包字节、`UpgradeOptions` | `UpgradeResult`（失败看 `status`，不抛） |
| `refresh_observations` | 两 | 分组只读观测（详细状态 / 关节故障 / 板卡故障；EC 无板卡故障组） | `ObservationGroup`、超时 ms | `ObservationResult`（失败看 `error`，不抛） |
| `read_control_state` | 两 | 只读回读模式字节与七路使能位（EC 只有模式字节） | 超时 ms | `ControlStateResult`（`status` 可能是 `partial`） |
| `format_version` | — | 版本号文本 `xx.xx.xx.xx`（`dexhand.format_version(value, encoding)`，不在 `hand` 对象上） | 版本值、`VersionEncoding` | `str`；任一段越界返回空串，不抛异常 |

`hand.close()` 不计入上表：用于断开和手的连接，不调用也可以在对象销毁时自动断开；断开后对象不能再使用。

**灵巧手相机 `dexhand.Camera`（5 个，独立链路，不需要先打开手）**

| 接口 | 作用 | 关键参数 | 返回 / 失败口径 |
|---|---|---|---|
| `enumerate` | 扫描本产品相机（VID `1bcf` + 设备名 `SPCA2650` 前缀） | 无 | `list[CameraInfo]`，空 = 没有本产品相机 |
| `open` | 打开并启动取流（协商 YUYV） | 设备节点、`CameraConfig` | 相机对象；失败抛 `CameraException` |
| `info` | 节点 / 设备名 / VID:PID | 无 | `CameraInfo` |
| `config` | 实际生效的宽高 / 缓冲数（`fps` 仅回显请求值） | 无 | `CameraConfig` |
| `read_frame` | 拉取一帧原始 YUYV | 超时 ms | `Frame` / `None`（无可用帧）；掉线 / 流中断抛 `CameraException` |

---

## 附录 A 接口详解

### A.1 灵巧手 `dexhand.DexterousHand`（18 个接口）

#### A.1.1 `open_canfd` —— 建立 CAN FD 连接

```
# 签名
open_canfd(interface, side=Side.RIGHT, config=None)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `interface` | `str` | SocketCAN 接口名，如 `"can0"` |
| `side` | `Side` | `LEFT` / `RIGHT`，决定控制哪只手，与接口名无关；默认 `RIGHT` |
| `config` | `HandConfig` | 标定、限位、看门狗，字段见下；省略（`None`）即用默认配置 |

`Side` 是 `IntEnum`，只有左、右两个值：

```
dexhand.Side.LEFT    # 0
dexhand.Side.RIGHT   # 1，open_canfd 的默认值

hand = dexhand.DexterousHand.open_canfd("can0", dexhand.Side.RIGHT)   # 省略 config 即用默认配置
```

`HandConfig` 是无参构造的普通对象，字段直接赋值：

```
cfg = dexhand.HandConfig()                         # 无参构造，默认值来自 C++ 默认配置

cfg.joint_polarity      = [1, 1, 1, 1, 1, 1, 1]  # 关节↔电机极性，只能取 ±1
cfg.joint_offset        = [0.0] * 7              # 标定偏置 rad
# joint_lower_limit / joint_upper_limit 默认就是 A.1.9 的限位表，一般不用动
cfg.watchdog_timeout_ms = 500                    # 默认 0（关闭）；> 0 才启用：无指令超过该时长自动失能
cfg.watchdog_tick_ms    = 50                     # 看门狗检查周期（超时为 0 时不建线程）

hand = dexhand.DexterousHand.open_canfd("can0", dexhand.Side.RIGHT, cfg)
```

**返回**：`DexterousHand`；建链时同步读取设备信息与 SN。

**失败**：抛 `HandException`，其 `error` 为 `Error` 成员：

| 错误码 | 触发条件 |
|---|---|
| `SOCKET` | CAN 接口不存在 / 未 up / 无权限 |
| `TIMEOUT` | 手未上电或不应答 |
| `BUS_ERROR` | 坏应答或链路被关闭 |
| `ENCODE` | 配置非法：极性非 ±1、限位非有限或下限 > 上限、看门狗超时 < 0（0 = 关闭）或检查周期 ≤ 0 |

`HandConfig` 的四个关节数组长度不是 7 时，Python 层直接抛 `TypeError`，不进 `ENCODE`。

**要点**：

- 默认值（极性全 1、偏置全 0）对应出厂线序，随包样例都用默认配置建链；只有更换电机、重装或发现某关节方向 / 零位不对时，才需要按实测值覆盖 `joint_polarity` / `joint_offset`。

**样例**：`实际路径/open_canfd_demo.py`

#### A.1.2 `detect_canfd` —— 探测总线上的手

```
# 签名
detect_canfd(interface)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `interface` | `str` | 同 `open_canfd` |

**返回**：`list[Side]`（成员见 A.1.1），在场的侧别，恒按「左 → 右」排列；空列表 = 两侧都无应答。

**失败**：抛 `HandException`，其 `error` 为 `Error.SOCKET`（接口打不开：无此网卡 / 无权限），消息带接口名。

**要点**：

- 静态方法，直接按 `dexhand.DexterousHand.detect_canfd("can0")` 调用。
- 只读探测：分别向左、右地址读设备信息与 SN，两条都成功才判定该侧在场；探测期间的任何异常都按「不在场」处理，不区分原因。
- 每只缺席的手约付 400 ms（单请求 200 ms + 重试一次）；两只都不在线约 800 ms。
- 探测到不等于可控制：拿到结果后仍需 `open_canfd(interface, side)` 建链。
- 双手同挂一条总线时两只都会列出，由调用方选择，本接口不做启发式挑选。

**样例**：`实际路径/detect_side_demo.py`

#### A.1.3 `open_ethercat` —— 建立 EtherCAT 连接

```
# 签名
open_ethercat(slave_position, side=Side.RIGHT, config=None)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `slave_position` | `int` | 该手在主站下的从站序号（0..65535）；单只手直连恒为 `0` |
| `side` | `Side` | `LEFT` / `RIGHT`；**只做交叉校验**，建链时与设备 SDO `2002:00` 比对，不符则拒绝 |
| `config` | `HandConfig` | 与 `open_canfd` 同一类，另有两个 EtherCAT 专有字段，见下；省略（`None`）即用默认配置 |

`HandConfig` 在 EtherCAT 侧多出的两个字段：

```
cfg = dexhand.HandConfig()
cfg.ec_master_index            = 0      # 主站号，对应 /dev/EtherCAT<N>，缺省 0
cfg.ec_convert_via_calibration = False  # 缺省 False：线上 PDO 就是关节坐标，直通
                                        # True 才用 2000/2001 把电机坐标换算成关节坐标
```

```
cfg = dexhand.HandConfig()
cfg.ec_master_index = 1
hand = dexhand.DexterousHand.open_ethercat(0, dexhand.Side.LEFT, cfg)   # 主站 1、从站位置 0、左手
```

**返回**：`DexterousHand`。建链时完成从站配置、读标定与设备身份（版本 / SN / 侧别）并缓存；**不激活总线**。

**失败**：抛 `HandException`，其 `error` 为 `Error` 成员：

| 错误码 | 触发条件 |
|---|---|
| `SOCKET` | 主站打不开：`/dev/EtherCAT<主站号>` 不存在（主站没起 / 主站号错）、无权限、已被别的进程占用；或从站建链失败，如从站位置下没有本产品从站 |
| `ENCODE` | 侧别与设备 SDO `2002:00` 不符（消息形如 `hand side mismatch: device reports left, requested right`）；或 `HandConfig` 字段非法 |
| `BUS_ERROR` | 读身份 / 标定 SDO 时收到坏应答 |
| `TIMEOUT` | 读身份 / 标定 SDO 无应答 |

**要点**：

- **懒激活**：本接口不启动周期收发；第一次控制类调用（`enable` / `disable` / `set_positions` / `clear_faults` / `upgrade_firmware`）才激活主站，那一次调用要按 ≥ 60 s 设超时（实测 4.5–13.8 s，内部最多 3 轮）。
- **同一主站的控制线程只有一个**：同一主站下多只手共享一个 master 实例，全部 `open` 完再开始控制；激活后再调 `open_ethercat` 会失败。
- 侧别不能省成「自动」：EtherCAT 侧别来自设备 SDO，省略 `side` 就按 `RIGHT` 处理，设备是左手时报 `ENCODE`。不确定时先用 A.1.4 探测。

**样例**：`实际路径/open_ethercat_demo.py`

#### A.1.4 `detect_ethercat` —— 探测主站上的手

```
# 签名
detect_ethercat(master_index=0)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `master_index` | `int` | 主站号，对应 `/dev/EtherCAT<N>`，缺省 `0` |

**返回**：`list[DetectedHand]`，按从站位置升序；`DetectedHand` 字段如下：

| 字段 | 类型 | 说明 |
|---|---|---|
| `position` | `int` | 从站位置，可直接传给 `open_ethercat` |
| `side` | `Side` | 取自设备 SDO `2002:00`（0 右 / 1 左） |
| `sn` | `list[int]`（24 个元素） | 序列号，`bytes(detected.sn)` 转字节 |

**失败**：抛 `HandException`：

| 错误码 | 触发条件 |
|---|---|
| `BUS_NOT_UP` | 主站链路没起来（`ethercat master` 里该主站 `Link: DOWN`），信息含 `EtherCAT link is down` |
| `SOCKET` | 主站申请不到：主站号不存在、被别的进程占用，或本进程已有 `open_ethercat` 句柄占着同一主站 |
| `BUS_ERROR` | 读主站状态、从站信息或身份 SDO 失败 |
| `ENCODE` | `master_index` 为负；或某从站 `2002:00` 不是 0/1 |

返回空列表不是错误：主站通、扫描表里没有本产品从站（未接线 / 未上电 / 别的厂商设备）。

**要点**：

- 静态方法，直接按 `dexhand.DexterousHand.detect_ethercat(0)` 调用。
- **只读**：只请求主站、读扫描表与 SDO，不注册从站、不激活、不使能；用完即释放主站。
- 主站刚上电时扫描表可能还在建，内部最多等 1 s。
- 主站是独占资源：本进程有 `open_ethercat` 句柄时再探测同一主站会抛 `SOCKET`；反过来，探测期间另一个进程要 `open` 该主站也会失败。

**样例**：`实际路径/detect_ethercat_demo.py`

#### A.1.5 `info` —— 设备标识

```
# 签名
info()
```

**参数**：无。

**返回**：`HandInfo`（open 时读取并缓存，无总线开销），字段如下：

| 字段 | 类型 | 说明 |
|---|---|---|
| `bootloader_version` | `int` | 引导版本 |
| `firmware_version` | `int` | 固件 APP 版本（不是协议栈版本） |
| `hardware_version` | `int` | 硬件版本（如 V30 → 30） |
| `firmware_crc32` | `int` | 固件 CRC32，升级核对用 |
| `sn` | `list[int]`（24 个元素） | 序列号，非 NUL 终止，`bytes(info.sn)` 转字节 |
| `side` | `Side` | 左/右手 |

**失败**：只在对象已 `close()` 后调用时抛 `HandException`；此时不带错误码（其 `error` 为 `None`）。

**要点**：

- 建链时读取并缓存，之后每次调用返回副本，不产生总线开销。三个版本字段是设备原始 `uint32`，显示成 `xx.xx.xx.xx` 文本用 `dexhand.format_version`（见 A.1.18）。

**样例**：`实际路径/info_demo.py`

#### A.1.6 `enable` —— 切模式 + 使能

```
# 签名
enable(mode)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `mode` | `ControlMode` | 目标控制模式（`POSITION` / `DAMPING`，含义见下） |

`ControlMode` 两个取值：

```
dexhand.ControlMode.POSITION   # 1，可用接口：set_positions
dexhand.ControlMode.DAMPING    # 3，无参数接口；set_positions 仅作保活（预留能力）

hand.enable(dexhand.ControlMode.POSITION)
```

**返回**：`bool`，`true` = 已使能（软件状态，不代表电机物理到位）；`false` = 失败，查 `last_error()`（常见 `FAULT_ACTIVE`、`TIMEOUT`、`BUS_ERROR`）。

**要点**：

- 幂等：已使能且同模式直接成功；跨模式自动「失能 → 切模式 → 使能」。
- 使能前主动刷新故障：存在故障返回 `FAULT_ACTIVE`，须先 `clear_faults()`。阻塞使能的只有板卡故障 bit0..3（主控过/欠压、固件版本不匹配、编码器未标定）；触觉掉线位不阻塞。
- 使能本身算一次喂狗；已使能时的幂等调用不续命。
- 阻尼模式为预留：阻尼系数由固件固定、不可调；该模式下位置目标被固件忽略，`set_positions` 只用于喂看门狗。EtherCAT 下未验证，一期只交付位置控制。
- **EtherCAT**：本进程第一次控制调用会顺带激活总线，`enable` 要阻塞 4.5–13.8 s（实测）才返回，调用方超时按 ≥ 60 s 设；失败信息常见 `response timeout (after retry)`，SDK 内部会重新请求主站、重新起链再等，最坏 3 轮。

**样例**：`实际路径/enable_demo.py`

#### A.1.7 `disable` —— 失能

```
# 签名
disable()
```

**参数**：无。

**返回**：`bool`，`true` = 已失能（未使能时幂等成功）；`false` = 通常应答超时或链路故障，查 `last_error()`。

**要点**：

- 对象析构时会自动尽力失能；失能会清除看门狗触发标志，看门狗触发后重新 `enable()` 同样会复位。

**样例**：`实际路径/disable_demo.py`

#### A.1.8 `wait_enabled` —— 等软件使能反馈

```
# 签名
wait_enabled(timeout_ms)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `timeout_ms` | `int` | 等待上限（毫秒） |

**返回**：`bool`，就绪 → `true`；超时 → `false` + `TIMEOUT`。

**要点**：

- 等的是「软件使能状态」，不代表电机物理到位。
- CAN FD：使能为同步确认，通常在 `enable()` 返回时已就绪，本接口基本立即返回 `true`。
- EtherCAT：使能位要等下一帧状态（10 ms 周期）才可见，本接口在这条总线上才真正起等待作用，给一两百毫秒足够。
- 主要用于需要统一轮询节奏、或使能由其他线程发起的场景。

**样例**：`实际路径/enable_demo.py`

#### A.1.9 `set_positions` —— 位置目标

```
# 签名
set_positions(position_joint)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `position_joint` | `list[float]`，7 个 | 关节坐标 rad，下标顺序与限位见下表 |

**关节编号与限位**（下标即传入数组的顺序；限位表左右手通用，极性 / 偏置只做电机换算、不改变关节坐标含义）：

| 下标 | 电机 | J 编号 | 关节命名 | 动作说明 | 下限 (rad) | 上限 (rad) |
|---|---|---|---|---|---|---|
| 0 | M1 | J1-1 | CMC 展收 | 拇指侧摆 | 0 | 0.741 |
| 1 | M2 | J1-2 | CMC 屈伸 | 拇根屈 | −0.174 | 0.785 |
| 2 | M3 | J1-3 | MCP 屈伸 | 拇中屈（拇指顶节联动） | 0 | 0.977 |
| 3 | M4 | J2-1 | MCP 侧摆 | 食指侧摆 | 0.035 | 0.6105 |
| 4 | M5 | J2-2 | MCP 屈伸 | 食根屈 | 0 | 1.40 |
| 5 | M6 | J2-3 | PIP 屈伸 | 食中屈 | 0 | 1.57 |
| 6 | M7 | J3-1 | MCP 屈伸 | 中根屈（中指中节联动） | 0 | 1.40 |

**返回**：`bool`，`true` = 已下发。`false` 时按 `last_error()` 区分：`OUT_OF_RANGE`（任一轴越出限位表，整帧未发送）、`ENCODE`（含非有限值）、`INVALID_STATE`（未使能）、`WATCHDOG`（看门狗已触发）、`BUS_ERROR`（总线发送失败）。

**要点**：

- `position_joint` 必须是 7 个元素（list / tuple 均可）；长度不对由 Python 层直接抛 `TypeError`，不返回 `false`。
- 任一轴越界即整帧拒绝、一帧不发；等于边界值合法。
- 被拒的调用不算有效指令、不喂看门狗：启用看门狗时，长时间只发越界值会在超时后自动失能，须重新 `enable()`。
- 下发是单向帧，读到执行值前要留一拍（20 ms 级）。

**样例**：`实际路径/set_positions_demo.py`

#### A.1.10 `clear_faults` —— 清故障并确认

```
# 签名
clear_faults()
```

**参数**：无。

**返回**：`bool`，`true` = 已清并确认；`false` = `FAULT_ACTIVE`（硬件性故障清不掉）、`TIMEOUT`（未取得确认）或总线错误。

**要点**：

- 下发后主动查双源状态（关节故障位 + 板卡故障 bit0..3）确认，最多 3 次、间隔 20 ms；触觉掉线位不参与判定。
- 可在失能态调用；推荐流程是先清故障再使能。
- 不喂看门狗。

**样例**：`实际路径/clear_faults_demo.py`

#### A.1.11 `state` —— 最近一次状态数据

```
# 签名
state()
```

**参数**：无。

**返回**：`HandState`（值拷贝，每次调用新副本），字段如下：

| 字段 | 类型 | 说明 |
|---|---|---|
| `enabled` | `bool` | 软件使能状态（≠ 电机物理到位） |
| `watchdog_tripped` | `bool` | 看门狗是否已触发 |
| `any_fault` | `bool` | 任一关节故障，或板卡故障 bit0..3 |
| `mode` | `ControlMode` | 当前模式 |
| `position_joint` | `list[float]`，7 个 | 关节坐标 rad |
| `position_motor` | `list[float]`，7 个 | 电机编码器角（标定还原，仅上报；不要当关节角用） |
| `velocity_rad_s` | `list[float]`，7 个 | 关节角速度 rad/s |
| `current_ma` | `list[int]`，7 个 | 电流 mA，分辨率 50 mA、量程约 ±6.35 A |
| `temperature_c` | `list[int]`，7 个 | 温度 ℃，上限 127 |
| `fault` | `list[int]`，7 个 | 各关节故障位，定义见下 |
| `board_fault` | `int` | 板卡故障码；EtherCAT 侧无此源，恒 0 |
| `bus_voltage_mv` | `int` | 手内部电压轨 mV，0 = 未知；EtherCAT 侧无此源，恒 0 |
| `received_at_ms` | `int` | 最近一次写缓存的 steady 毫秒，0 = 尚未收到；只能同进程比较新旧。缓存由多次更新拼成，各字段可能来自不同时刻 |
| `last_command_at_ms` | `int` | 最近一次有效控制指令（含 `enable()`）的 steady 毫秒，0 = 新连接后还没发过。它是看门狗续期与本快照的时钟锚点，不是新的测量时刻 |
| `snapshot_at_ms` | `int` | 本快照在 SDK 侧合并生成的 steady 毫秒（每次 `state()` 都取当前值），与各字段的实际来源时刻无关 |

`fault` 位定义（13 位有效）：

| bit | 含义 | bit | 含义 |
|---|---|---|---|
| 0 | MOS 过热 | 7 | 电机掉线 |
| 1 | 电机过热 | 8 | 关节编码器异常 |
| 2 | 相电流保护 | 9 | 电机编码器异常 |
| 3 | 硬件过流 | 10 | 指关节超限位 |
| 4 | 电机过压 | 11 | 电机缺相 |
| 5 | 电机欠压 | 12 | 主控过欠压 |
| 6 | 驱动芯片故障 | 13..15 | 保留 |

`board_fault` 位定义：`0` 主控过压、`1` 主控欠压、`2` 主控固件版本不匹配、`3` 编码器未标定、`4..8` 触觉传感器 1..5 掉线。

bit0..3 阻塞使能；bit4..8 是触觉链路状态，未装触觉的整机会长期置位、复位也不消失，不阻塞运行。

**失败**：只在对象已 `close()` 后调用时抛 `HandException`，此时不带错误码（其 `error` 为 `None`）；读取缓存本身不访问总线。

**要点**：

- 只读缓存，不主动查总线：测量字段来自传输层最近一次收到的遥测，`enabled` / `mode` / `watchdog_tripped` 来自 SDK 自己的软件状态，两部分在调用时合成一份快照，**不代表「此刻」的物理状态**。**CAN FD**：固件没有主动上报，缓存只在四处更新：每条 `set_positions` 的应答（约 1 ms 后回一帧全量状态）、`enable()` 前的故障刷新、`clear_faults()` 的观察确认、`refresh_observations` 成功的那一组（见 A.1.16）；**不发控制指令时 `state()` 会停在最后一次**，数据可能已过时数秒以上。**EtherCAT**：周期线程每 10 ms 收一帧 TxPDO，不发指令也在持续更新，滞后上限约一个周期。
- 判断新鲜度看时间戳，三个都是 steady 毫秒，只能在同一进程内比较：`received_at_ms` 是遥测帧到达主机的时刻（0 = 还没收到过，测量字段此时无意义），`snapshot_at_ms` 是本次 `state()` 合成的时刻；两者差值就是这份数据的滞后量。`last_command_at_ms` 只是看门狗续期的锚点，不随遥测推进，不能用来判断数据新旧。
- 要「此刻」的实测值：**CAN FD** 上调用 `refresh_observations(group, timeout_ms)`（A.1.16）主动查一组，成功即写回本缓存；**EtherCAT** 上无法主动查询，等下一帧 TxPDO 即可（10 ms 周期）。注意刷新只读接口不续期看门狗，控制循环里仍要按周期发目标。
- `bus_voltage_mv` 是**手内部约 24 V 电压轨**，不是外部供电：外部从 24 V 提到 32 V，该值只从约 23.5 V 变到约 24.0 V。判断「电机不出力」不能用它看外部电源是否够。
- `bus_voltage_mv` 只在内部状态刷新（`enable()` 前刷新、`clear_faults()` 确认）时更新，纯控制流里会停在 `enable()` 时刻的值；EtherCAT 侧恒 0，没有这一路信息。

**样例**：`实际路径/state_demo.py`

#### A.1.12 `set_state_callback` —— 状态回调

```
# 签名
set_state_callback(callback)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `callback` | 可调用对象 / `None` | 状态回调；`None` 表示注销 |

回调在注册时确定签名，入参是值拷贝：

```
def on_state(state: dexhand.HandState) -> None:   # 每收到一帧状态数据调用一次，可安全保存
    print(state.enabled, state.position_joint[0])

hand.set_state_callback(on_state)      # 传 None 注销
```

**返回**：无。

**失败**：本接口不抛 `HandException`。`callback` 不是可调用对象时，注册当场不报错，要等状态数据到达、回调被触发时才抛 `TypeError`；注册前先确认对象未 `close()`。

**要点**：

- 触发时机：每收到一帧状态数据（CAN FD 约每条控制指令一次，含 `enable()` / `clear_faults()` 的刷新；EtherCAT 为每 10 ms 一帧）；也可能在请求调用线程内同步触发。
- 回调内只做拷贝 / 入队：禁止阻塞、IO 与再入本 SDK（会让在途请求超时）。
- 不要在回调里调用 `refresh_observations` / `read_control_state`：它们要等应答，会阻塞到超时，并让这类查询之后报 `BUS_ERROR`。
- 对象销毁前必须注销。
- 回调频率：CAN FD 跟指令节奏一致、与 `state()` 一样不会自行增长；**EtherCAT 固定约 100 Hz、与是否发指令无关**。UI 侧都按需降频。

**样例**：`实际路径/state_callback_demo.py`

#### A.1.13 `last_error` —— 最近错误

```
# 签名
last_error()
```

**参数**：无。

**返回**：`Error`，最近一次控制类调用（以及 `upgrade_firmware`）的错误码，成功即清零；查询类调用不改动。

| 错误码 | 含义 | 典型触发 |
|---|---|---|
| `OK` | 成功 | — |
| `NOT_OPEN` | 未建立连接 | 对象内部连接已关闭 |
| `INVALID_STATE` | 前置状态不满足 | 未使能、模式与接口不符、升级进行中 |
| `WATCHDOG` | 看门狗已触发 | 停发超时，须重新 `enable()` |
| `FAULT_ACTIVE` | 存在未清故障 | 使能被拒、清故障后故障仍在 |
| `ENCODE` | 参数非法 | 非有限值、极性非 ±1、限位配置不合法 |
| `OUT_OF_RANGE` | 位置目标越出限位表 | 任一轴超出上下限，整帧未发出 |
| `TIMEOUT` | 应答超时 | 传输层已自动重试一次 |
| `NOT_SUPPORTED` | 当前连接不支持该能力 | 如在不能升级的连接上调 `upgrade_firmware` |
| `SOCKET` | 总线系统调用失败 | CAN 接口不存在 / 未 up、权限不足；EtherCAT 主站节点打不开 / 被占用 |
| `BUS_ERROR` | 其他传输失败 | 坏应答、连接已关闭 |
| `BUS_NOT_UP` | 总线链路未就绪 | EtherCAT 链路 DOWN（建链前可用 `detect_ethercat` 预检） |

**要点**：

- 用 `str(Error.X)` 取英文可读文本，不要做字符串匹配。

**样例**：`实际路径/last_error_demo.py`

#### A.1.14 `inspect_firmware_image` —— 本地校验升级包

```
# 签名
inspect_firmware_image(image)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `image` | `bytes` | 升级包完整内容；标准 FPK 与紧凑 OTA 都接受，按长度自动判定 |

**返回**：`FirmwareImageInfo`，字段如下：

| 字段 | 类型 | 说明 |
|---|---|---|
| `firmware_version` | `int` | 包头记录的固件版本，升级后 `info().firmware_version` 的核对基准 |
| `crc32` | `int` | 包体 CRC32，升级后 `info().firmware_crc32` 的核对基准 |
| `payload_size` | `int` | 实际下发的字节数 |
| `project` | `str` | 包头工程标识，须为本型号 |
| `layout` | `FirmwareLayout` | `FPK` / `COMPACT_OTA` |

**失败**：抛 `HandException`，码恒为 `ENCODE`，消息点名具体项（长度不足、标识 / 魔数不符、包头 CRC 不符、总长不符、工程标识不是本型号、包体 MD5 不符）。

**要点**：

- 静态方法，不建连接、不发帧，可在没有设备和 CAN 接口的机器上跑（产线 / CI 预检）；`upgrade_firmware` 内部复用同一份校验，本接口失败则升级一帧都不会发；只解析不修改传入的字节。

**样例**：`实际路径/firmware_upgrade_demo.py`

#### A.1.15 `upgrade_firmware` —— 固件升级

```
# 签名
upgrade_firmware(image, options=None)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `image` | `bytes` | 升级包完整内容（同上），校验不过则一帧不发 |
| `options` | `UpgradeOptions` | 超时、进度回调与校验开关；省略（`None`）即用默认选项 |

`UpgradeOptions` 是无参构造的普通对象，字段直接赋值：

```
opts = dexhand.UpgradeOptions()                 # 无参构造，默认值来自 C++ 默认配置

opts.on_progress             = None           # 进度回调 fn(progress)，在调用线程同步触发；progress 含 stage / bytes_done / bytes_total
opts.request_timeout_ms      = 5000           # 单条升级指令超时 ms（含擦除等待）
opts.reboot_timeout_ms       = 60000          # 结束指令后等版本 / CRC 核对的总时长 ms
opts.verify_after_reboot     = True           # 关掉则结束指令得到有效应答即返回，不再核对
opts.allow_hardware_mismatch = False          # 包与设备型号 / 工程不符时是否照升

result = hand.upgrade_firmware(image, opts)
```

**返回**：`UpgradeResult`，含 `status`（见下表）与 `device_status_code`（设备原始状态码，仅 `REJECTED` / `BUSY` 时有诊断意义）。

| `status` | 含义 | 建议动作 |
|---|---|---|
| `OK` | 重启后读回版本与 CRC32 与包头一致 | 重新 `enable()` 恢复控制 |
| `INVALID_IMAGE` | 本地校验拒绝，未发任何帧 | 换包重试 |
| `HARDWARE_MISMATCH` | 包与设备型号 / 工程不符，未开始擦除 | 取对应机型的包 |
| `NOT_SUPPORTED` | 该连接不支持升级，或从站拒绝 FoE（邮箱协议错误） | 确认从站固件支持 FoE；EtherCAT 下别用 alias 寻址 |
| `BUSY` | 正在升级中，或升级前失能失败 | 等前一次结束 / 先处理控制态 |
| `REJECTED` | 设备返回非 0 状态码 | 按 `device_status_code` 处理 |
| `TRANSFER_FAILED` | 传输中断、超时或应答不符；设备停在下载态 | 可直接重调（重复升级安全） |
| `UNVERIFIED` | 结束未确认，或重启后未能在超时内核对通过 | **切勿自动重试**；先重连读 `info()` 核对 |

`device_status_code` 的常见值：

| `device_status_code` | 含义 |
|---|---|
| `0` | 成功 / 无拒绝 |
| `3` | 设备忙 |
| `4` | 包 CRC 错误 |
| `5` | Flash 写失败 |
| `6` | 长度不符 |
| `7` | 校验失败 |
| `8` | 超时 |

未列出的码照原值使用，不要做字符串匹配。

进度阶段（`on_progress` 的 `stage`，按发生顺序）：

| `stage` | 触发时机 |
|---|---|
| `VALIDATING` | 本地校验通过、开始读设备标识前（`bytes_done` 恒为 0） |
| `ERASING` | 开始升级指令发出前，设备尚未确认 |
| `WRITING` | 包头下发完成（擦除等待结束）后置 0，此后每片包体确认一次 |
| `VERIFYING` | 结束指令（校验并请求重启）发出前 |
| `WAITING_REBOOT` | 结束指令应答成功，开始轮询版本与 CRC32 |

**失败**：只在对象已 `close()` 后调用时抛 `HandException`，其 `error` 为 `Error.NOT_OPEN`；升级本身的失败都在返回的 `status` 里。

**要点**：

- 阻塞调用（分钟级，与包大小成正比）；阻塞期间释放 GIL。
- 升级前自动失能；升级期间 `enable` / `set_positions` / `clear_faults` 立即返回 `false` + `INVALID_STATE`，不排队（`disable` / `wait_enabled` 不受限）；结束后**不会自动使能**。
- 同一对象同时只允许一次升级，重入立即返回 `BUSY`。
- 包体分片下发、逐片确认，超时自动重发；开始与结束两条指令不重发。
- 开始前读设备标识与包头比对（厂商号 / 产品号 / 板号 / 硬件版本）；不一致且未显式允许返回 `HARDWARE_MISMATCH`。
- `OK` 以「重启后版本 + CRC32 两项同时一致」为准；成功后刷新 `info()`，无需重连。
- **EtherCAT**：只接受标准 FPK（紧凑 OTA 是 CAN FD 的分片流程，传上去返回 `INVALID_IMAGE`）；整包一次下写，`on_progress` 只在阶段切换时推进、`bytes_done` 只有 `0` 与总量两个值。写入前 SDK 停掉周期收发、让从站退回 PREOP，同总线的另一只手在升级期间停控；写完后重新起链（实测从站重启到回 OP 约 13.5 s）。`reboot_timeout_ms`（默认 `60000`）同时管起链与版本核对，已覆盖上面这段起链时间，一般不用调。需要 `/dev/EtherCAT<主站号>` 的写权限。
- EtherCAT 读回的固件版本是 BCD 打包（如 `0x26100301`），与 FPK 头里的十进制版本（如 `0x1A0A0301`）写法不同；核验时两种形式都接受，不用改包。要显示成文本，分别配 `VersionEncoding.BCD_PACKED` / `DECIMAL_BYTE` 调 `dexhand.format_version`（见 A.1.18）。
- EtherCAT 升级时 stderr 可能出现 `Failed to execute SDO upload`：这是首轮身份 SDO 超时、重试后已成功，按返回的 `status` 与刷后 `info()` 判断，不要按这条报错下结论。

**样例**：`实际路径/firmware_upgrade_demo.py`

#### A.1.16 `refresh_observations` —— 分组只读观测

```
# 签名
refresh_observations(group, timeout_ms)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `group` | `ObservationGroup` | 查哪一组；三组各自一次查询，不合并。只认 `0` / `1` / `2`，其余整数抛 `ValueError`，浮点会被截断成整数 |
| `timeout_ms` | `int` | 这次查询的总等待预算 ms（含超时后的一次重试），必须为正整数 |

`ObservationGroup` 三个取值：

```
group = dexhand.ObservationGroup.DETAILED        # 位置 / 速度 / 电流 / 温度，各 7 个值
group = dexhand.ObservationGroup.JOINT_FAULTS    # 7 个整数，每个是一个关节的 16 位故障掩码
group = dexhand.ObservationGroup.BOARD_FAULTS    # 单个整数：板卡故障码
```

**返回**：`ObservationResult`，字段如下：

| 字段 | 类型 | 说明 |
|---|---|---|
| `group` | `ObservationGroup` | 本次查询的分组（回显入参） |
| `status` | `str` | `"ok"` / `"failed"` |
| `error` | `Error` | `OK` 表示这次查询成功，其余为具体错误码 |
| `started_at_ms` | `int` | 发起查询的 steady 毫秒 |
| `completed_at_ms` | `int` | 查询结束（成功或失败）的 steady 毫秒 |
| `received_at_ms` | `int` / `None` | 应答帧的接收时刻（steady 毫秒）；失败为 `None` |
| `source_seq` | `int` / `None` | 本连接内已解出帧的计数；失败为 `None` |
| `value` | `dict` / `None` | 按分组给出，见下表；失败为 `None` |

`value` 按 `group` 取值：

| `group` | `value` 内容 |
|---|---|
| `DETAILED` | `position_rad` / `velocity_rad_s` / `current_ma` / `temperature_c`，各 7 个值（rad、rad/s、mA、℃） |
| `JOINT_FAULTS` | `fault`：7 个整数，每个是该关节的 16 位故障掩码（位定义见 A.1.11） |
| `BOARD_FAULTS` | `board_fault`：板卡故障位掩码（位定义见 A.1.11） |

**失败**：查询失败不抛异常，码在结果的 `error` 里（此时 `value` / `received_at_ms` / `source_seq` 都是 `None`）；只在对象已 `close()` 后调用时抛 `HandException`，其 `error` 为 `Error.NOT_OPEN`。

**要点**：

- `timeout_ms` 为 `0` 或负数时不建帧，直接返回 `error` 为 `ENCODE` 的结果；预算按整次查询算，含超时后的一次重试，不按每项重新计时。
- 失败项不取旧缓存补齐：`state()` 的缓存只在本次查询成功时更新，不会被失败结果覆盖。
- 成功时把这一组写进 `state()` 的缓存，但**不触发** `set_state_callback` 注册的回调。`state().received_at_ms` 会被改成这次应答的时刻，其它字段可能还是更早的值；缓存是多次更新的合并结果，判断某组的新鲜度用本次结果的 `received_at_ms`。
- `received_at_ms` 是主机收到应答的 steady 毫秒，`source_seq` 是本连接内已解出帧的计数；两者都不是固件采样时刻或请求 ID，静止的手每次新应答仍会推进序号。
- 不改 `last_error()`，也不给看门狗续期：启用看门狗时，已使能的手长时间只读会被超时失能，控制循环里要照常按周期发目标。
- 某一类查询超时后，该连接上这一组的因果歧义就无法自动消除，分两步表现：从站仍静默时继续报 `TIMEOUT`；一旦从站恢复并送回匹配帧，该组**从此恒返回 `BUS_ERROR`**。
- 受影响范围只有超时的那一组：`BOARD_FAULTS` 走另一套命令、`JOINT_FAULTS` 的键也不同，都不受影响。
- 出现上述现象时应保留「未知」并重连恢复，不要拿缓存当结果。
- 升级期间调用返回 `error` 为 `INVALID_STATE` 的结果，不发帧。这类「不可用」结果（含下面的 EtherCAT 分支）的 `started_at_ms` / `completed_at_ms` 都是 `0`。
- **EtherCAT**：`DETAILED` / `JOINT_FAULTS` 可用，等待本次查询之后到达的下一帧 TxPDO（10 ms 周期，通常很快），超时返回 `TIMEOUT`、总线没激活返回 `BUS_NOT_UP`；`BOARD_FAULTS` 在 EtherCAT 侧没有数据源，固定返回 `NOT_SUPPORTED`。EtherCAT 的 `source_seq` 恒为 0（周期反馈没有请求序号）。

**样例**：`实际路径/refresh_observations_demo.py`

#### A.1.17 `read_control_state` —— 只读回读模式与使能位

```
# 签名
read_control_state(timeout_ms)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `timeout_ms` | `int` | 使能位与模式两次查询共用的等待预算 ms，必须为正整数 |

**返回**：`ControlStateResult`，字段如下：

| 字段 | 类型 | 说明 |
|---|---|---|
| `status` | `str` | `"ok"`（两项都成功）/ `"partial"`（一项成功）/ `"failed"`（都失败） |
| `started_at_ms` | `int` | 发起查询的 steady 毫秒 |
| `completed_at_ms` | `int` | 结束的 steady 毫秒 |
| `mode` | `dict` | 模式字节单项结果，字段见下表 |
| `enable_bits` | `dict` | 七路使能位单项结果，字段同上 |

`mode` 与 `enable_bits` 的键相同：

| 键 | 类型 | 说明 |
|---|---|---|
| `status` | `str` | `"ok"` / `"failed"` |
| `error` | `Error` | 该项的错误码 |
| `value` | 见下 | `mode` 为模式原始字节（`int`），`enable_bits` 为 7 个 `0` / `1`；失败为 `None` |
| `received_at_ms` | `int` / `None` | 该项应答的接收时刻（steady 毫秒）；失败为 `None` |
| `source_seq` | `int` / `None` | 该项应答到达时的接收帧计数；失败为 `None` |

**失败**：两项查询失败都不抛异常，各自带 `error` 且不取缓存补齐；只在对象已 `close()` 后调用时抛 `HandException`，其 `error` 为 `Error.NOT_OPEN`。

**要点**：

- 两项顺序固定：先查使能位、后查模式，共用同一份 `timeout_ms` 预算。第一项耗掉大部分预算时第二项可能直接 `TIMEOUT`，所以整条结果的 `status` 可能是 `partial`：**逐项看各自的 `status`**，不要只看外层。
- `timeout_ms` 为 `0` 或负数时两项都置 `ENCODE`，不发帧。
- 全零 `enable_bits` 可以确认失能；全 1 且 `mode` 为 `1` 才构成位置控制的实际状态。这仍不代表已经建立保持或到位，物理位置要看 A.1.11 的角度或 A.1.16 的实测值。部分使能按原样保留七路值，不合并成整手 `false`。
- 模式保留原始字节：`0` 表示尚未设置，其他值照原值返回。**未知模式不代表位置模式**，不要按「猜一个」处理。
- 只读：升级期间两项都返回 `INVALID_STATE`，这类「不可用」结果（含下面的 EtherCAT 分支）的 `started_at_ms` / `completed_at_ms` 都是 `0`；也不更新 `state()` 的 `enabled` / `mode`：那是 SDK 的软件视图，本接口给的是设备侧事实，两者可能不一致（另一进程使能、或固件自行失能）。
- **EtherCAT**：只有模式可读（等下一帧 TxPDO），**七路使能位固定返回 `NOT_SUPPORTED`、`value` 为 `None`**：EtherCAT 的 TxPDO 只有一个整手使能布尔量，SDK 不会把它均分到七路。所以要判断 EtherCAT 手是否使能，看 `state().enabled`，不要用本接口。

**样例**：`实际路径/read_control_state_demo.py`

#### A.1.18 `format_version` —— 版本号文本

```
# 签名
format_version(value, encoding=VersionEncoding.DECIMAL_BYTE)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `value` | `int` | 设备原始版本号，如 `hand.info().firmware_version` |
| `encoding` | `VersionEncoding` | 按打开的总线给：CAN FD → `VersionEncoding.DECIMAL_BYTE`，EtherCAT → `VersionEncoding.BCD_PACKED`；省略即按 `DECIMAL_BYTE` 处理；**两总线的 `hardware_version` 都按 `DECIMAL_BYTE`** |

**返回**：`str`，形如 `xx.xx.xx.xx`，每段两位十进制、不带前缀，如 `0x1A0B0500` → `'26.11.05.00'`。

**失败**：越界不抛异常（返回空串）；参数类型不对时由绑定层报 `TypeError`。

**要点**：

- 直接按 `dexhand.format_version(value, encoding)` 调用；只做显示格式化，不连设备、不读缓存，也不改变 `info()` / `inspect_firmware_image` 返回的原始数值。
- 任一段越界（十进制字节 > 99，BCD 半字节 > 9）时返回空串，不抛异常；调用方按需退回十六进制显示。
- 两总线编码不同，同一固件的 CAN FD 值与 EtherCAT 值不能直接比较：各自配上对应的 `encoding` 才能得到同一段文本。
- `info_demo.py` 对 bootloader / firmware / hardware 同时打印原始十六进制与文本两列。

**样例**：`实际路径/info_demo.py`

### A.2 灵巧手相机 `dexhand.Camera`（5 个接口）

相机与手**完全独立**：两者不共享生命周期，不需要先打开手，也不建立手的总线连接。一只手上 2 路 USB 相机，各自一根 Type-C 线接入主机，免驱（标准 UVC），由内核暴露成 `/dev/videoN` 采集节点；此外还会生成一个 metadata 节点，`enumerate()` 不列出。`enumerate()` 只列本产品相机（VID `1bcf` + 设备名 `SPCA2650`），PC 自带摄像头等其他 UVC 节点不列出；`open()` 不做这层过滤，已知节点时可直接打开。SDK 只交**原始 YUYV 像素**，不解码、不转 RGB，转换与编码由上层完成。

#### A.2.1 `enumerate` —— 扫描本产品相机

```
# 签名
enumerate()
```

**参数**：无。

**返回**：`list[CameraInfo]`，按设备节点号升序；空列表 = 没有本产品相机（没插，或插了但节点不匹配本产品判据）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `device` | `str` | 设备节点，如 `/dev/video0` |
| `name` | `str` | 驱动上报的设备名（V4L2 `card`），本产品为 `SPCA2650 …` |
| `vid` | `int` | USB Vendor ID，本产品为 `0x1bcf` |
| `pid` | `int` | USB Product ID；随模组 SKU / 批次变，只作展示 |

**要点**：

- 静态方法，直接按 `dexhand.Camera.enumerate()` 调用。
- 扫描 `/dev/video0..63`，按 VID + 设备名只返回**本产品相机**；PC 自带摄像头等其他 UVC 节点、metadata 节点都不列出。
- 判据是 `vid == 0x1bcf` 且设备名以 `SPCA2650` 开头：设备名由模组固件给出、同型号一致，模组换 SKU（`pid` 变了）也照样认得。
- 没插相机返回空列表、**不抛异常**；节点被其他进程独占时同样跳过。排查时先用 `ls /dev/video*` / `v4l2-ctl --list-devices` 确认节点与设备名。
- `pid` 只用于展示，不要拿它判断型号。UVC 序列号不唯一（同型号常见 `01.00.00`），多路相机的归属按设备节点 / USB 端口路径判断，不要用序列号。
- 枚举只读：不打开取流、不占用节点。

**样例**：`实际路径/camera_demo.py`

#### A.2.2 `open` —— 打开并启动取流

```
# 签名
open(device, config=None)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `device` | `str` | 设备节点，取自 `enumerate()` |
| `config` | `CameraConfig` | 采集参数；省略（`None`）即用默认参数 |

`CameraConfig` 是无参构造的普通对象，字段直接赋值：

```
cfg = dexhand.CameraConfig()   # 无参构造，默认 640×480 / 30 fps / 4 个缓冲

cfg.width        = 640       # 请求宽度（像素），须为正且 ≤ 8192
cfg.height       = 480       # 请求高度（像素），同上
cfg.fps          = 30        # 请求帧率，1..240；只透传，实际帧率由设备档位决定
cfg.buffer_count = 4         # mmap 缓冲数，2..8

camera = dexhand.Camera.open("/dev/video0", cfg)
```

**返回**：`Camera`；打开即完成协商并启动取流。

**失败**：抛 `CameraException`，`error` 取值为：`NOT_FOUND`（节点不存在 / 被独占 / 无权限）、`UNSUPPORTED`（不是采集节点，或不支持 YUYV / 流式采集，消息里带驱动实际支持的格式，常见是只有 MJPG）、`INVALID_ARGUMENT`（宽高、帧率、缓冲数越界）、`IO`（申请缓冲 / mmap / 启动取流失败）。

**要点**：

- 固定协商 **YUYV**：宽高不支持时就近取整，实际值可能和请求不同，但不报错。
- `fps` 只在打开时按请求值下发一次，驱动可能忽略或调整，既不是保证也不是上限，同样不报错；`config()` 回显的 `fps` 也是请求值，不能当实际帧率，`width` / `height` / `buffer_count` 才是读回真值。实测 640×480 YUYV 约 20 fps（长窗约 19.7），请求 5 / 15 / 60 时短窗都落在 13.9–18.4。
- 一个设备节点只能被一个进程独占；`close()` 主动停流、解映射并关闭，不调用也会在析构时执行。

**样例**：`实际路径/camera_demo.py`

#### A.2.3 `info` —— 设备标识

```
# 签名
info()
```

**参数**：无。

**返回**：`CameraInfo`（字段同 A.2.1；打开时读取并缓存，无 USB 开销，每次调用返回副本）。

**失败**：只在相机已 `close()` 后调用时抛 `CameraException`；缓存读取不访问设备。

**要点**：

- `device` 是打开时用的节点，`name` 是驱动上报的设备名。判断型号看 `vid` 和设备名（`SPCA2650`），`pid` 只作展示。要知道机器上插了哪几路本产品相机，用 `enumerate()`，不要靠 `info()`。`open()` 不做本产品过滤，已知节点时可以直接打开枚举结果之外的节点。

**样例**：`实际路径/camera_demo.py`

#### A.2.4 `config` —— 采集参数读回

```
# 签名
config()
```

**参数**：无。

**返回**：`CameraConfig`（字段同 A.2.2）；`width` / `height` / `buffer_count` 是协商后的真值，`fps` 仅回显请求值。

**失败**：只在相机已 `close()` 后调用时抛 `CameraException`；缓存读取不访问设备。

**要点**：

- 一次 `open` 期间参数不变；换档位只能重新 `open`。
- 解析像素时按 `Frame.stride` 跳行、按 `Frame.size` 取有效字节。`stride` 固定为 `width * 2`（YUYV 每像素 2 字节），没有行尾 padding；`size` 取驱动给的 `bytesused`，通常等于 `stride * height`。

**样例**：`实际路径/camera_demo.py`

#### A.2.5 `read_frame` —— 拉取一帧

```
# 签名
read_frame(timeout_ms=1000)
```

**参数**：

| 名称 | 类型 | 说明 |
|---|---|---|
| `timeout_ms` | `int` | 最长阻塞时间，默认 1000 |

**返回**：`Frame` / `None`，取到帧时为 `Frame`，这段时间没有可用帧时为 `None`。

`Frame` 字段如下：

| 字段 | 类型 | 说明 |
|---|---|---|
| `data` | `bytes` | 原始像素，**未解码** |
| `size` | `int` | 有效字节数，通常 = `stride * height` |
| `width` / `height` | `int` | 帧尺寸，等于 `config()` 的值 |
| `stride` | `int` | 每行字节数，固定 = `width * 2`，无行尾 padding |
| `timestamp_us` | `int` | 设备时间戳 µs；0 = 设备未提供；与状态数据不同源 |

格式固定为 **YUYV**（YUV 4:2:2 打包，每像素 2 字节）：每 4 字节 = `Y0 U Y1 V`，两个像素共用一组 `U` / `V`。

**失败**：抛 `CameraException`，其 `error` 为 `IO`（取流失败：中途拔出、断电、流中断、异常缓冲）。`timeout_ms` 为负按 0 处理（立即返回 `None`）。

**要点**：

- `data` 是副本，可长期持有（640×480 每帧约 600 KB）。
- 返回「无帧」只表示这段时间没有可用帧（超时，或该帧被驱动标记损坏并丢弃），不区分原因，可直接再调。
- 阻塞至多 `timeout_ms`，内部无线程、无回调；等待期间释放 GIL。
- 相机掉线不体现在帧内容里，靠下一次调用抛 `IO` 发现，之后需重新 `open`。
- 相机不参与手的看门狗：不取帧不会导致手失能，反之亦然。

**样例**：`实际路径/camera_demo.py`（取帧）、`实际路径/camera_snapshot_demo.py`（存图）、`实际路径/camera_record_demo.py`（录像）

---

## 附录 B 运行时库 `libethercat.so.1` 的安装

库由 IgH 主站源码编译，**装库不等于启用主站**：只用 CAN FD 的机器把库装好、让 `import dexhand` 通过就够了（§1.2 第 4 步自检）。这类机器也不用装内核模块：第 4 步只跑 `make -j"$(nproc)"`，第 5 步只跑 `sudo make install` 与 `sudo ldconfig`，`make modules`、`modules_install`、`depmod` 和第 6 步第二行都可跳过。

缺库时报 `libethercat.so.1: cannot open shared object file`，按三种情况处理：

1. `ldconfig -p | grep libethercat` **有输出**：库已在默认搜索路径里；import 仍报错属别的问题，不在本节范围，也不必再调 `LD_LIBRARY_PATH`。
2. **无输出**：用 `find / -xdev -name 'libethercat.so*'` 找到 `libethercat.so.1` 所在目录，`export LD_LIBRARY_PATH=<该目录>`（不必反推安装前缀）；该变量不持久，每个新 shell 都要重设。找不到就按第 3 种情况安装。
3. 机器上没有这份库：按下面第 0–6 步安装。

安装前提：

- 在**宿主机**上执行并能连外网；容器里没有内核构建环境，编不出内核模块。
- 内核头能装（`apt` 能取到 `linux-headers-$(uname -r)`），`gcc` 主版本与内核构建所用的一致（一般 apt 默认的 gcc 就够）。
- SecureBoot 开启时自编内核模块会被拒绝加载，需先签名或关闭。
- 本文只验证 IgH **1.6.13**（发行版本号，也是源码仓 git tag）；换版本时改第 2 步 `git checkout` 的参数。

```bash
# 0) 确认缺库：这条有输出就说明已经装过，本节不用做
ldconfig -p | grep libethercat

# 1) 刷新软件源索引
sudo apt update
# 装编译器、make 与内核头（apt 默认的 gcc 通常与内核匹配；模块加载失败时再核对 gcc 主版本）
sudo apt install -y build-essential autoconf automake libtool pkg-config git linux-headers-$(uname -r)

# 2) 取源码到 ~/ethercat（目录里已有源码时改用 git -C ~/ethercat fetch --tags）
git clone https://gitlab.com/etherlab.org/ethercat ~/ethercat
# 进入源码目录
cd ~/ethercat
# 检出 1.6.13（版本号即 git tag）
git checkout 1.6.13

# 3) 生成 configure 脚本
./bootstrap
# 配置：--enable-generic 用通用网卡驱动、不绑网卡型号，--with-linux-dir 指当前内核的内核头目录
./configure --with-linux-dir="/lib/modules/$(uname -r)/build" --enable-generic

# 4) 编用户态库与工具（-j 按 CPU 核数并行）
make -j"$(nproc)"
# 编内核模块：不随默认 make 编出，必须单独再跑一次
make -j"$(nproc)" modules

# 5) 安装到 /usr/local 与 /lib/modules（要 sudo）
sudo make modules_install install
# 刷新内核模块依赖
sudo depmod
# 刷新动态库缓存，让新装的 libethercat.so.1 进入默认搜索路径
sudo ldconfig

# 6) 验证：两行都应列出文件
ls -l /usr/local/lib/libethercat*
ls -l "/lib/modules/$(uname -r)/ethercat/"
```

1.6.13 装出来的是 `libethercat.so.1.2.0`，`libethercat.so.1` 是指向它的软链；看到 `1.2.0` 不是装错版本。
