import base64
import os
import argparse
import pickle
import json
import requests
import cv2
import numpy as np
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.common.utils.data_pack import convert_base64_to_bytes, unpack
from embodied_perception.common.utils.query_content_type import QueryContentType


class HttpClient:
    def create(self, robot_config: dict, client_config: dict, override_prompt_classes: list):
        """
        Initializes the HTTP client with the given robot and client configurations.

        Args:
            robot_config (dict): Configuration dictionary containing robot settings, including 'robot_id',
                                'camera_params', and perception settings.
            client_config (dict): Configuration dictionary containing client settings, including URLs and tokens
                                required for cloud algorithm interactions.

        Returns:
            tuple: A tuple containing the response text and response status code from the initialization request.

        Raises:
            requests.exceptions.RequestException: If there is an issue with the HTTP request.
            base64.binascii.Error: If there is an error decoding the base64-encoded content.
            json.JSONDecodeError: If there is an error decoding the JSON content.
        """
        self.logger = ColoredLogger.get_logger(__name__)
        robot_id = robot_config.get("robot_id")
        camera_params = robot_config.get("camera_params")
        enable_attr_building = robot_config.get('perception').get('enable_attr_building')

        local_mode = client_config['local_mode']
        self.algo_url = client_config['local_algo_url'] if local_mode else client_config['cloud_algo_url']
        self.cloud_post_init_path = client_config['cloud_post_init_path']
        self.cloud_post_send_env_path = client_config['cloud_post_send_env_path']
        self.cloud_post_query_path = client_config['cloud_post_query_path']
        self.cloud_post_human_interact_path = client_config['cloud_post_human_interact_path']

        self.headers = {
            "Authorization": "Bearer " + client_config['cloud_algo_token'],
        }
        self.robot_id = robot_id
        content = base64.b64encode(json.dumps(camera_params).encode('utf-8')).decode('utf-8')
        payload = {
            "robot_id": robot_id,
            "model": "",
            "type": "rgbd",
            "content": content,
            "reset_scene": robot_config['reset_scene'],
            "enable_attrs": enable_attr_building,
            "override_prompt_classes": override_prompt_classes,
        }

        try:
            # Send POST request(verify=True for SSL verification)
            response = requests.post(
                self.algo_url + self.cloud_post_init_path,
                json=payload,
                headers=self.headers,
                verify=True,
                timeout=20
            )
            response_dict = response.json()

            # Check response
            if response.status_code == 200 and response_dict['code'] == 0:
                self.logger.info("Request init ok")
            else:
                self.logger.error(f"Request init failed, status: {response.status_code}, "
                    f"code: {response_dict['code']}, msg: {response_dict['msg']}")

        except requests.exceptions.RequestException as e:
            self.logger.error(f"Request init exception: {str(e)}")
            return f"Request init exception: {str(e)}", -1

        try:
            decoded_content = base64.b64decode(payload["content"]).decode('utf-8')
            self.logger.info("\nContent :")
            self.logger.info(decoded_content)
        except (base64.binascii.Error, UnicodeDecodeError) as e:
            self.logger.error(f"Base64 decode failed: {str(e)}")
        except json.JSONDecodeError as e:
            self.logger.error(f"JSON decode failed: {str(e)}")
        return response.text, response.status_code

    def send_env(self, observation, start_attr_building, enable_graph_building):
        """
        Sends environment data to the cloud algorithm.

        Args:
            observation (dict): Environment data from the robot, containing "color_image", "depth_image", "camera_pose",
                                "frame_idx", and "timestamp" keys.
            start_attr_building (bool): Flag indicating whether to start attribute building.
            enable_graph_building (bool): Flag indicating whether to start graph building.

        Returns:
            tuple: A tuple containing the response text and response status code from the request.

        Raises:
            requests.exceptions.RequestException: If there is an issue with the HTTP request.
        """
        payload = {
            "robot_id": self.robot_id,
        }
        # Check if observation is valid
        if observation is not None and observation['color_image'] is not None \
                and observation['depth_image'] is not None and \
                    observation['camera_pose'] is not None:
            color_image = observation["color_image"]
            depth_image = observation["depth_image"]
            camera_pose = observation["camera_pose"]
            frame_idx = observation["frame_idx"]
            timestamp = observation["timestamp"]

            buffer = cv2.imencode('.jpg', color_image)[1]
            color_base64str = base64.b64encode(buffer).decode('utf-8')

            if depth_image.dtype == np.float32:
                depth_image = (depth_image * 1000).astype(np.uint16)
            elif depth_image.dtype != np.uint16:
                self.logger.error(f"Depth image dtype not supported: {depth_image.dtype}")
                return '', -1
            buffer = cv2.imencode('.png', depth_image)[1]
            depth_base64str = base64.b64encode(buffer).decode('utf-8')

            payload["data_list"] = ["pose", "sensor_data"]
            payload["pose"] = {
                "ts": str(timestamp),
                "link": "imu_0",
                "current_pose": camera_pose.tolist()
            }
            payload["sensor_data"] = [
                {
                    "id": "rgb_0",
                    "type": "rgb",
                    "idx": str(frame_idx),
                    "ts": str(timestamp),
                    "format": "jpeg",
                    "data": color_base64str
                },
                {
                    "id": "depth_0",
                    "type": "depth",
                    "idx": str(frame_idx),
                    "ts": str(timestamp),
                    "format": "png",
                    "data": depth_base64str
                }
            ]
        if enable_graph_building is not None:
            payload["enable_graph_building"] = enable_graph_building
        try:
            response = requests.post(
                self.algo_url + self.cloud_post_send_env_path,
                json=payload,
                headers=self.headers,
                verify=True,
                timeout=10
            )
            response_dict = response.json()

            # Check response
            if not (response.status_code == 200 and response_dict['code'] == 0):
                self.logger.error(f"Request send env failed, status: {response.status_code}, "
                    f"code: {response_dict['code']}, msg: {response_dict['msg']}")

        except requests.exceptions.RequestException as e:
            msg = f"Request send env exception: {str(e)}"
            self.logger.error(msg)
            response_dict = {"code": -1, "msg": msg}
            return json.dumps(response_dict), -1
        return response.text, response.status_code

    def query(self, enable_pointcloud: bool, text_prompt: str, image_prompt: np.ndarray = None):
        """
        Sends a query request to the cloud algorithm with the specified text and image prompts.

        Args:
            enable_pointcloud (bool): Flag indicating whether to enable pointcloud processing in the query.
            text_prompt (str): The text prompt for the query.
            image_prompt (np.ndarray, optional): An image array to be used as a prompt in the query.
                If provided, the image is encoded to JPEG format and included in the payload.

        Returns:
            tuple: A tuple containing the response text and response status code from the query request.

        Raises:
            requests.exceptions.RequestException: If there is an issue with the HTTP request.
        """

        color_base64str = ''
        if image_prompt is not None:
            buffer = cv2.imencode('.jpg', image_prompt)[1]
            color_base64str = base64.b64encode(buffer).decode('utf-8')

        payload = {
            "robot_id": self.robot_id,
            "text_prompt": text_prompt,
            "image_prompt": {
                "format": "jpeg",
                "data": color_base64str
            },
            "enable_pointcloud": enable_pointcloud
        }
        # TODO(victorscsu): Add graph query content
        payload["graph_query_content"] = [{QueryContentType.nearest_nav_point: [0, 0, 0]}]

        try:
            response = requests.post(
                self.algo_url + self.cloud_post_query_path,
                json=payload,
                headers=self.headers,
                verify=True,
                timeout=30
            )
            response_dict = response.json()

            # Check response
            if response.status_code == 200 and response_dict['code'] == 0:
                self.logger.info("Request query ok")
            else:
                self.logger.error(f"Request query failed, status: {response.status_code}, "
                    f"code: {response_dict['code']}, msg: {response_dict['msg']}")

        except requests.exceptions.RequestException as e:
            msg = f"Request query exception: {str(e)}"
            self.logger.error(msg)
            response_dict = {"code": -1, "msg": msg}
            return json.dumps(response_dict), -1

        return response.text, response.status_code

    def human_interact(self, text_prompt: str, image_prompt: np.ndarray = None):
        """
        Sends an human interact request to the cloud algorithm with the specified text and image prompts.

        Args:
            text_prompt (str): The text prompt for the human interact request.
            image_prompt (np.ndarray, optional): An image array to be used as a prompt in the human interact request.
                If provided, the image is encoded to JPEG format and included in the payload.

        Returns:
            tuple: A tuple containing the response text and response status code from the human interact request.

        Raises:
            requests.exceptions.RequestException: If there is an issue with the HTTP request.
        """

        color_base64str = ''
        if image_prompt is not None:
            buffer = cv2.imencode('.jpg', image_prompt)[1]
            color_base64str = base64.b64encode(buffer).decode('utf-8')

        payload = {
            "robot_id": self.robot_id,
            "text_prompt": text_prompt,
            "image_prompt": {
                "format": "jpeg",
                "data": color_base64str
            }
        }

        try:
            response = requests.post(
                self.algo_url + self.cloud_post_human_interact_path,
                json=payload,
                headers=self.headers,
                verify=True,
                timeout=30
            )
            response_dict = response.json()

            # Check response
            if response.status_code == 200 and response_dict['code'] == 0:
                self.logger.info("Request human interact ok")
            else:
                self.logger.error(f"Request human interact failed, status: {response.status_code}, "
                    f"code: {response_dict['code']}, msg: {response_dict['msg']}")

        except requests.exceptions.RequestException as e:
            msg = f"Request human interact exception: {str(e)}"
            self.logger.error(msg)
            response_dict = {"code": -1, "msg": msg}
            return json.dumps(response_dict), -1

        return response.text, response.status_code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Scene Graph Demo')
    parser.add_argument('--input_dir', type=str, required=True,
                      help='Directory path to saved offline dataset')
    args = parser.parse_args()
    input_dir = args.input_dir
    if not input_dir == '':
        assert(os.path.exists(input_dir), f"Input directory {input_dir} does not exist")
    obs_path = os.path.join(input_dir, f"calibration.pkl")
    with open(obs_path, 'rb') as f:
        calibration = pickle.load(f)
    frame_indices = []
    for filename in os.listdir(input_dir):
        if 'vis' not in filename and filename.startswith('obs_') and filename.endswith('.pkl'):
            index = int(filename.replace('obs_', '').replace('.pkl', ''))
            frame_indices.append(index)
    frame_indices.sort()
    camera_params = {
        "camera_name": "ai2thor",
        "fov": calibration.fov,
        "width": calibration.screen_width,
        "height": calibration.screen_height
    }
    http_client = HttpClient(robot_id="my_robot", camera_params=camera_params)
    for idx in frame_indices:
        # load observation
        obs_path = os.path.join(input_dir, f"obs_{idx:06d}.pkl")
        with open(obs_path, 'rb') as f:
            obs = pickle.load(f)
        http_client.send_env(obs)
        response_text, response_status = http_client.query("", None)
        response_dict = json.loads(response_text)
        if response_status != 200 or response_dict['code'] != 0:
            continue
        nodes_str = response_dict['graph']['nodes']
        json_dict = {}
        if nodes_str != '':
            nodes_str = convert_base64_to_bytes(nodes_str)
            json_dict = unpack(nodes_str)

        from embodied_perception.cloud.hierarchical_graph.hierarchical_graph import HierarchicalGraph
        hierarchical_graph = HierarchicalGraph.deserialize(json_dict)
        if hierarchical_graph is not None:
            _ = hierarchical_graph.serialize.serialize_graph(save_to_file=False)
