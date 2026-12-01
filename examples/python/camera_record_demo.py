#!/usr/bin/env python3
# USB 相机（UVC）录像示例：抓指定时长的画面，写成 AVI（MJPG）视频文件。
# 用法：PYTHONPATH=build/python python3 examples/python/camera_record_demo.py [设备节点]
#                             [--seconds 5] [--out camera_record_mjpeg.avi] [--quality 85]
#
# 分工口径：
#   - SDK 侧只有原始 YUYV（每像素 2 字节，色度两像素共用），不做像素转换、不含编码依赖；
#   - 本示例把 YUYV 转 RGB、用 Pillow 编成 JPEG 帧，再拼进 AVI 容器（fourcc = MJPG）。
#   - 相机与灵巧手是两条独立链路：本示例不建立 CAN FD / EtherCAT 连接。
#   - 体积比 C++ 版（YUY2 原始帧）小一个数量级；C++ 版见 examples/cpp/camera_record_demo.cpp。
import argparse
import io
import struct
import sys
import time

import dexhand


def load_pillow():
    try:
        from PIL import Image
    except ImportError:
        sys.exit(
            "[FAIL] 本示例需要 Pillow 做像素转换与 JPEG 编码（SDK 本体不需要）：\n"
            "       pip install pillow\n"
            "       不需要视频文件时，用 examples/python/camera_demo.py 验证取帧"
        )
    return Image


