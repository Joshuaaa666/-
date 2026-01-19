#!/usr/bin/env python3

import time
import rospy
from std_msgs.msg import UInt64
from actionlib_msgs.msg import GoalID
from embodied_perception.common.utils.colored_logger import ColoredLogger


class HeartbeatMonitor:
    def __init__(self):
        self.logger = ColoredLogger.get_logger(__name__)
        rospy.init_node("heartbeat_monitor", anonymous=True)

        # 从launch参数获取SLAM心跳Topic名称，默认为"/xman/slam_heartbeat"
        slam_heartbeat_topic = rospy.get_param(
            "~slam_heartbeat_topic", "/xman/slam_heartbeat"
        )

        # 从launch参数获取心跳超时时间，默认为1.5秒
        heartbeat_timeout = rospy.get_param("~heartbeat_timeout", 1.5)

        # 从launch参数获取检查频率，默认为1Hz
        check_rate = rospy.get_param("~check_rate", 1.0)

        self.logger.info(
            f"Heartbeat monitor initialized with topic: {slam_heartbeat_topic}"
        )
        self.logger.info(f"Heartbeat timeout: {heartbeat_timeout} seconds")
        self.logger.info(f"Check rate: {check_rate} Hz")

        # 订阅SLAM心跳 Topic（UInt64类型）
        self.sub = rospy.Subscriber(
            slam_heartbeat_topic, UInt64, self.heartbeat_callback
        )

        # 发布move_base取消命令
        self.cancel_pub = rospy.Publisher("/move_base/cancel", GoalID, queue_size=10)

        # 记录最后一次收到心跳的时间
        self.last_heartbeat_time = time.time()

        # 设置检查频率
        self.rate = rospy.Rate(check_rate)

        # 保存超时时间
        self.heartbeat_timeout = heartbeat_timeout

        # 启动监控循环
        self.monitor()

    def heartbeat_callback(self, msg):
        """心跳回调函数，更新最后一次收到心跳的时间"""
        self.last_heartbeat_time = time.time()

    def monitor(self):
        """检查心跳是否丢失"""
        while not rospy.is_shutdown():
            current_time = time.time()
            time_since_last_heartbeat = current_time - self.last_heartbeat_time

            # 如果超过设定时间没收到心跳
            if time_since_last_heartbeat > self.heartbeat_timeout:
                self.logger.warning(
                    f"SLAM heartbeat lost for {time_since_last_heartbeat:.2f} seconds! Cancelling navigation goals."
                )

                # 创建并发布取消命令
                cancel_msg = GoalID()
                self.cancel_pub.publish(cancel_msg)

            self.rate.sleep()


if __name__ == "__main__":
    try:
        HeartbeatMonitor()
    except rospy.ROSInterruptException:
        pass
