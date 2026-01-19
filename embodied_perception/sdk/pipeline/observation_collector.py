from typing import Any, Optional
import cv2
import numpy as np
from cv_bridge import CvBridge
from embodied_perception.common.utils.stop_handler import StopHandler
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.sdk.utils.config_loader import ConfigLoader
from embodied_perception.sdk.ros.ros_messages import RosMessages


PRINT_PERIOD = 50


class ObservationCollector:
    def __init__(self, client_config: dict, node: Optional[Any] = None, stop_handler=None):
        """
        Initialize an ObservationCollector that subscribes to a KinectImages topic and buffers the latest
        image pair. The buffer is accessed by calling get_latest_images().

        Args:
            client_config (dict): A dictionary with config values for the client.
            node (Optional[Any]): The ROS node to use for subscriptions, or None to create a new one.
        """
        self.node = node

        self.world_frame = client_config['world_frame']
        self.rgb_camera_frame = client_config['rgb_camera_frame']

        # TF listener for camera pose
        self.tf_listener = RosBridge.create_tf_listener(node)
        self.bridge = CvBridge()
        self.latest_images = None

        RosBridge.create_subscription(
            self.node,
            'perception/rgbd_images',
            RosMessages.KinectImages,
            self.image_callback,
            queue_size=20
        )
        self.frame_idx = 0
        self.logger = ColoredLogger.get_logger(__name__)
        if stop_handler is None:
            self.stop_handler = RosBridge.create_stop_handler()
        else:
            self.stop_handler = stop_handler

    def image_callback(self, msg):
        """Callback for KinectImages message. Assumes BGR color space image"""
        # Decode color image (JPEG)
        color_img = self.bridge.compressed_imgmsg_to_cv2(msg.color_image)
        # TODO(victorscsu): Maybe use configurable color space?
        # Convert BGR to RGB
        color_img = cv2.cvtColor(color_img, cv2.COLOR_BGR2RGB)

        # Decode depth image (PNG) and convert back to meters
        if len(msg.depth_image.data) == 0:
            self.logger.warning("Depth image should not be empty")
            return
        depth_buffer = np.frombuffer(msg.depth_image.data, dtype=np.uint8)
        depth_img = cv2.imdecode(depth_buffer, cv2.IMREAD_ANYDEPTH)
        depth_img = depth_img.astype(np.float32) / 1000.0  # Convert mm to meters

        # with self.lock:
        self.latest_images = (color_img, depth_img, msg.header.stamp, self.frame_idx)
        self.frame_idx += 1

    def _transform_to_matrix(self, translation, rotation):
        """Convert translation and rotation to 4x4 numpy matrix"""
        if not RosBridge.is_ros2():
            from tf.transformations import quaternion_matrix, translation_matrix
            # Convert quaternion to rotation matrix
            rot_matrix = quaternion_matrix(rotation)
            # Create translation matrix
            trans_matrix = translation_matrix(translation)
        else:
            from tf_transformations import quaternion_matrix, translation_matrix
            # Convert quaternion to rotation matrix
            rot_matrix = quaternion_matrix(rotation)
            # Create translation matrix
            trans_matrix = translation_matrix(translation)
        # Combine rotation and translation
        return np.dot(trans_matrix, rot_matrix)

    def get_obs(self):
        # Get latest images
        if self.latest_images is None:
            return None
        color_image, depth_image, timestamp, frame_idx = self.latest_images[0].copy(), \
            self.latest_images[1].copy(), self.latest_images[2], self.latest_images[3]
        self.latest_images = None
        # Get camera pose from TF (color camera frame to world)
        try:
            # Get transform matrix from world to camera_color
            (trans, rot) = RosBridge.lookup_transform(
                self.tf_listener,
                self.world_frame,  # target frame
                self.rgb_camera_frame,  # source frame
                timestamp,  # get latest available transform
                timeout=0.2)

            # Convert to 4x4 RT matrix
            rt_matrix = self._transform_to_matrix(trans, rot)
        except RosBridge.get_tf_exceptions() as e:
            RosBridge.log_warn(f"TF lookup failed: {str(e)}", self.node)
            RosBridge.sleep(0.01)
            rt_matrix = None

        # with self.obs_lock:
        current_obs = {
            'color_image': color_image,
            'depth_image': depth_image,
            'camera_pose': rt_matrix,
            "frame_idx": frame_idx,
            'timestamp': str(self.get_timestamp_us(timestamp))
        }

        if frame_idx % PRINT_PERIOD == 0:
            self.logger.info(f"Frame idx: {frame_idx}, print every {PRINT_PERIOD} frames")
        return current_obs

    def get_timestamp_us(self, timestamp) -> int:
        if RosBridge.is_ros2():
            return (timestamp.sec * 1_000_000_000 + timestamp.nanosec) // 1_000
        else:
            return timestamp.to_nsec() // 1_000


if __name__ == '__main__':

    ros_bridge = RosBridge()
    ros_bridge.init_node('observation_collector')

    # Load client config
    client_config, _ = ConfigLoader.load()
    collector = ObservationCollector(client_config)
    handler = StopHandler()

    while not RosBridge.should_exit(handler):
        obs = collector.get_obs()
        if obs is not None:
            cv2.imshow('RealSense color_image', obs['color_image'])
            cv2.imshow('RealSense depth_image', obs['depth_image'] * 100)
            cv2.waitKey(10)
