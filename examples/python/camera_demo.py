#!/usr/bin/env python3
# USB 相机（UVC 免驱）取图示例：枚举 → 打开 → 连续取帧 → 统计帧率 → 可选落盘灰度图。
# 用法：PYTHONPATH=build/python python3 examples/python/camera_demo.py [设备节点]
#                                    [帧数，默认 30] [--save out.pgm]
# 相机与灵巧手是两条独立链路：本示例不建立 CAN FD / EtherCAT 连接。
# 帧是 YUYV（每像素 2 字节）bytes；要转成图像可 np.frombuffer(frame.data, np.uint8)
# 再 reshape(height, stride) 取偶数列（Y 分量），或用 cv2.cvtColor(..., COLOR_YUV2BGR_YUYV)。
#
# 另：frame 数据从 SDK 内部缓冲拷成 bytes 后才交给 Python（生命周期与下一次取帧无关），
# 所以 640x480 每帧约 600 KB，高分辨率长时间循环时注意内存分配开销。
import sys
import time

import dexhand


def save_gray_pgm(path, frame):
    # PGM(P5) 只存 Y 分量：YUYV 里 Y 在每个像素对的首字节（偶数字节）。
    data = frame.data
    width = frame.width
    stride = frame.stride
    rows = bytearray()
    for y in range(frame.height):
        base = y * stride
        rows += data[base : base + width * 2 : 2]
    with open(path, "wb") as f:
        f.write(b"P5\n%d %d\n255\n" % (width, frame.height))
        f.write(bytes(rows))


def print_usage():
    print("USB 相机取图：枚举 → 打开 → 连续取帧 → 统计帧率（可选落盘灰度 PGM）")
    print(f"用法：{sys.argv[0]} [设备节点，缺省取枚举到的第一个] [帧数，默认 30] [--save out.pgm]")
    print("  --save <file>  把最后一帧的 Y 分量写成 PGM（8 bit 灰度）")
    print("  -h, --help     显示本说明并退出")


def main(argv):
    device = ""
    frames = 30
    save_path = ""
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            print_usage()
            return 0
        if arg == "--save":
            if i + 1 >= len(argv):
                print("[FAIL] --save 需要文件路径")
                return 1
            save_path = argv[i + 1]
            i += 2
            continue
        if arg.startswith("-"):
            print(f"[FAIL] 未知选项 {arg}（支持 --save <file>）")
            return 1
        if not device and arg.startswith("/dev/"):
            device = arg
        else:
            frames = int(arg)
        i += 1
    if frames <= 0:
        print("[FAIL] 帧数须为正整数")
        return 1

    devices = dexhand.Camera.enumerate()
    print(f"枚举到 {len(devices)} 路本产品相机：")
    for info in devices:
        print(f"  {info.device}  \"{info.name}\"  {info.vid:04x}:{info.pid:04x}")
    if not devices:
        print("[FAIL] 未识别到本产品相机（Type-C 没插？驱动未加载？如已插好，用 "
              "ls /dev/video* 或 v4l2-ctl --list-devices 确认卡名是不是 SPCA2650）")
        return 1
    if not device:
        device = devices[0].device

    try:
        camera = dexhand.Camera.open(device)
    except dexhand.CameraException as e:
        print(f"[FAIL] 打开 {device}：{e}")
        return 1

    cfg = camera.config()
    info = camera.info()
    print(f"[ OK ] 已打开 {info.device}（{info.name}），生效参数 {cfg.width}x{cfg.height} "
          f"YUYV，缓冲 {cfg.buffer_count}")

    got = 0
    last = None
    start = time.monotonic()
    for i in range(frames):
        try:
            frame = camera.read_frame(2000)
        except dexhand.CameraException as e:
            print(f"[FAIL] 取帧中断：{e}")
            return 1
        if frame is None:
            print(f"[WARN] 第 {i} 帧超时（相机无输出）")
            continue
        if i < 3:
            print(f"       帧 {i}：{frame.size} 字节，stride={frame.stride}，ts={frame.timestamp_us} us")
        last = frame
        got += 1
    elapsed = time.monotonic() - start
    if got == 0:
        print("[FAIL] 一帧都没取到")
        return 1
    print(f"[ OK ] 取到 {got}/{frames} 帧，用时 {elapsed:.2f} s，实测 {got / elapsed:.1f} fps")

    if save_path:
        save_gray_pgm(save_path, last)
        print(f"[ OK ] 最后一帧的灰度分量已写入 {save_path}（{last.width}x{last.height} PGM）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
