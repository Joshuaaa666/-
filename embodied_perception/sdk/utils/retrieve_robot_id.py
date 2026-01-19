import requests
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.tools.machine_id import get_machine_id, get_hardware_info


def retrieve_robot_id(client_config):
    logger = ColoredLogger.get_logger(__name__)
    hardware, ret = get_hardware_info()
    if ret != 0:
        logger.error(f"Get hardware id failed, ret: {ret}")
        return None, -1
    payload = {"src_id": get_machine_id(),
               "name": client_config['robot_name'],
               "manufacturer": "",
               "device_model": "",
               "cpu_id": hardware.get("cpu_id", ""),
               "motherboard_id": hardware.get("board_serial", ""),
               "mac_addrs": hardware.get("mac_addresses", ""),
               }
    headers = {
        "Authorization": "Bearer " + client_config['cloud_algo_token'],
    }
    logger.info(f"Retrieving robot id with token: {client_config['cloud_algo_token']}")

    proxies = None
    if 'socks5_proxy' in client_config and client_config['socks5_proxy']:
        proxies = {
            "http": client_config['socks5_proxy'],
            "https": client_config['socks5_proxy'],
        }

    try:
        response = requests.post(
                client_config['cloud_algo_url'] + "/robot/gen_robotid",
                json=payload,
                headers=headers,
                verify=True,
                timeout=20,
                proxies=proxies
        )
        response_dict = response.json()

        # Check response
        if response.status_code == 200 and response_dict['code'] == 0:
            logger.info("Request retrieve_robot_id ok")
            return response_dict, 0
        else:
            logger.error(f"Request retrieve_robot_id failed, status: {response.status_code}, "
                f"code: {response_dict['code']}, msg: {response_dict['msg']}")
            return None, -1
    except requests.exceptions.RequestException as e:
        logger.error(f"Request retrieve_robot_id exception: {str(e)}")
        return None, -2

if __name__ == "__main__":
    import yaml
    import argparse
    parser = argparse.ArgumentParser(
        description="Retrieve robot id from cloud algo server"
    )
    parser.add_argument("-c", "--client_config_path", required=True, help="Path to client_config.yaml")
    args = parser.parse_args()
    try:
        with open(args.client_config_path, 'r') as f:
            client_config = yaml.safe_load(f)
    except (FileNotFoundError, yaml.YAMLError, IOError) as e:
        sys.exit(f"Error loading prompt classes file: {str(e)}")
    rsp, code = retrieve_robot_id(client_config)
    if code != 0:
        exit(code)
    print(rsp)
    exit(0)
