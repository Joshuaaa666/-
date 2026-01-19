import sys
import time
import json
import os
from pathlib import Path
from enum import Enum
import xml.etree.ElementTree as ET
from explorer.explorer import QcloudExplorer
from embodied_perception.common.utils.stop_handler import StopHandler

G_REPORT_RES = False
G_PACKET_ID = 0
G_PUB_ACK = False
PRODUCT_ID = None
DEVICE_NAME = None

LOGGER = None
QCLOUD = None


class OtaContextData:
    def __init__(self):
        self.file_size = 0
        self.version = None
        self.file_path = None
        self.info_file_path = None
        self.remote_version = None
        self.local_version = None
        self.download_size = 0


class OtaCmdType(Enum):
    IOT_OTAG_FETCHED_SIZE = 0
    IOT_OTAG_FILE_SIZE = 1
    IOT_OTAG_MD5SUM = 2
    IOT_OTAG_VERSION = 3
    IOT_OTAG_CHECK_FIRMWARE = 4


def on_connect(flags, rc, userdata):
    LOGGER.debug("%s:flags:%d,rc:%d,userdata:%s" % (
        sys._getframe().f_code.co_name, flags, rc, userdata))
    pass


def on_disconnect(rc, userdata):
    LOGGER.debug("%s:rc:%d,userdata:%s" % (
        sys._getframe().f_code.co_name, rc, userdata))
    pass


def on_message(topic, payload, qos, userdata):
    LOGGER.debug("%s:topic:%s,payload:%s,qos:%s,userdata:%s" % (
        sys._getframe().f_code.co_name, topic, payload, qos, userdata))
    pass


def on_publish(mid, userdata):
    global G_PACKET_ID
    if G_PACKET_ID == mid:
        global G_PUB_ACK
        G_PUB_ACK = True
        LOGGER.debug("publish ack id %d" % G_PACKET_ID)
    pass


def on_subscribe(granted_qos, mid, userdata):
    LOGGER.debug("%s:mid:%d,granted_qos:%s,userdata:%s" % (
        sys._getframe().f_code.co_name, mid, granted_qos, userdata))
    pass


def on_unsubscribe(mid, userdata):
    LOGGER.debug("%s:mid:%d,userdata:%s" % (
        sys._getframe().f_code.co_name, mid, userdata))
    pass


def on_ota_report(topic, qos, payload, userdata):
    LOGGER.debug("%s:payload:%s,userdata:%s" % (
        sys._getframe().f_code.co_name, payload, userdata))
    code = payload["result_code"]
    if code == 0:
        global G_REPORT_RES
        G_REPORT_RES = True
    pass


def update_version(xml_file, new_version):
    """Update version in XML file."""
    tree = ET.parse(xml_file)
    root = tree.getroot()

    version_elem = root.find('version')
    if version_elem is None:
        version_elem = ET.Element('version')
        root.append(version_elem)

    version_elem.text = new_version
    tree.write(xml_file, encoding='utf-8', xml_declaration=True)


def _get_package_file():
    """Recursively search for package.xml file starting from current or specified directory upwards"""
    current_dir = Path(__file__).parent.resolve()

    while True:
        # Check if package.xml exists in current directory
        target_path = os.path.join(current_dir, 'package.xml')
        if os.path.isfile(target_path):
            return target_path

        # Stop when reaching root directory
        parent_dir = os.path.dirname(current_dir)
        if parent_dir == current_dir:
            break  # Reached root without finding file

        current_dir = parent_dir  # Move up one directory level

    return None  # File not found


def get_version_from_xml(xml_file):
    """Get version from XML file."""
    tree = ET.parse(xml_file)
    root = tree.getroot()

    version_elem = root.find('version')
    if version_elem is not None:
        return version_elem.text
    return None


def _get_local_fw_running_version():
    """Get local firmware version."""
    package_file = _get_package_file()

    return get_version_from_xml(package_file)


def _get_local_fw_info(ota_cxt):
    """Get local firmware info."""
    if ota_cxt.info_file_path is None:
        LOGGER.error("file name is none")
        return 0
    if not os.path.exists(ota_cxt.info_file_path):
        LOGGER.error("info file not exists")
        return 0

    with open(ota_cxt.info_file_path, "r") as f:
        buf = f.read()
        if len(buf) > 0:
            file_buf = json.loads(buf)
            version = file_buf["version"]
            download_size = file_buf["downloaded_size"]
            if version is not None:
                ota_cxt.local_version = version
            if download_size > 0:
                return download_size
    return 0