def yuyv_to_rgb(Image, data, width, height, stride):
    """YUYV(YUY2) -> RGB。Y 取偶数字节；U/V 各取一半分辨率，再上采样到全尺寸。"""
    y_plane = bytearray(width * height)
    u_half = bytearray((width // 2) * height)
    v_half = bytearray((width // 2) * height)
    for row in range(height):
        base = row * stride
        line = data[base:base + width * 2]
        y_plane[row * width:(row + 1) * width] = line[0::2]
        uv = line[1::2]
        half_off = row * (width // 2)
        u_half[half_off:half_off + width // 2] = uv[0::2]
        v_half[half_off:half_off + width // 2] = uv[1::2]
    y_img = Image.frombytes("L", (width, height), bytes(y_plane))
    u_img = Image.frombytes("L", (width // 2, height), bytes(u_half)).resize((width, height), Image.BILINEAR)
    v_img = Image.frombytes("L", (width // 2, height), bytes(v_half)).resize((width, height), Image.BILINEAR)
    return Image.merge("YCbCr", (y_img, u_img, v_img)).convert("RGB")


def u16(value):
    return struct.pack("<H", value)


def u32(value):
    return struct.pack("<I", value)


class MjpegAviWriter:
    """最小 AVI 写入器：单视频流，MJPG 帧，结尾补 idx1 索引。"""

    def __init__(self, path, width, height, fps):
        self.file = open(path, "wb")
        self.width = width
        self.height = height
        self.fps = max(1, fps)
        self.scale = 1000  # dwRate/dwScale 保留三位小数帧率
        self.index = []
        f = self.file
        f.write(b"RIFF")
        self.riff_pos = f.tell()
        f.write(u32(0))
        f.write(b"AVI ")

        f.write(b"LIST")
        hdrl_pos = f.tell()
        f.write(u32(0))
        f.write(b"hdrl")

        f.write(b"avih")
        f.write(u32(56))
        self.avih_pos = f.tell()
        f.write(u32(1000000 // self.fps))   # dwMicroSecPerFrame
        f.write(u32(0))                     # dwMaxBytesPerSec（MJPG 每帧不定长，置 0）
        f.write(u32(0))                     # dwPaddingGranularity
        f.write(u32(0x10))                  # dwFlags: AVIF_HASINDEX
        f.write(u32(0))                     # dwTotalFrames，收尾回填
        f.write(u32(0))                     # dwInitialFrames
        f.write(u32(1))                     # dwStreams
        f.write(u32(width * height * 3))    # dwSuggestedBufferSize
        f.write(u32(width))
        f.write(u32(height))
        f.write(b"\0" * 16)                 # dwReserved[4]

        f.write(b"LIST")
        strl_pos = f.tell()
        f.write(u32(0))
        f.write(b"strl")

        f.write(b"strh")
        f.write(u32(56))
        f.write(b"vids")
        f.write(b"MJPG")
        f.write(u32(0))                     # dwFlags
        f.write(u16(0))                     # wPriority
        f.write(u16(0))                     # wLanguage
        f.write(u32(0))                     # dwInitialFrames
        f.write(u32(self.scale))            # dwScale
        self.strh_rate_pos = f.tell()
        f.write(u32(self.fps * self.scale)) # dwRate
        f.write(u32(0))                     # dwStart
        self.strh_length_pos = f.tell()
        f.write(u32(0))                     # dwLength，收尾回填
        f.write(u32(width * height * 3))    # dwSuggestedBufferSize
        f.write(u32(0xFFFFFFFF))            # dwQuality
        f.write(u32(0))                     # dwSampleSize（0 = 不定长）
        f.write(u16(0))                     # rcFrame.left
        f.write(u16(0))                     # rcFrame.top
        f.write(u16(width))                 # rcFrame.right
        f.write(u16(height))                # rcFrame.bottom

        f.write(b"strf")
        f.write(u32(40))
        f.write(u32(40))                    # biSize
        f.write(u32(width))
        f.write(u32(height))                # biHeight 正数（JPEG 解码器按自身约定）
        f.write(u16(1))                     # biPlanes
        f.write(u16(24))                    # biBitCount
        f.write(b"MJPG")                    # biCompression
        f.write(u32(0))                     # biSizeImage
        f.write(b"\0" * 16)                 # biXPelsPerMeter / biYPelsPerMeter / ClrUsed / ClrImportant

        end = f.tell()
        self._patch(strl_pos, u32(end - (strl_pos + 4)))
        self._patch(hdrl_pos, u32(end - (hdrl_pos + 4)))

        f.write(b"LIST")
        self.movi_list_pos = f.tell()
        f.write(u32(0))
        self.movi_fourcc_pos = f.tell()  # 索引偏移相对 'movi' fourcc 起算
        f.write(b"movi")

    def _patch(self, position, payload):
        current = self.file.tell()
        self.file.seek(position)
        self.file.write(payload)
        self.file.seek(current)

    def add_frame(self, jpeg):
        f = self.file
        chunk_pos = f.tell()
        f.write(b"00dc")
        f.write(u32(len(jpeg)))
        f.write(jpeg)
        if len(jpeg) & 1:
            f.write(b"\0")  # RIFF 块按偶数字节对齐
        self.index.append((chunk_pos - self.movi_fourcc_pos, len(jpeg)))

    def close(self, measured_fps=0.0):
        f = self.file
        movi_end = f.tell()
        self._patch(self.movi_list_pos, u32(movi_end - (self.movi_list_pos + 4)))
        f.write(b"idx1")
        f.write(u32(len(self.index) * 16))
        for offset, size in self.index:
            f.write(b"00dc")
            f.write(u32(0x10))  # AVIIF_KEYFRAME
            f.write(u32(offset))
            f.write(u32(size))
        end = f.tell()
        self._patch(self.riff_pos, u32(end - (self.riff_pos + 4)))
        self._patch(self.avih_pos + 12, u32(0x10))          # dwFlags: AVIF_HASINDEX
        self._patch(self.avih_pos + 16, u32(len(self.index)))  # dwTotalFrames
        self._patch(self.strh_length_pos, u32(len(self.index)))  # dwLength
        # 设备实际帧率常低于协商值（本机 YUYV 上限 20fps），按实测回填，否则播放会快于真实时间
        if measured_fps > 0:
            rate = max(1, round(measured_fps * self.scale))
            self.fps = rate / self.scale
            self._patch(self.avih_pos, u32(round(1e9 / rate)))
            self._patch(self.strh_rate_pos, u32(rate))
        f.close()

    def frames(self):
        return len(self.index)


def main():
    parser = argparse.ArgumentParser(
        description="UVC 相机录像：SDK 出原始 YUYV，本示例转 RGB / 编 MJPG 并存 AVI")
    parser.add_argument("device", nargs="?", help="设备节点，缺省取枚举到的第一个")
    parser.add_argument("--seconds", type=int, default=5, help="录制时长（秒，默认 5）")
    parser.add_argument("--out", default="camera_record_mjpeg.avi", help="输出 AVI 路径")
    parser.add_argument("--quality", type=int, default=85, help="JPEG 质量 1..100（默认 85）")
    args = parser.parse_args()
    if args.seconds <= 0:
        sys.exit("[FAIL] --seconds 须为正整数")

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

    for _ in range(3):  # 流刚起时自动曝光还在收敛，先丢几帧
        camera.read_frame(2000)

    writer = None
    t0 = time.monotonic()
    stop_at = t0 + args.seconds
    frames = 0
    try:
        while True:
            frame = camera.read_frame(500)
            if time.monotonic() >= stop_at:
                break
            if frame is None:
                continue  # 这一拍没帧：跳过，不写空帧
            rgb = yuyv_to_rgb(Image, frame.data, frame.width, frame.height, frame.stride)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=args.quality)
            if writer is None:
                writer = MjpegAviWriter(args.out, frame.width, frame.height, cfg.fps)
                print(f"       录制 {args.seconds} s，{frame.width}x{frame.height} MJPG，"
                      f"协商 {cfg.fps} fps（收尾按实测封装）→ {args.out}")
            writer.add_frame(buf.getvalue())
            frames += 1
    finally:
        if writer is not None:
            writer.close(frames / max(1e-6, time.monotonic() - t0))
    elapsed = time.monotonic() - t0

    if frames == 0:
        sys.exit("[FAIL] 一帧都没录到")

    import os
    print(f"[ OK ] 录到 {frames} 帧，用时 {elapsed:.2f} s，实测 {frames / elapsed:.1f} fps，"
          f"容器按 {writer.fps:.2f} fps 封装")
    print(f"[ OK ] 已写入 {args.out}（{os.path.getsize(args.out)} 字节）")
    print("       说明：SDK 只交付原始像素，转码与封装在上层完成（本示例依赖 Pillow）")
    print("       播放：VLC / mpv / Windows 媒体播放器可直接打开")


if __name__ == "__main__":
    main()
