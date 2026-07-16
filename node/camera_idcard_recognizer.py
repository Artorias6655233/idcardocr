#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
监听摄像头压缩图像 topic（默认 /camera/camera/color/image_rect_raw/compressed，
sensor_msgs/msg/CompressedImage），把收到的帧转发给仓库自带的 idcard_recognize
HTTP 服务做身份证识别，识别结果以 JSON 打印到 stdout。

为什么走 HTTP 而不是在本进程里直接 import idcardocr：
本仓库的识别流水线依赖 opencv-contrib-python==3.4.2.16（用到了 xfeatures2d.SIFT
和旧版 3 返回值的 cv2.findContours）以及 pytesseract + tesseract-ocr。而
ROS2（本例 humble）的 rclpy 只有针对系统 python3.10 编译好的二进制，这个解释器
下通常只有 apt 装的新版 python3-opencv（无 xfeatures2d，findContours 只返回 2
个值），两边的依赖没法装在同一个 python 环境里。所以让 ROS 节点只负责“订阅+
转发”，识别流水线继续跑在它原本的环境里（比如仓库自带的 Docker 镜像，或者一个
装好旧版 opencv-contrib/tesseract 的 conda env），通过已有的 HTTP 接口
（idcard_recognize.http_server，见 README）解耦两边的依赖。

先启动识别服务（在装好正确依赖的环境/容器里）：
    docker build -t idcardocr .
    docker run -d -p 8080:8080 idcardocr
    # 或者在本地装好依赖的环境里: python3 idcard_recognize.py

再启动本节点（ROS2 环境，系统 python3.10）：
    source /opt/ros/humble/setup.bash
    /usr/bin/python3.10 node/camera_idcard_recognizer.py
    /usr/bin/python3.10 node/camera_idcard_recognizer.py --url http://192.168.1.50:8080
    /usr/bin/python3.10 node/camera_idcard_recognizer.py --once

识别一帧大约需要 2~3 秒（模板匹配 + tesseract OCR），所以本脚本不会逐帧转发：
同一时间只有一个 HTTP 请求在飞行，识别中收到的新帧直接丢弃（--interval 还可以
再加一个最小转发间隔）。

除了打印到 stdout，识别结果（JSON 字符串）还会发布到 --result-topic 指定的
std_msgs/msg/String topic（默认 /idcard/recognition_result），供
node/save_idcard_result.py 之类的下游节点订阅并落盘。
"""
import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

import rclpy
from rclpy.node import Node
from rclpy.qos import (
    QoSProfile,
    QoSReliabilityPolicy,
    QoSDurabilityPolicy,
    QoSHistoryPolicy,
    qos_profile_sensor_data,
)
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String


def build_qos(reliable, depth):
    if reliable:
        return QoSProfile(
            reliability=QoSReliabilityPolicy.RELIABLE,
            durability=QoSDurabilityPolicy.VOLATILE,
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=depth,
        )
    return qos_profile_sensor_data  # BEST_EFFORT，兼容绝大多数摄像头驱动的默认 QoS


def build_multipart_body(field_name, filename, content, content_type="image/jpeg"):
    boundary = uuid.uuid4().hex
    lines = [
        b"--" + boundary.encode(),
        ('Content-Disposition: form-data; name="%s"; filename="%s"' % (field_name, filename)).encode(),
        ("Content-Type: %s" % content_type).encode(),
        b"",
        content,
        b"--" + boundary.encode() + b"--",
        b"",
    ]
    body = b"\r\n".join(lines)
    return body, boundary


class CameraIdcardRecognizer(Node):
    def __init__(self, topic, qos, url, interval, timeout, once, result_topic):
        super().__init__("camera_idcard_recognizer")
        self.url = url
        self.interval = interval
        self.timeout = timeout
        self.once = once
        self.last_attempt = 0.0
        self.busy = threading.Lock()

        self.get_logger().info("订阅摄像头 topic: %s" % topic)
        self.get_logger().info("识别服务地址: %s" % url)
        self.get_logger().info("识别结果发布 topic: %s" % result_topic)
        self.subscription = self.create_subscription(
            CompressedImage, topic, self._on_image, qos
        )
        self.result_pub = self.create_publisher(String, result_topic, 10)

    def _on_image(self, msg):
        now = time.time()
        if now - self.last_attempt < self.interval:
            return
        if not self.busy.acquire(blocking=False):
            # 上一帧还在识别中，丢弃这一帧
            return
        self.last_attempt = now

        # 直接转发压缩帧原始字节，不做本地解码/重新编码
        threading.Thread(target=self._recognize, args=(bytes(msg.data),), daemon=True).start()

    def _recognize(self, jpg_bytes):
        try:
            body, boundary = build_multipart_body("pic", "frame.jpg", jpg_bytes)
            req = urllib.request.Request(
                self.url,
                data=body,
                headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary},
                method="POST",
            )
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            elapsed = time.time() - t0

            if result.get("error") == 0:
                self.get_logger().info(u"识别成功，耗时 %.2fs" % elapsed)
            else:
                self.get_logger().warn(u"识别失败（未找到身份证或识别出错），耗时 %.2fs" % elapsed)
            compact_json = json.dumps(result, ensure_ascii=False)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            sys.stdout.flush()
            self.result_pub.publish(String(data=compact_json))

            if self.once and result.get("error") == 0:
                rclpy.shutdown()
        except (urllib.error.URLError, TimeoutError) as e:
            self.get_logger().error(u"无法连接识别服务 %s: %s" % (self.url, e))
        finally:
            self.busy.release()


def main():
    parser = argparse.ArgumentParser(description="摄像头实时身份证识别节点（转发到 idcard_recognize HTTP 服务）")
    parser.add_argument(
        "--topic",
        default="/camera/camera/color/image_rect_raw/compressed",
        help="压缩图像 topic 名称（sensor_msgs/msg/CompressedImage）",
    )
    parser.add_argument(
        "--url",
        default="http://127.0.0.1:8080",
        help="idcard_recognize http_server 的地址，默认 http://127.0.0.1:8080",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="两次识别尝试之间的最小间隔秒数，默认 2.0（识别本身也需要 2~3s）",
    )
    parser.add_argument("--timeout", type=float, default=10.0, help="HTTP 请求超时秒数，默认 10")
    parser.add_argument(
        "--result-topic",
        default="/idcard/recognition_result",
        help="发布识别结果（JSON 字符串）的 std_msgs/msg/String topic，默认 /idcard/recognition_result",
    )
    parser.add_argument("--once", action="store_true", help="识别成功一次后就退出")
    parser.add_argument(
        "--reliable", action="store_true", help="使用 RELIABLE QoS 订阅，默认使用 BEST_EFFORT"
    )
    parser.add_argument("--depth", type=int, default=5, help="QoS history depth，默认 5")
    args = parser.parse_args()

    qos = build_qos(args.reliable, args.depth)

    rclpy.init()
    node = CameraIdcardRecognizer(
        args.topic, qos, args.url, args.interval, args.timeout, args.once, args.result_topic
    )
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