def _cal_exist_fw_md5(ota_cxt):
    """Calculate MD5 of existing firmware."""
    if ota_cxt.file_path is None:
        LOGGER.error("file name is none")
        return -1

    global PRODUCT_ID
    global DEVICE_NAME
    total_read = 0
    QCLOUD.otaResetMd5(PRODUCT_ID, DEVICE_NAME)
    size = ota_cxt.download_size
    with open(ota_cxt.file_path, "rb") as f:
        while size > 0:
            rlen = 5000 if size > 5000 else size
            buf = f.read(rlen)
            if buf == "":
                break
            QCLOUD.otaMd5Update(PRODUCT_ID, DEVICE_NAME, buf)
            size -= rlen
            total_read += rlen
    LOGGER.debug("total read:%d" % total_read)
    return 0


def _update_fw_downloaded_size(ota_cxt):
    """Update downloaded firmware size."""
    local_size = _get_local_fw_info(ota_cxt)
    LOGGER.debug("local_size:%d,local_ver:%s,re_ver:%s" % (
        local_size, ota_cxt.local_version, ota_cxt.remote_version))
    if ((ota_cxt.local_version != ota_cxt.remote_version)
            or (ota_cxt.download_size > ota_cxt.file_size)):
        ota_cxt.download_size = 0
        return 0
    ota_cxt.download_size = local_size
    rc = _cal_exist_fw_md5(ota_cxt)
    if rc != 0:
        LOGGER.error("cal md5 error")
        os.remove(ota_cxt.info_file_path)
        ota_cxt.download_size = 0
        return 0
    return local_size


def _save_fw_data_to_file(ota_cxt, buf, buf_len):
    """Save firmware data to file."""
    if ota_cxt.file_path is None:
        LOGGER.error("file name is none")
        return -1

    mode = "ab+" if ota_cxt.download_size > 0 else "wb+"
    with open(ota_cxt.file_path, mode) as f:
        f.seek(ota_cxt.download_size, 0)
        wr_len = f.write(buf)
        if wr_len != buf_len:
            LOGGER.error('write size error')
            return -1
        f.flush()
    return 0


def _update_local_fw_info(ota_cxt):
    """Update local firmware info."""
    data_format = '{"%s":"%s", "%s":%d}'
    data = data_format % (
        "version", ota_cxt.remote_version, "downloaded_size", ota_cxt.download_size)
    with open(ota_cxt.info_file_path, "w") as f:
        wr_len = f.write(data)
        if wr_len != len(data):
            return -1
    return 0


def _wait_for_pub_ack(packet_id):
    """Wait for publish acknowledgement."""
    wait_cnt = 10

    global G_PACKET_ID
    G_PACKET_ID = packet_id

    global G_PUB_ACK
    while not G_PUB_ACK:
        LOGGER.debug("wait for ack...")
        time.sleep(0.5)
        if wait_cnt == 0:
            LOGGER.error("wait report pub ack timeout!")
            break
        wait_cnt -= 1
    G_PUB_ACK = False


def _board_upgrade(fw_path):
    """Upgrade board firmware."""
    LOGGER.debug("burning firmware...")
    return 0


