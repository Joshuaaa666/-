#!/bin/bash

ROOT_DIR=/opt/tairos
if [ -f "$ROOT_DIR/etc/machine-id" ] && [ -f "$ROOT_DIR/etc/hardware_info" ]; then
  echo "Hardware info already exists at $ROOT_DIR/etc/machine-id and $ROOT_DIR/etc/hardware_info"
  exit 1
fi

OS=""
if [[ "$OSTYPE" == "darwin"* ]]; then
    OS="mac"
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    OS="linux"
else
    echo "Unsupported operating system: $OSTYPE"
    exit 1
fi

echo "Detected operating system: $OS"

if [ "$(id -u)" -ne 0 ]; then
    echo "Usage: sudo $0"
    exit 1
fi

# 创建目标目录
echo "📁 创建目录: $ROOT_DIR/etc"
mkdir -p "$ROOT_DIR/etc"

# Mac系统硬件信息获取函数
get_mac_board_serial() {
    echo "Getting board serial number on Mac..."
    board_serial=$(system_profiler SPHardwareDataType | grep "Serial Number" | awk -F': ' '{print $2}' | head -n 1)
    [ -z "$board_serial" ] && board_serial=""
    echo "Board Serial: $board_serial"
}

get_mac_cpu_id() {
    echo "Getting CPU ID on Mac..."
    cpu_id=$(sysctl -n machdep.cpu.brand_string 2>/dev/null | tr -d ' ')
    [ -z "$cpu_id" ] && cpu_id=""
    echo "CPU ID: $cpu_id"
}

get_mac_addresses() {
    echo "Getting MAC addresses on Mac..."
    mac_addresses=$(ifconfig | grep "ether" | awk '{print $2}' | grep -v '00:00:00:00:00:00' | sort | tr '\n' ' ')

    if [ -z "$mac_addresses" ]; then
        mac_addresses="[]"
    else
        # 转换为JSON数组格式
        mac_addresses="[\"$(echo $mac_addresses | sed 's/ /", "/g')\"]"
    fi
    echo "MAC Addresses: $mac_addresses"
}

generate_mac_machine_id() {
    echo "Generating machine-id on Mac..."
    # 使用uuidgen生成32位machine-id
    machine_id=$(uuidgen | tr -d '-' | tr '[:upper:]' '[:lower:]')
    echo "Machine ID: $machine_id"

    # 写入machine-id文件
    echo "$machine_id" > "$ROOT_DIR/etc/machine-id"
    echo "✅ 写入machine-id: $ROOT_DIR/etc/machine-id"
}

# Linux系统硬件信息获取函数
get_linux_board_serial() {
    echo "Getting board serial number on Linux..."
    board_serial=$(dmidecode -s baseboard-serial-number 2>/dev/null)
    [ -z "$board_serial" ] || [ "$board_serial" = "Not Applicable" ] && board_serial=""
    echo "Board Serial: $board_serial"
}

get_linux_cpu_id() {
    echo "Getting CPU ID on Linux..."
    cpu_id=$(dmidecode -t processor | grep -A 10 "Processor Information" | grep "ID" | awk -F': ' '{print $2}' | head -n 1 2>/dev/null | tr -d '[:space:]')
    [ -z "$cpu_id" ] && cpu_id=""
    echo "CPU ID: $cpu_id"
}

get_linux_mac_addresses() {
    echo "Getting MAC addresses on Linux..."
    mac_addresses=$(ip link show | awk '/link\/ether/ {print $2}' | grep -v '00:00:00:00:00:00' | sort | tr '\n' ' ')

    if [ -z "$mac_addresses" ]; then
        mac_addresses="[]"
    else
        # 转换为JSON数组格式
        mac_addresses="[\"$(echo $mac_addresses | sed 's/ /", "/g')\"]"
    fi
    echo "MAC Addresses: $mac_addresses"
}

generate_linux_machine_id() {
    echo "Generating machine-id on Linux..."
    if ! command -v dmidecode &> /dev/null; then
        apt install dmidecode -y
    fi

    systemd-machine-id-setup --root=$ROOT_DIR
    machine_id=$(cat $ROOT_DIR/etc/machine-id)
    echo "Machine ID: $machine_id"
}

# 根据操作系统获取硬件信息
if [ "$OS" = "mac" ]; then
    echo "🔍 正在获取Mac硬件信息..."
    get_mac_board_serial
    get_mac_cpu_id
    get_mac_addresses
    generate_mac_machine_id
elif [ "$OS" = "linux" ]; then
    echo "🔍 正在获取Linux硬件信息..."
    get_linux_board_serial
    get_linux_cpu_id
    get_linux_mac_addresses
    generate_linux_machine_id
fi


# 定义输出JSON文件路径
output_file="$ROOT_DIR/etc/hardware_info"

echo "📄 Writing hardware info to $output_file ..."

# 生成JSON内容
cat << EOF > "$output_file"
{
    "machine_id": "$machine_id",
    "board_serial": "$board_serial",
    "cpu_id": "$cpu_id",
    "mac_addresses": $mac_addresses
}
EOF

echo ""
echo "Hardware info创建成功!"
echo "文件内容:"
cat $output_file
echo ""
