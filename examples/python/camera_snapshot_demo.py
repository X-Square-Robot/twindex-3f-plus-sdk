#!/usr/bin/env python3
# USB 相机（UVC）单帧抓拍示例：SDK 交付原始 YUYV，本示例负责转 RGB 并编码成 PNG / JPEG。
# 用法：PYTHONPATH=build/python python3 examples/python/camera_snapshot_demo.py [设备节点]
#                             [--png out.png] [--jpg out.jpg] [--quality 90] [--warmup 3]
#
# 分工口径：
#   - SDK 侧只有原始 YUYV（每像素 2 字节，色度两像素共用），不做任何像素转换、不带图像编码依赖；
#   - 转换与编码是"使用者"的事，本示例用 Pillow（pip install pillow）演示这一层怎么落。
#   - 相机与灵巧手是两条独立链路：本示例不建立 CAN FD / EtherCAT 连接。
import argparse
import sys
import time

import dexhand


def load_pillow():
    try:
        from PIL import Image
    except ImportError:
        sys.exit(
            "[FAIL] 本示例需要 Pillow 做像素转换与编码（SDK 本体不需要）：\n"
            "       pip install pillow\n"
            "       若只想验证 SDK 取帧、不需要图片文件，用 examples/python/camera_demo.py"
        )
    return Image


def yuyv_to_rgb(Image, data, width, height, stride):
    """YUYV(YUY2) -> RGB。Y 取偶数字节；U/V 各取一半分辨率，再上采样到全尺寸。

    色度上采样用双线性，色彩矩阵按 BT.601（Pillow 的 YCbCr->RGB 默认即 JPEG/BT.601），
    匹配 <=480p 的 UVC 惯例。
    """
    y_plane = bytearray(width * height)
    u_half = bytearray((width // 2) * height)
    v_half = bytearray((width // 2) * height)

    for row in range(height):
        base = row * stride
        line = data[base:base + width * 2]
        y_plane[row * width:(row + 1) * width] = line[0::2]
        uv = line[1::2]  # 每行宽度为 width 字节：U,V,U,V,...
        half_off = row * (width // 2)
        u_half[half_off:half_off + width // 2] = uv[0::2]
        v_half[half_off:half_off + width // 2] = uv[1::2]

    y_img = Image.frombytes("L", (width, height), bytes(y_plane))
    u_img = Image.frombytes("L", (width // 2, height), bytes(u_half)).resize((width, height), Image.BILINEAR)
    v_img = Image.frombytes("L", (width // 2, height), bytes(v_half)).resize((width, height), Image.BILINEAR)
    return Image.merge("YCbCr", (y_img, u_img, v_img)).convert("RGB")


def main():
    parser = argparse.ArgumentParser(
        description="UVC 相机单帧抓拍：SDK 出原始 YUYV，本示例转 RGB 并存 PNG / JPEG")
    parser.add_argument("device", nargs="?", help="设备节点，缺省取枚举到的第一个")
    parser.add_argument("--png", default="camera_snapshot.png", help="PNG 输出路径（默认 camera_snapshot.png）")
    parser.add_argument("--jpg", default="camera_snapshot.jpg", help="JPEG 输出路径（默认 camera_snapshot.jpg）")
    parser.add_argument("--quality", type=int, default=90, help="JPEG 质量 1..100（默认 90）")
    parser.add_argument("--warmup", type=int, default=3, help="丢弃开头几帧等自动曝光稳定（默认 3）")
    args = parser.parse_args()

    Image = load_pillow()

    cams = dexhand.Camera.enumerate()
    print(f"枚举到 {len(cams)} 路本产品相机：")
    for c in cams:
        print(f"  {c.device}  {c.name!r}  {c.vid:04x}:{c.pid:04x}")
    if not cams:
        sys.exit("[FAIL] 未识别到本产品相机（Type-C 没插？驱动未加载？如已插好，用 "
                 "ls /dev/video* 或 v4l2-ctl --list-devices 确认卡名是不是 SPCA2650）")

    device = args.device or cams[0].device
    camera = dexhand.Camera.open(device)
    cfg = camera.config()
    print(f"[ OK ] 已打开 {device}（{camera.info().name}），生效参数 {cfg.width}x{cfg.height} YUYV")

    frame = None
    for _ in range(max(0, args.warmup)):
        camera.read_frame(2000)  # 丢弃：流刚起时自动曝光/白平衡还在收敛
    deadline = time.monotonic() + 5.0
    while frame is None and time.monotonic() < deadline:
        frame = camera.read_frame(2000)
    if frame is None:
        sys.exit("[FAIL] 5s 内没取到帧")

    t0 = time.monotonic()
    rgb = yuyv_to_rgb(Image, frame.data, frame.width, frame.height, frame.stride)
    t_conv = (time.monotonic() - t0) * 1000.0

    t0 = time.monotonic()
    rgb.save(args.png)
    t_png = (time.monotonic() - t0) * 1000.0
    t0 = time.monotonic()
    rgb.save(args.jpg, quality=args.quality, subsampling=0)
    t_jpg = (time.monotonic() - t0) * 1000.0

    import os
    print(f"       帧 {frame.width}x{frame.height} stride={frame.stride} "
          f"原始 {frame.size} 字节，ts={frame.timestamp_us} us")
    print(f"       YUYV -> RGB 转换 {t_conv:.1f} ms")
    print(f"[ OK ] PNG  {args.png}  {os.path.getsize(args.png)} 字节（{t_png:.1f} ms）")
    print(f"[ OK ] JPEG {args.jpg}  {os.path.getsize(args.jpg)} 字节，质量 {args.quality}（{t_jpg:.1f} ms）")
    print("       说明：SDK 只交付原始像素，转换与编码在上层完成（本示例依赖 Pillow）")


if __name__ == "__main__":
    main()
