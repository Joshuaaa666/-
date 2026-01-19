import json
import os
import uuid
from embodied_perception.common.utils.colored_logger import ColoredLogger


def get_machine_id() -> str:
    """Retrieve the machine ID from /etc/machine-id or generate a random UUID.

    This function attempts to read the machine ID from the standard Linux file
    /etc/machine-id. If the file doesn't exist, isn't readable, or any error occurs,
    it falls back to generating a version 4 UUID.

    Returns:
        str: The machine ID (either from file or randomly generated UUID)

    Raises:
        OSError: If there are permission issues accessing the file (logged but handled)
        IOError: If there are issues reading the file (logged but handled)
    """
    file_path = '/opt/tairos/etc/machine-id'
    logger = ColoredLogger.get_logger(__name__)

    if not os.path.exists(file_path):
        logger.warning(f"Machine ID file not found at {file_path}, generating UUID")
        return str(uuid.uuid4())

    if not os.access(file_path, os.R_OK):
        logger.warning(f"No read permission for machine ID file {file_path}, generating UUID")
        return str(uuid.uuid4())

    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            machine_id = file.read().strip()
            if not machine_id:
                logger.warning("Machine ID file is empty, generating UUID")
                return str(uuid.uuid4())
            logger.debug(f"Successfully read machine ID: {machine_id}")
            return machine_id
    except (OSError, IOError) as e:
        logger.error(f"Error reading machine ID file: {str(e)}", exc_info=True)
        return str(uuid.uuid4())


def get_hardware_info():
    file_path = '/opt/tairos/etc/hardware_info'
    logger = ColoredLogger.get_logger(__name__)

    if not os.path.exists(file_path):
        logger.warning(f"hardware ID file not found at {file_path}, 请先在宿主机运行setup_hardware_info.sh")
        return {}, -1

    if not os.access(file_path, os.R_OK):
        logger.warning(f"No read permission for hardware ID file {file_path}")
        return {}, -2

    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            hardware = json.loads(file.read().strip())
            if not hardware:
                logger.warning("Machine ID file is empty, generating UUID")
                return str(uuid.uuid4())
            logger.debug(f"Successfully read hardware ID: {hardware}")
            return hardware, 0
    except (OSError, IOError) as e:
        logger.error(f"Error reading machine ID file: {str(e)}", exc_info=True)
        return {}, -2


if __name__ == "__main__":
    logger = ColoredLogger.get_logger(__name__)
    machine_id = get_machine_id()
    logger.info(f"Machine ID: {machine_id}")
    hardware, res = get_hardware_info()
    logger.info(f"hardware info: {hardware}, call res: {res}")
