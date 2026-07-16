#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
监听 camera_idcard_recognizer.py 发布的身份证识别结果 topic（默认
/idcard/recognition_result，std_msgs/msg/String，内容是 JSON），把每一条结果
追加写成可读文本，保存到仓库根目录下的 ./results/idcard_results.txt。

用法（ROS2 环境，系统 python3.10）：
    source /opt/ros/humble/setup.bash
    /usr/bin/python3.10 node/camera_idcard_recognizer.py &     # 发布识别结果
    /usr/bin/python3.10 node/save_idcard_result.py             # 监听并保存

    /usr/bin/python3.10 node/save_idcard_result.py --topic /idcard/recognition_result
    /usr/bin/python3.10 node/save_idcard_result.py --out-file results/idcard_results.txt
    /usr/bin/python3.10 node/save_idcard_result.py --include-errors   # 连识别失败的也记录

默认只记录识别成功（error == 0）的结果，避免摄像头没对准身份证时的失败尝试
把日志刷满；用 --include-errors 可以连失败也记录，便于调试。
"""
import argparse
import datetime
import json
import os

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FIELDS = ["name", "sex", "nation", "birth", "idnum", "address"]


def format_record(result):
    lines = ["==== %s ====" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")]
    lines.append("error: %s" % result.get("error"))
    for field in FIELDS:
        lines.append("%s: %s" % (field, result.get(field, "")))
    lines.append("")
    return "\n".join(lines) + "\n"


class SaveIdcardResult(Node):
    def __init__(self, topic, out_path, include_errors):
        super().__init__("save_idcard_result")
        self.out_path = out_path
        self.include_errors = include_errors
        self.saved_count = 0

        os.makedirs(os.path.dirname(self.out_path), exist_ok=True)

        self.get_logger().info("订阅识别结果 topic: %s" % topic)
        self.get_logger().info("结果保存至: %s" % self.out_path)
        self.subscription = self.create_subscription(String, topic, self._on_result, 10)

    def _on_result(self, msg):
        try:
            result = json.loads(msg.data)
        except json.JSONDecodeError:
            self.get_logger().warn(u"收到的结果不是合法 JSON，已跳过: %s" % msg.data)
            return

        if result.get("error") != 0 and not self.include_errors:
            return

        with open(self.out_path, "a", encoding="utf-8") as f:
            f.write(format_record(result))

        self.saved_count += 1
        self.get_logger().info(u"已保存第 %d 条记录" % self.saved_count)


def main():
    parser = argparse.ArgumentParser(description="订阅身份证识别结果并保存为文本文件")
    parser.add_argument(
        "--topic",
        default="/idcard/recognition_result",
        help="识别结果 topic（std_msgs/msg/String），默认 /idcard/recognition_result",
    )
    parser.add_argument(
        "--out-file",
        default=os.path.join(REPO_ROOT, "results", "idcard_results.txt"),
        help="结果输出文件路径，默认仓库根目录下 results/idcard_results.txt",
    )
    parser.add_argument(
        "--include-errors", action="store_true", help="连识别失败（error != 0）的结果也记录"
    )
    args = parser.parse_args()

    rclpy.init()
    node = SaveIdcardResult(args.topic, args.out_file, args.include_errors)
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
