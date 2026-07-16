#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通用 ROS2 topic 监听脚本。

不绑定具体消息类型：不给 --type 时自动从当前活跃的 topic 列表里查询消息类型，
再用 rosidl_runtime_py 动态加载对应的消息类，最后以 YAML 形式打印收到的消息
（效果类似 `ros2 topic echo`，但可以在自己的进程里跑，方便二次处理）。

运行前需要先加载 ROS2 环境（例如 humble）：
    source /opt/ros/humble/setup.bash

用法：
    python3 listen_topic.py /topic_name
    python3 listen_topic.py /topic_name --type std_msgs/msg/String
    python3 listen_topic.py /topic_name --once
    python3 listen_topic.py /topic_name --count 5
    python3 listen_topic.py /topic_name --qos sensor_data
"""
import argparse
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import (
    QoSProfile,
    QoSReliabilityPolicy,
    QoSDurabilityPolicy,
    QoSHistoryPolicy,
    qos_profile_sensor_data,
    qos_profile_system_default,
)
from rosidl_runtime_py.utilities import get_message
from rosidl_runtime_py import message_to_yaml


QOS_PRESETS = {
    "default": qos_profile_system_default,
    "sensor_data": qos_profile_sensor_data,
}


def build_qos(preset_name, depth):
    if preset_name in QOS_PRESETS:
        return QOS_PRESETS[preset_name]
    return QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        durability=QoSDurabilityPolicy.VOLATILE,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=depth,
    )


class GenericTopicListener(Node):
    def __init__(self, topic, msg_type_str, qos, count, raw):
        super().__init__("generic_topic_listener")
        self.topic = topic
        self.count = count
        self.raw = raw
        self.received = 0

        msg_type = get_message(msg_type_str)
        self.get_logger().info(
            "订阅 topic: %s  消息类型: %s" % (topic, msg_type_str)
        )
        self.subscription = self.create_subscription(
            msg_type, topic, self._callback, qos
        )

    def _callback(self, msg):
        self.received += 1
        if self.raw:
            print(msg)
        else:
            print("--- #%d ---" % self.received)
            print(message_to_yaml(msg))
        sys.stdout.flush()

        if self.count and self.received >= self.count:
            rclpy.shutdown()


def resolve_msg_type(node, topic, timeout_sec):
    """在活跃 topic 列表里查询指定 topic 的消息类型（等价于 `ros2 topic type`）。"""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        for name, types in node.get_topic_names_and_types():
            if name == topic and types:
                return types[0]
        rclpy.spin_once(node, timeout_sec=0.5)
    return None


def main():
    parser = argparse.ArgumentParser(description="通用 ROS2 topic 监听脚本")
    parser.add_argument("topic", help="要监听的 topic 名称，例如 /chatter")
    parser.add_argument(
        "--type",
        dest="msg_type",
        default=None,
        help="消息类型，例如 std_msgs/msg/String；不指定则自动从活跃 topic 中查询",
    )
    parser.add_argument(
        "--qos",
        choices=list(QOS_PRESETS.keys()) + ["reliable"],
        default="default",
        help="QoS 预设：default（可靠+易失）、sensor_data（尽力而为，适合传感器数据）、reliable（自定义可靠 QoS）",
    )
    parser.add_argument("--depth", type=int, default=10, help="QoS history depth，默认 10")
    parser.add_argument("--once", action="store_true", help="只接收一条消息后退出")
    parser.add_argument("--count", type=int, default=0, help="接收指定条数后退出，0 表示不限制")
    parser.add_argument(
        "--raw", action="store_true", help="直接打印消息对象 repr，而非 YAML 格式"
    )
    parser.add_argument(
        "--discover-timeout",
        type=float,
        default=5.0,
        help="自动查询消息类型时的等待超时秒数，默认 5s",
    )
    args = parser.parse_args()

    count = 1 if args.once else args.count

    rclpy.init()

    msg_type_str = args.msg_type
    if not msg_type_str:
        probe_node = rclpy.create_node("topic_type_probe")
        msg_type_str = resolve_msg_type(probe_node, args.topic, args.discover_timeout)
        probe_node.destroy_node()
        if not msg_type_str:
            print(
                "错误：无法自动确定 topic '%s' 的消息类型（该 topic 当前可能没有 publisher）。"
                "请用 --type 显式指定，例如 --type std_msgs/msg/String" % args.topic,
                file=sys.stderr,
            )
            rclpy.shutdown()
            sys.exit(1)

    qos = build_qos(args.qos, args.depth)

    node = GenericTopicListener(args.topic, msg_type_str, qos, count, args.raw)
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
