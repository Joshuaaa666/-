import sys
import os
import getpass
import socket
from pathlib import Path
from typing import Optional
import yaml
from embodied_perception.common.utils.colored_logger import ColoredLogger


class ConfigLoader:
    @staticmethod
    def load(local_mode: Optional[bool] = None):
        client_config = {}
        override_prompt_classes = []
        # Load client config
        cur_dir = Path(__file__).parent.resolve()
        client_config_path = os.path.join(cur_dir, "../client_configs/client_config.yaml")
        logger = ColoredLogger.get_logger(__name__)
        logger.info(f"Loading client config: {client_config_path}")

        with open(client_config_path, 'r') as file:
            client_config = yaml.safe_load(file)

        # Load prompt classes
        if client_config['prompt_classes_file_name'] != "":
            prompt_path = os.path.join(cur_dir, "../client_configs", client_config['prompt_classes_file_name'])
            try:
                with open(prompt_path, 'r') as f:
                    override_prompt_classes = yaml.safe_load(f)['prompt_classes']
            except (FileNotFoundError, yaml.YAMLError, IOError) as e:
                sys.exit(f"Error loading prompt classes file: {str(e)}")

        # Override local mode
        if local_mode is not None:
            client_config['local_mode'] = local_mode

        if client_config['robot_name'] == '':
            username = getpass.getuser()
            hostname = socket.gethostname()
            client_config['robot_name'] = f"{username}@{hostname}"
            logger.info(f"Robot name is empty, set to {client_config['robot_name']}")

        return client_config, override_prompt_classes

    @staticmethod
    def load_robot_config(robot_config_path: str, robot_id: Optional[str] = ''):
        if not robot_config_path:
            raise Exception('Config path is empty')
        if Path(robot_config_path).stem.endswith('prebuilt') and robot_id != '':
            ColoredLogger.warning(f"robot_id of prebuilt scene graph shouldn't be overrided")

        with open(robot_config_path, 'r') as file:
            robot_config = yaml.safe_load(file)
        # Override robot id
        if robot_id != '':
            robot_config['robot_id'] = robot_id
        return robot_config
