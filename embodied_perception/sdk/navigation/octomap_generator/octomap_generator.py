#!/usr/bin/env python3
# Copyright 2025 Tencent. All rights reserved.
import subprocess
import signal
import sys
import os
import time
import threading
import rospy
import yaml

from sensor_msgs.msg import PointCloud2

from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.navigation.octomap_generator.map_saver import MapSaver
from embodied_perception.sdk.navigation.octomap_generator.get_robotics_config_root import get_robotics_config_root


class BagMessageMonitor:
    """Monitor rosbag message count and detect completion"""

    def __init__(self, ros_node, topic: str, total_messages: int, logger):
        self.ros_node = ros_node
        self.topic = topic
        self.total_messages = total_messages
        self.received_messages = 0
        self.logger = logger
        self.is_complete = False
        self.subscriber = None
        self.lock = threading.Lock()
        self.ros_initialized = False

    def initialize_ros_status(self):
        if not self.ros_initialized:
            self.ros_initialized = True

    def start_monitoring(self):
        """Start monitoring the specified topic (must be called after ROS node initialization)"""
        try:
            if not self.ros_initialized:
                self.logger.error("ROS节点未初始化，无法启动监听")
                return False

            self.subscriber = RosBridge.create_subscription(
                node=self.ros_node,
                topic=self.topic,
                msg_type=PointCloud2,
                callback=self._message_callback,
                queue_size=100
            )
            self.logger.info(f"开始监听话题: {self.topic}")
            self.logger.info(f"预期消息总数: {self.total_messages}")
            return True
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"启动消息监听失败: {e}")
            return False

    def _message_callback(self, msg):
        """Callback function for received messages"""
        with self.lock:
            self.received_messages += 1

            # Log progress every 10% or every 100 messages
            if self.total_messages > 0:
                progress = (self.received_messages / self.total_messages) * 100
                if self.received_messages % max(1, self.total_messages // 10) == 0:
                    self.logger.info(f"消息处理进度: {self.received_messages}/{self.total_messages} ({progress:.1f}%)")

            # Check if all messages received
            if self.received_messages >= self.total_messages:
                if not self.is_complete:
                    self.is_complete = True
                    self.logger.info(f"所有消息已接收完毕! 总计: {self.received_messages}")

    def is_playback_complete(self) -> bool:
        """Check if bag playback is complete"""
        with self.lock:
            return self.is_complete

    def get_progress(self) -> tuple:
        """Get current progress (received, total)"""
        with self.lock:
            return self.received_messages, self.total_messages

    def stop_monitoring(self):
        """Stop monitoring"""
        if self.subscriber:
            self.subscriber.unregister()
            self.logger.info("消息监听已停止")


class OctomapGenerator:
    def __init__(self, ros_node):
        self.ros_node = ros_node
        self.cleanup_triggered = False

        self.launch_process = None

        # Map saving parameters
        self.ros_namespace = rospy.get_param('~ros_namespace', 'xman')
        map_filename = rospy.get_param('~map_name', 'occ_map')
        map_root = rospy.get_param('~map_root', None)
        self.map_saver = MapSaver(map_filename=map_filename, map_root=map_root)
        self.pcl_topic = rospy.get_param('~pcl_topic', None)
        self.octomap_params_file = rospy.get_param('~octomap_params_file', "")
        self.pointcloud_min_z = rospy.get_param('~pointcloud_min_z', "")
        self.pointcloud_max_z = rospy.get_param('~pointcloud_max_z', "")
        self.max_range = rospy.get_param('~max_range', None)

        # Bag file parameters
        self.bag_process = None
        self.message_monitor = None
        self.bag_file = rospy.get_param('~bag_file', None)
        if self.bag_file == '':
            self.bag_file = None
        self.bag_rate = rospy.get_param('~bag_rate', 1.0)
        self.bag_total_messages = 0

        self.rviz = rospy.get_param('~rviz', None)

        self.logger = ColoredLogger.get_logger(__name__)

        # Load octomap parameters from file if pointcloud height range is not specified
        self._load_octomap_params_from_file()

        if self.bag_file:
            # Validate bag file if provided
            if not os.path.exists(self.bag_file):
                self.logger.error(f"Bag文件不存在: {self.bag_file}")
                self._auto_exit()
            if self.pcl_topic is None:
                self.logger.error(f"未指定点云话题")
                self._auto_exit()
            if self._check_topic_in_use():
                self.logger.error(f"话题 {self.pcl_topic} 已被占用，需要关闭对应节点")
                self._auto_exit()

        self.setup_signal_handlers()

    def _load_octomap_params_from_file(self):
        """Load octomap parameters from config file if height range is not specified"""
        if (self.pointcloud_min_z == "" or self.pointcloud_max_z == ""):
            if not self.octomap_params_file or self.octomap_params_file == "":
                self.logger.error("pointcloud高度范围未指定，且octomap_params_file参数为空")
                self._auto_exit()

            if not os.path.exists(self.octomap_params_file):
                self.logger.error(f"octomap配置文件不存在: {self.octomap_params_file}")
                self._auto_exit()

            try:
                self.logger.info(f"加载octomap配置文件: {self.octomap_params_file}")
                with open(self.octomap_params_file, 'r') as f:
                    octomap_params = yaml.safe_load(f)

                if not octomap_params:
                    self.logger.error(f"octomap配置文件为空: {self.octomap_params_file}")
                    self._auto_exit()

                # Override empty parameters with values from config file
                if 'pointcloud_min_z' in octomap_params:
                    self.pointcloud_min_z = octomap_params['pointcloud_min_z']
                    self.logger.info(f"从配置文件加载 pointcloud_min_z: {self.pointcloud_min_z}")
                else:
                    self.logger.error("配置文件中缺少 pointcloud_min_z 参数")
                    self._auto_exit()

                if 'pointcloud_max_z' in octomap_params:
                    self.pointcloud_max_z = octomap_params['pointcloud_max_z']
                    self.logger.info(f"从配置文件加载 pointcloud_max_z: {self.pointcloud_max_z}")
                else:
                    self.logger.error("配置文件中缺少 pointcloud_max_z 参数")
                    self._auto_exit()

            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"加载octomap配置文件失败: {e}")
                self._auto_exit()

    def _check_topic_in_use(self) -> bool:
        """Check if messages can be echoed from the topic.
        Returns:
            bool: True if messages can be echoed, False otherwise.
        """
        try:
            # Test if we can echo messages from the topic
            cmd_echo = ["rostopic", "echo", "-n", "1", self.pcl_topic]
            result_echo = subprocess.run(
                cmd_echo,
                capture_output=True,
                text=True,
                timeout=2,  # Wait max 2 second for a message
                check=True
            )

            if result_echo.stdout.strip():
                self.logger.info(f"成功从话题 {self.pcl_topic} 获取消息内容")
                return True
            else:
                self.logger.warning(f"话题 {self.pcl_topic} 无消息内容，满足自启动条件")
                return False

        except subprocess.TimeoutExpired:
            self.logger.info(f"话题 {self.pcl_topic} 无消息内容，满足自启动条件")
            return False
        except subprocess.CalledProcessError as e:
            if "unknown topic" in e.stderr.lower():
                self.logger.info(f"话题 {self.pcl_topic} 不存在，满足自启动条件")
                return False
            raise ValueError(f"执行rostopic命令失败: {e.stderr.strip()}")
        except Exception as e:  # pylint: disable=broad-except
            raise ValueError(f"检查话题状态时发生意外错误: {str(e)}")

    def _get_bag_info(self) -> bool:
        """Get information about the bag file"""
        if not self.bag_file:
            return True

        if not os.path.exists(self.bag_file):
            self.logger.error(f"Bag文件不存在: {self.bag_file}")
            return False

        try:
            self.logger.info(f"分析Bag文件: {self.bag_file}")

            # Use rosbag info to get message count
            cmd = ["rosbag", "info", "--yaml", self.bag_file]
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)

            # Parse YAML output
            bag_info = yaml.safe_load(result.stdout)

            # Find message count for the specified topic
            total_messages = 0
            topic_found = False

            for topic_info in bag_info.get('topics', []):
                if topic_info['topic'] == self.pcl_topic:
                    total_messages = topic_info['messages']
                    topic_found = True
                    break

            if not topic_found:
                self.logger.error(f"在Bag文件中未找到话题: {self.pcl_topic}")
                self.logger.info("可用话题:")
                for topic_info in bag_info.get('topics', []):
                    self.logger.info(f"  - {topic_info['topic']} ({topic_info['messages']} messages)")
                return False

            self.bag_total_messages = total_messages

            # Display bag file information
            duration = bag_info.get('duration', 0)
            start_time = bag_info.get('start', 0)
            end_time = bag_info.get('end', 0)

            self.logger.info(f"Bag文件信息:")
            self.logger.info(f"  持续时间: {duration:.2f}秒")
            self.logger.info(f"  开始时间: {time.ctime(start_time)}")
            self.logger.info(f"  结束时间: {time.ctime(end_time)}")
            self.logger.info(f"  话题 '{self.pcl_topic}' 消息数量: {total_messages}")

            return True

        except subprocess.CalledProcessError as e:
            self.logger.error(f"获取Bag文件信息失败: {e}")
            return False
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"解析Bag文件信息时发生错误: {e}")
            return False

    def _start_bag_playback(self) -> bool:
        """Start rosbag playback"""
        if not self.bag_file:
            return True

        try:
            cmd = ["rosbag", "play", self.bag_file]

            # Add rate parameter
            if self.bag_rate != 1.0:
                cmd.extend(["-r", str(self.bag_rate)])

            # Add topic filter
            tf_topics = [self.pcl_topic, "/tf"]
            cmd.extend(["--topics"] + tf_topics)

            self.logger.info(f"启动Bag播放命令: {' '.join(cmd)}")
            self.logger.info(f"播放速率: {self.bag_rate}x")

            self.bag_process = subprocess.Popen(
                cmd,
                preexec_fn=os.setsid,
                stdout=subprocess.DEVNULL,
                # stderr=subprocess.DEVNULL,
            )

            self.logger.info(f"Bag播放进程已启动，PID: {self.bag_process.pid}")

            # Wait a moment to check if process started successfully
            time.sleep(1)
            if self.bag_process.poll() is not None:
                self.logger.error(f"Bag播放进程启动失败，返回码: {self.bag_process.returncode}")
                return False

            return True

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"启动Bag播放失败: {e}")
            return False

    def _initialize_message_monitoring(self) -> bool:
        """Initialize message monitoring (must be called in main thread)"""
        if not self.bag_file or self.bag_total_messages == 0:
            return True

        self.message_monitor = BagMessageMonitor(
            self.ros_node,
            self.pcl_topic,
            self.bag_total_messages,
            self.logger
        )
        self.message_monitor.initialize_ros_status()

        # Start monitoring
        if not self.message_monitor.start_monitoring():
            self.logger.error("无法启动消息监听")
            return False

        return True

    def setup_signal_handlers(self):
        """Setup signal handlers"""
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)

    def signal_handler(self, signum, frame):
        """Handle CTRL+C signal"""
        if self.cleanup_triggered:
            return

        self.logger.info("收到中断信号，开始保存地图...")
        if not self._is_launch_running():
            self.logger.error("Launch进程未运行，无法保存2D地图")
            return
        self.map_saver.save_map(save_2d=True, save_3d=True)

        self._auto_exit()

    def start_octomap_launch(self):
        """Start octomap_convertor.launch"""
        try:
            robotics_config_root = get_robotics_config_root()
            launch_path = robotics_config_root + \
                "/embodied_perception/sdk/navigation/launch/octomap_convertor.launch"
            cmd = ["roslaunch", launch_path]
            # Add conditional parameters
            if self.ros_namespace is not None:
                cmd.extend([f"ros_namespace:={str(self.ros_namespace)}"])
            if self.pcl_topic is not None:
                cmd.extend([f"pcl_topic:={str(self.pcl_topic)}"])
            if self.pointcloud_min_z != "":
                cmd.extend([f"pointcloud_min_z:={str(self.pointcloud_min_z)}"])
            if self.pointcloud_max_z != "":
                cmd.extend([f"pointcloud_max_z:={str(self.pointcloud_max_z)}"])
            if self.max_range is not None:
                cmd.extend([f"max_range:={str(self.max_range)}"])

            if self.rviz is not None:
                cmd.extend([f"rviz:={str(self.rviz)}"])

            # Add conditional parameters
            if self.pcl_topic is not None:
                self.logger.info(f"点云话题: {self.pcl_topic}")
            if self.pointcloud_min_z != "":
                self.logger.info(f"点云最小z值: {self.pointcloud_min_z}m")
            if self.pointcloud_max_z != "":
                self.logger.info(f"点云最大z值: {self.pointcloud_max_z}m")
            if self.max_range is not None:
                self.logger.info(f"待生成地图最大范围: {self.max_range}m")

            self.logger.info(f"启动命令: {' '.join(cmd)}")

            # Display output to terminal
            self.launch_process = subprocess.Popen(
                cmd,
                preexec_fn=os.setsid
            )

            self.logger.info(f"octomap_convertor.launch 已启动，PID: {self.launch_process.pid}")

            # Wait a short while to check if the process fails immediately
            time.sleep(1)
            if self.launch_process.poll() is not None:
                self.logger.error(f"Launch进程启动后立即退出，返回码: {self.launch_process.returncode}")
                return False

            return True

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"启动launch文件失败: {e}")
            return False

    def _is_launch_running(self):
        """Check if launch process is still running"""
        if self.launch_process is None:
            return False
        return self.launch_process.poll() is None

    def _is_bag_running(self):
        """Check if bag playback process is still running"""
        if self.bag_process is None:
            return False
        return self.bag_process.poll() is None

    def cleanup(self):
        """Clean up processes"""
        if self.cleanup_triggered:
            return
        self.cleanup_triggered = True

        self.logger.info("开始清理进程...")

        # Stop message monitoring
        if self.message_monitor:
            self.message_monitor.stop_monitoring()

        # Terminate bag process
        if self.bag_process and self._is_bag_running():
            try:
                os.killpg(os.getpgid(self.bag_process.pid), signal.SIGTERM)
                try:
                    self.bag_process.wait(timeout=3)
                    self.logger.info("Bag播放进程已正常终止")
                except subprocess.TimeoutExpired:
                    os.killpg(os.getpgid(self.bag_process.pid), signal.SIGKILL)
                    self.logger.info("Bag播放进程已强制终止")
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"终止Bag播放进程时发生错误: {e}")

        # Terminate launch process
        if self.launch_process and self._is_launch_running():
            try:
                # Send SIGTERM to the entire process group
                os.killpg(os.getpgid(self.launch_process.pid), signal.SIGTERM)

                # Wait for process to end
                try:
                    self.launch_process.wait(timeout=3)
                    self.logger.info("Launch进程已正常终止")
                except subprocess.TimeoutExpired:
                    # If not ended after 5 seconds, force kill
                    os.killpg(os.getpgid(self.launch_process.pid), signal.SIGKILL)
                    self.logger.info("Launch进程已强制终止")

            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"终止launch进程时发生错误: {e}")

        # Clean up map_saver processes through MapSaver
        if hasattr(self, 'map_saver') and self.map_saver:
            self.map_saver.cleanup_processes()

        self.logger.info("进程清理完成")

    def _shutdown_ros_node(self):
        """Shutdown ROS node properly"""
        try:
            self.logger.info("正在关闭ROS节点...")
            RosBridge.shutdown()
            self.logger.info("ROS节点已关闭")
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"关闭ROS节点时发生错误: {e}")

    def _force_exit_process(self):
        """Force exit the current process and related ROS processes"""
        try:
            self.logger.info("强制退出相关进程...")

            # Get the filename of the current Python script (without path and extension)
            current_script_name = os.path.splitext(os.path.basename(__file__))[0]

            # Kill any remaining processes with the current script name
            subprocess.run(["pkill", "-f", current_script_name],
                           capture_output=True, check=False)

            # Give a moment for processes to clean up
            time.sleep(0.5)

            self.logger.info(f"进程强制退出完成 (基于进程名: {current_script_name})")
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"强制退出进程时发生错误: {e}")

    def _auto_exit(self):
        """Auto exit after completing bag playback"""
        try:
            self.logger.info("自动退出程序...")
            self.cleanup()
            self._shutdown_ros_node()
            # TODO(popshzhang): Force exit the process using one very inelegant strategy
            # self._force_exit_process()

            # Exit the program
            os._exit(0)
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"自动退出时发生错误: {e}")
            os._exit(1)

    def _initialize_system(self):
        """Initialize the system and validate bag file if provided"""
        self.logger.info("=== Octomap 生成器已启动 ===")

        # Analyze bag file if provided
        if self.bag_file:
            if not self._get_bag_info():
                self.logger.error("Bag文件分析失败，退出")
                return False

        # Start launch file
        if not self.start_octomap_launch():
            self.logger.error("无法启动launch文件，退出")
            return False

        # Wait for launch to fully start
        time.sleep(1)
        return True

    def _run_with_bag_file(self):
        """Run the system with bag file playback"""
        # Initialize message monitoring if bag file is provided (must be in main thread)
        if not self._initialize_message_monitoring():
            self.logger.error("无法初始化消息监听，退出")
            return

        # Start bag playback if provided
        if not self._start_bag_playback():
            self.logger.error("无法启动Bag播放，退出")
            return

        try:
            self.logger.info("Bag播放中... 监控消息接收进度")

            # Monitor bag playback completion
            while self._is_bag_running() or \
                    (self.message_monitor and not self.message_monitor.is_playback_complete()):
                time.sleep(1)

                # Show progress periodically
                if self.message_monitor:
                    received, total = self.message_monitor.get_progress()
                    if received > 0 and received % max(1, total // 20) == 0:
                        progress = (received / total) * 100 if total > 0 else 0
                        self.logger.info(f"当前进度: {received}/{total} ({progress:.1f}%)")

            self.logger.info("Bag播放完成，开始自动保存地图...")

            # Auto save maps when bag playback is complete
            if not self._is_launch_running():
                self.logger.error("Launch进程未运行，无法保存2D地图")
                return
            self.map_saver.save_map(save_2d=True, save_3d=True)
            self.logger.info("地图保存完成!")

        except KeyboardInterrupt:
            self.logger.info("收到中断信号")
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Bag播放监控时发生错误: {e}")

    def _run_without_bag_file(self):
        """Run the system without bag file (real-time mode)"""
        try:
            self.logger.info("系统运行中... 按 CTRL+C 保存地图并退出")

            # Main loop - monitor launch process status
            while self._is_launch_running():
                time.sleep(1)

            self.logger.error("Launch进程意外终止")

        except KeyboardInterrupt:
            # This exception will be handled by signal_handler
            pass
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"运行时错误: {e}")

    def run(self):
        """Main run function"""
        # Initialize system and validate configuration
        if not self._initialize_system():
            return

        # Choose execution path based on whether bag file is provided
        if self.bag_file:
            self._run_with_bag_file()
        else:
            self._run_without_bag_file()

        # Trigger cleanup and exit
        self._auto_exit()


def check_octomap_server_package():
    """Check if ros-noetic-octomap-server package is installed"""
    try:
        result = subprocess.run(
            ["rospack", "find", "octomap_server"],
            capture_output=True,
            text=True,
            check=False
        )

        if result.returncode == 0:
            print(f"octomap_server package found at: {result.stdout.strip()}")
            return True

        print("ros-noetic-octomap-server package is not installed or not found")
        print("Please install it using: sudo apt-get install ros-noetic-octomap-server")
        return False

    except Exception as e:  # pylint: disable=broad-except
        print(f"Error checking octomap_server package: {e}")
        return False


def main():
    # # Initialize ROS node
    ros_node = RosBridge.init_node("OctomapGenerator")

    # Check if octomap_server package is installed
    if not check_octomap_server_package():
        print("Required octomap_server package not found, exiting")
        RosBridge.shutdown(ros_node)
        sys.exit(1)

    # OctomapGenerator will read parameters from ROS parameter server
    generator = OctomapGenerator(ros_node)
    generator.run()


if __name__ == "__main__":
    main()
