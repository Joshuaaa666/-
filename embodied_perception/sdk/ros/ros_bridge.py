import os
from typing import Any, Callable, List, Optional, Tuple


class RosBridge:
    # Handle the differences between ROS1 and ROS2

    @staticmethod
    def is_ros2() -> bool:
        return int(os.environ.get("ROS_VERSION", 1)) == 2

    @staticmethod
    def init_node(node_name: str, disable_signals: bool = False) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            rospy.init_node(node_name, disable_signals=disable_signals)
            return None
        else:
            import rclpy
            from rclpy.node import Node
            if not rclpy.ok():
                rclpy.init()
            return Node(node_name)

    @staticmethod
    def create_stop_handler():
        from embodied_perception.common.utils.stop_handler import StopHandler
        return StopHandler()

    @staticmethod
    def should_exit(stop_handler: Any = None) -> bool:
        if not RosBridge.is_ros2():
            import rospy
            return (stop_handler.should_stop() if stop_handler else False) or rospy.is_shutdown()
        else:
            import rclpy
            return (stop_handler.should_stop() if stop_handler else False) or not rclpy.ok()

    @staticmethod
    def create_publisher(node: Any, topic: str, msg_type: Any, queue_size: int = 10) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.Publisher(topic, msg_type, queue_size=queue_size)
        else:
            return node.create_publisher(msg_type, topic, queue_size)

    @staticmethod
    def create_subscription(node: Any, topic: str, msg_type: Any, callback: Callable,
                           queue_size: int = 10) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.Subscriber(topic, msg_type, callback, queue_size=queue_size)
        else:
            def ros2_callback_wrapper(msg):
                callback(msg)
            return node.create_subscription(msg_type, topic, ros2_callback_wrapper, queue_size)

    @staticmethod
    def create_service(node: Any, service_name: str, service_type: Any,
                      handler: Callable) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.Service(service_name, service_type, handler)
        else:
            return node.create_service(service_type, service_name, handler)

    @staticmethod
    def create_service_proxy(node: Any, service_name: str, service_type: Any) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.ServiceProxy(service_name, service_type)
        else:
            return node.create_client(service_type, service_name)

    @staticmethod
    def wait_for_service(node: Any, service_name: str, timeout_sec=20) -> Any:
        from embodied_perception.common.utils.colored_logger import ColoredLogger
        logger = ColoredLogger.get_logger(__name__)
        logger.warning(f"Waiting for service creation `{service_name}` with timeout in {timeout_sec} seconds")
        if not RosBridge.is_ros2():
            import rospy
            return rospy.wait_for_service(service_name, timeout=timeout_sec)
        else:
            client = node.create_client
            if hasattr(node, 'create_client'):
                return None
            else:
                client = node
            return client.wait_for_service(timeout_sec=timeout_sec)

    @staticmethod
    def service_exception() -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.ServiceException
        else:
            return Exception  # pylint: disable=broad-except

    @staticmethod
    def get_time(node: Any = None) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.Time.now()
        else:
            return node.get_clock().now().to_msg()

    @staticmethod
    def create_time_from_sec(seconds: float) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.Time.from_sec(seconds)
        else:
            from builtin_interfaces.msg import Time as TimeMsg
            seconds_int = int(seconds)
            nanoseconds = int((seconds - seconds_int) * 1e9)
            return TimeMsg(sec=seconds_int, nanosec=nanoseconds)

    @staticmethod
    def create_header(frame_id: str, stamp: Optional[Any] = None, node: Any = None) -> Any:
        if stamp is None:
            stamp = RosBridge.get_time(node)

        from std_msgs.msg import Header
        return Header(frame_id=frame_id, stamp=stamp)

    @staticmethod
    def create_tf_broadcaster(node: Any = None) -> Any:
        if not RosBridge.is_ros2():
            import tf
            return tf.TransformBroadcaster()
        else:
            from tf2_ros import TransformBroadcaster
            return TransformBroadcaster(node)

    @staticmethod
    def create_tf_listener(node: Any = None) -> Any:
        if not RosBridge.is_ros2():
            import tf
            return tf.TransformListener()
        else:
            from tf2_ros.buffer import Buffer
            from tf2_ros.transform_listener import TransformListener
            buffer = Buffer()
            listener = TransformListener(buffer, node)
            listener.buffer = buffer
            return listener

    @staticmethod
    def broadcast_transform(broadcaster: Any, translation: List[float], rotation: List[float],
                          timestamp: Any, child_frame: str, parent_frame: str) -> None:
        if not RosBridge.is_ros2():
            broadcaster.sendTransform(
                translation,
                rotation,
                timestamp,
                child_frame,
                parent_frame
            )
        else:
            from geometry_msgs.msg import TransformStamped
            transform_msg = TransformStamped()
            transform_msg.header.stamp = timestamp
            transform_msg.header.frame_id = parent_frame
            transform_msg.child_frame_id = child_frame

            transform_msg.transform.translation.x = translation[0]
            transform_msg.transform.translation.y = translation[1]
            transform_msg.transform.translation.z = translation[2]

            transform_msg.transform.rotation.x = rotation[0]
            transform_msg.transform.rotation.y = rotation[1]
            transform_msg.transform.rotation.z = rotation[2]
            transform_msg.transform.rotation.w = rotation[3]

            broadcaster.sendTransform(transform_msg)

    @staticmethod
    def lookup_transform(listener: Any, target_frame: str, source_frame: str,
                         time: Any, timeout: float) -> Tuple[List[float], List[float]]:

        if not RosBridge.is_ros2():
            import rospy
            listener.waitForTransform(target_frame, source_frame, time, rospy.Duration(timeout))
            trans, rot = listener.lookupTransform(target_frame, source_frame, time)
            return (list(trans), list(rot))
        else:
            from rclpy.duration import Duration
            duration = Duration(seconds=timeout)
            transform = listener.buffer.lookup_transform(
                target_frame,
                source_frame,
                time,
                timeout=duration
            )
            translation = [
                transform.transform.translation.x,
                transform.transform.translation.y,
                transform.transform.translation.z
            ]
            rotation = [
                transform.transform.rotation.x,
                transform.transform.rotation.y,
                transform.transform.rotation.z,
                transform.transform.rotation.w
            ]
            return (translation, rotation)

    @staticmethod
    def spin_once(node: Any = None, timeout_sec: float = 0.1) -> None:
        if not RosBridge.is_ros2():
            import rospy
            rospy.sleep(timeout_sec)
        else:
            import rclpy
            rclpy.spin_once(node, timeout_sec=timeout_sec)

    @staticmethod
    def spin(node: Any = None) -> None:
        if not RosBridge.is_ros2():
            import rospy
            rospy.spin()
        else:
            import rclpy
            rclpy.spin(node)

    @staticmethod
    def is_shutdown() -> bool:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.is_shutdown()
        else:
            import rclpy
            return not rclpy.ok()

    @staticmethod
    def sleep(duration: float) -> None:
        if not RosBridge.is_ros2():
            import rospy
            rospy.sleep(duration)
        else:
            import time
            time.sleep(duration)

    @staticmethod
    def log_info(msg: str, node: Any = None) -> None:
        if not RosBridge.is_ros2():
            import rospy
            rospy.loginfo(msg)
        else:
            node.get_logger().info(msg)

    @staticmethod
    def log_warn(msg: str, node: Any = None) -> None:
        if not RosBridge.is_ros2():
            import rospy
            rospy.logwarn(msg)
        else:
            node.get_logger().warn(msg)

    @staticmethod
    def log_error(msg: str, node: Any = None) -> None:
        if not RosBridge.is_ros2():
            import rospy
            rospy.logerr(msg)
        else:
            node.get_logger().error(msg)


    @staticmethod
    def quaternion_from_matrix(matrix: Any) -> Any:
        """Convert a 3x3 or 4x4 rotation matrix to a quaternion [x, y, z, w]."""
        if not RosBridge.is_ros2():
            from tf.transformations import quaternion_from_matrix
            return quaternion_from_matrix(matrix)
        else:
            from tf_transformations import quaternion_from_matrix
            return quaternion_from_matrix(matrix)

    @staticmethod
    def matrix_from_quaternion(quaternion: Any) -> Any:
        """Convert a quaternion [x, y, z, w] to a 3x3 rotation matrix."""
        if not RosBridge.is_ros2():
            from tf.transformations import quaternion_matrix
            return quaternion_matrix(quaternion)[:3, :3]
        else:
            from tf_transformations import quaternion_matrix
            return quaternion_matrix(quaternion)[:3, :3]

    @staticmethod
    def translation_matrix(translation_args: List[float]) -> Any:
        """Convert translation to matrix"""
        if not RosBridge.is_ros2():
            from tf.transformations import translation_matrix
            return translation_matrix(translation_args)
        else:
            from tf_transformations import translation_matrix
            return translation_matrix(translation_args)

    @staticmethod
    def get_tf_exceptions() -> Tuple[type, ...]:
        """Returns a tuple of TF exception classes based on ROS version."""
        if not RosBridge.is_ros2():
            import tf
            return (tf.LookupException, tf.ConnectivityException, tf.ExtrapolationException, tf.Exception)
        else:
            import tf2_ros
            return (tf2_ros.LookupException, tf2_ros.ConnectivityException, \
                tf2_ros.ExtrapolationException, tf2_ros.Exception)

    @staticmethod
    def call_service(service_proxy: Any, request: Any, node: Any = None) -> Any:

        if not RosBridge.is_ros2():
            return service_proxy(request)

        else:
            future = service_proxy.call_async(request)
            import rclpy
            while rclpy.ok():
                rclpy.spin_once(node, timeout_sec=0.1)
                if future.done():
                    break
            return future.result()

    @staticmethod
    def shutdown(node: Any = None, reason="") -> None:
        if not RosBridge.is_ros2():
            import rospy
            rospy.signal_shutdown(reason)
        else:
            if node is not None:
                node.destroy_node()
                import rclpy
                if rclpy.ok():
                    rclpy.shutdown()

    @staticmethod
    def get_param(param_name: str) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.get_param(param_name)
        else:
            raise NotImplementedError

    @staticmethod
    def create_rate(rate: float, node: Any = None) -> Any:
        if not RosBridge.is_ros2():
            import rospy
            return rospy.Rate(rate)
        else:
            return node.create_rate(rate)