def example_ota(device_file_name):
    """Example OTA implementation."""
    global LOGGER
    global QCLOUD
    QCLOUD = QcloudExplorer(device_file=device_file_name, tls=False)
    LOGGER = QCLOUD.logInit(
        QCLOUD.LoggerLevel.DEBUG, "ota.log", 1024 * 1024 * 10, 5, enable=True)

    LOGGER.debug("\033[1;36m ota test start...\033[0m")

    global PRODUCT_ID
    global DEVICE_NAME
    PRODUCT_ID = QCLOUD.getProductID()
    DEVICE_NAME = QCLOUD.getDeviceName()

    QCLOUD.registerMqttCallback(
        on_connect, on_disconnect, on_message, on_publish,
        on_subscribe, on_unsubscribe)
    QCLOUD.connect()

    stop_handler = StopHandler()
    count = 0
    while not stop_handler.should_stop():
        if QCLOUD.isMqttConnected():
            break
        else:
            if count >= 3:
                LOGGER.error("\033[1;31m ota test fail...\033[0m")
                return False
            time.sleep(1)
            count += 1

    QCLOUD.otaInit(PRODUCT_ID, DEVICE_NAME, on_ota_report)

    cnt = 0
    while not stop_handler.should_stop():
        if not QCLOUD.isMqttConnected():
            if cnt >= 10:
                LOGGER.error("mqtt disconnect")
                break
            time.sleep(1)
            cnt += 1
            continue
        cnt = 0

        upgrade_fetch_success = True
        ota_cxt = OtaContextData()

        QCLOUD.otaReportVersion(
            PRODUCT_ID, DEVICE_NAME, _get_local_fw_running_version())
        time.sleep(1)

        global G_REPORT_RES
        if G_REPORT_RES:
            download_finished = False
            while not download_finished and not stop_handler.should_stop():
                LOGGER.debug("wait for ota upgrade command")
                if QCLOUD.otaIsFetching(PRODUCT_ID, DEVICE_NAME):
                    file_size, state = QCLOUD.otaIoctlNumber(
                        PRODUCT_ID, DEVICE_NAME, OtaCmdType.IOT_OTAG_FILE_SIZE)
                    if state == "success":
                        ota_cxt.file_size = file_size
                    else:
                        LOGGER.error("ota_ioctl_number failed")
                        break

                    version, state = QCLOUD.otaIoctlString(
                        PRODUCT_ID, DEVICE_NAME, OtaCmdType.IOT_OTAG_VERSION, 32)
                    if state == "success":
                        ota_cxt.remote_version = version

                    ota_cxt.file_path = "./embodied_perception_sdk_%s.zip" % (
                        ota_cxt.remote_version)
                    ota_cxt.info_file_path = "./embodied_perception_sdk_%s.json" % (
                        ota_cxt.remote_version)

                    _update_fw_downloaded_size(ota_cxt)

                    rc = QCLOUD.otaDownloadStart(
                        PRODUCT_ID, DEVICE_NAME, ota_cxt.download_size, ota_cxt.file_size)
                    if rc != 0:
                        upgrade_fetch_success = False
                        break

                    while not QCLOUD.otaIsFetchFinished(PRODUCT_ID, DEVICE_NAME) and not stop_handler.should_stop():
                        buf, rv_len = QCLOUD.otaFetchYield(
                            PRODUCT_ID, DEVICE_NAME, 5000)
                        if rv_len > 0:
                            rc = _save_fw_data_to_file(ota_cxt, buf, rv_len)
                            if rc != 0:
                                LOGGER.error("save data to file fail")
                                upgrade_fetch_success = False
                                break
                        elif rv_len < 0:
                            LOGGER.error("download fail rc:%d" % rv_len)
                            upgrade_fetch_success = False
                            break

                        fetched_size, state = QCLOUD.otaIoctlNumber(
                            PRODUCT_ID, DEVICE_NAME, OtaCmdType.IOT_OTAG_FETCHED_SIZE)
                        if state == "success":
                            ota_cxt.download_size = fetched_size
                        else:
                            break

                        rc = _update_local_fw_info(ota_cxt)
                        if rc != 0:
                            LOGGER.error("update local fw info error")

                    if upgrade_fetch_success:
                        os.remove(ota_cxt.info_file_path)
                        firmware_valid, state = QCLOUD.otaIoctlNumber(
                            PRODUCT_ID, DEVICE_NAME, OtaCmdType.IOT_OTAG_CHECK_FIRMWARE)
                        if firmware_valid == 0:
                            LOGGER.debug("The firmware download success")
                            upgrade_fetch_success = True
                            cur_dir = Path(__file__).parent.resolve()
                            package_file = os.path.join(cur_dir, "../package.xml")
                            update_version(package_file, ota_cxt.remote_version)
                        else:
                            LOGGER.error(
                                "The firmware is invalid,state:%s" % state)
                            upgrade_fetch_success = False

                    download_finished = True

                if not download_finished:
                    time.sleep(1)

            _board_upgrade(ota_cxt.file_path)

            packet_id = 0
            if upgrade_fetch_success:
                rc, packet_id = QCLOUD.otaReportUpgradeSuccess(
                    PRODUCT_ID, DEVICE_NAME, None)
            else:
                rc, packet_id = QCLOUD.otaReportUpgradeFail(
                    PRODUCT_ID, DEVICE_NAME, None)
            if rc == 0:
                _wait_for_pub_ack(packet_id)

        G_REPORT_RES = False
        time.sleep(2)

    LOGGER.debug("\033[1;36m ota test success...\033[0m")
    return True


def ota(device):
    """Handle OTA process for a device."""
    device_info = {
        "auth_mode": "KEY",
        "productId": device.get('tc_product_id'),
        "productSecret": "",
        "deviceName": device.get('device_id'),
        "key_deviceinfo": {
            "deviceSecret": device.get('tc_device_psk'),
        },
        "cert_deviceinfo": {
            "devCaFile": "",
            "devCertFile": "",
            "devPrivateKeyFile": "",
        },
        "subDev": {
            "subdev_num": 3,
            "subdev_list": [
                {"sub_productId": "", "sub_devName": ""},
                {"sub_productId": "", "sub_devName": ""},
                {"sub_productId": "", "sub_devName": ""},
            ]
        },
        "region": "china",
    }
    device_file_name = 'device_info.json'
    with open(device_file_name, 'w') as f:
        f.write(json.dumps(device_info))
    example_ota(device_file_name)


if __name__ == '__main__':
    device_file_name = sys.argv[1]
    example_ota(device_file_name)
