#!/bin/bash
WARN(){
    echo -e "\033[0;33m[WARN] $* \033[0m"
}

ERROR(){
    echo -e "\033[1;31m[ERROR] $* \033[0m"
}

print_help() {
    WARN "Usage : $0 client|cloud [/path/to/main-codebase]"
}

if [ $# -eq 0 ]; then
    print_help
    exit 1
fi

arch=$(uname -m)
nvidia_runtime_option=""
mode=""
main_codebase=""

INPUT_GROUP_GID=$(getent group input | cut -d: -f3)
input_group_option=""
if [ -n "$INPUT_GROUP_GID" ]; then
    input_group_option="--group-add $INPUT_GROUP_GID"
fi

cur_dir=$(cd "$(dirname "$0")" && pwd)
work_dir=$(realpath $cur_dir/..)
robotics_root=$(cd "$(dirname "$0")/../../" && pwd)
robotics_root_workdir_option=""
robotics_root_perception_env_option=""
robotics_root_volume_option=""
robotics_root_bashrc_volume_option=""
package_xml_path=""
if [ "$(basename $robotics_root)" = "robotics" ]; then
    robotics_root_workdir_option="--workdir $robotics_root/embodied_perception"
    robotics_root_perception_env_option=""
    robotics_root_volume_option="--volume $robotics_root:$robotics_root"
    robotics_root_bashrc_volume_option="--volume "$cur_dir/bashrc:$HOME/.bashrc:rw""
    # Specify the path of start_log_agent.sh in docker container relative to workdir
    start_log_agent_script_path="./scripts/start_log_agent.sh"
    package_xml_path="$cur_dir/../sdk/package.xml"
else
    robotics_root_workdir_option="--workdir $robotics_root"
    robotics_root_perception_env_option=""
    robotics_root_volume_option="--volume $robotics_root:$robotics_root"
    robotics_root_bashrc_volume_option="--volume "$cur_dir/bashrc:$HOME/.bashrc:rw""
    # Specify the path of start_log_agent.sh in docker container relative to workdir
    start_log_agent_script_path="./embodied_perception/scripts/start_log_agent.sh"
    package_xml_path="$cur_dir/../../package.xml"
fi
sdk_version=$(sed -n 's:.*<version>\(.*\)</version>.*:\1:p' "$package_xml_path")
docker_tag="$sdk_version"
if [ "$sdk_version" = "0.0.0" ]; then
    docker_tag="latest"
fi

while [ $# -gt 0 ]; do
    case "$1" in
        client)
            echo "Using client docker image"
            if [ "$arch" = "aarch64" ]; then
                repo=embodied_perception_client_l4t
                id=embodied_perception_client_l4t
                # Orin uses old version docker so the runtime should be specified instead of `--gpus``
                nvidia_runtime_option="--runtime nvidia"
            else
                id=embodied_perception_client
                repo=embodied_perception_client
            fi
            url=roboticsx.tencentcloudcr.com
            curl_url=https://roboticsx.tencentcloudcr.com
            docker_image=$url/roboticsx-public/$repo:$docker_tag
            if ! docker image inspect $docker_image >/dev/null 2>&1; then
                docker_tag=latest
                docker_image=$url/roboticsx-public/$repo:latest
            fi
            mode="client"
            shift
            ;;
        cloud)
            echo "Using cloud docker image"
            repo=scene_graph_cloud
            id=scene_graph_cloud
            url=mirrors.tencent.com
            curl_url=mirrors.tencent.com
            docker_image=$url/roboticsx/$repo:$docker_tag
            if [ "$#" -ne 2 ]; then
                print_help
                exit 1
            fi
            if ! docker image inspect $docker_image >/dev/null 2>&1; then
                docker_tag=latest
                docker_image=$url/roboticsx/$repo:latest
            fi
            mode="cloud"
            main_codebase=$2
            shift 2
            ;;
        -e)
            shift
            exec_command="$*"
            echo "get: $exec_command"
            break
            ;;
        *)
            print_help
            exit 1
            ;;
    esac
done

# Checks if current user in docker group.
run_docker="docker"
if [ -z "$(groups | grep docker)" ]; then
  WARN "[sudo adduser $(id -un) docker] and log in again to take effect."
  # Requires sudo permission to run `docker` command if current user is not in docker group.
  run_docker="sudo docker"
fi
# Names docker container as current branch name if have.
if [ -f "build_info.yaml" ]; then
    id=$(cat build_info.yaml | grep "working_branch" | cut  -d '"' -f2)
    if ! docker image inspect $docker_image >/dev/null; then
        ERROR "Need to deploy docker image first."
        exit 1
    fi
else
    url_reachable="$(curl -Is $curl_url | head -n 1 | grep OK)"
    if [ -z "$url_reachable" ]; then
        WARN "Skip updating docker because $curl_url is not reachable."
    else
        $run_docker pull $docker_image
    fi
fi
# Attaches to `id` container if it already started.
if [ ! -z "$(docker ps --format "{{.Names}}" | grep -w $id)" ]; then
    echo "Attach to existing Docker container [$id]"
    docker exec --interactive --tty $id /bin/bash
    exit 0
fi

if [ ! -f "/opt/tairos/etc/hardware_info" ]; then
    ERROR "/opt/tairos/etc/hardware_info not found, please run 'cd $cur_dir && sudo ./setup_hardware_info.sh' first."
    exit 1
fi

main_codebase_env_option=""
main_codebase_volume_option=""
if [ "$mode" = cloud ]; then
    main_codebase="$2"
    main_codebase_env_option="--env SCENE_GRAPH_DIR="$main_codebase/cloud-algo-service-framework/perception/scene_graph_models""
    main_codebase_env_option="$main_codebase_env_option --env PERCEPTION_LOG_PATH=$main_codebase/cloud-algo-service-framework/perception/server.log"
    main_codebase_volume_option="--volume $main_codebase:$main_codebase"
    # TRAG_TOKEN
    trag_token=""
    if [[ ! -v TRAG_TOKEN ]]; then
        WARN "TRAG_TOKEN is not set"
    else
        trag_token="${TRAG_TOKEN}"
    fi
    # TRAG_NAMESPACE_CODE
    trag_namespace_code=""
    if [[ ! -v TRAG_NAMESPACE_CODE ]]; then
        WARN "TRAG_NAMESPACE_CODE is not set"
    else
        trag_namespace_code="${TRAG_NAMESPACE_CODE}"
    fi
    # TRAG_COLLECTION_CODE
    trag_collection_code=""
    if [[ ! -v TRAG_COLLECTION_CODE ]]; then
        WARN "TRAG_COLLECTION_CODE is not set"
    else
        trag_collection_code="${TRAG_COLLECTION_CODE}"
    fi
fi

# Wechat
wechat_asr_appid_env_option=""
if [[ -v WECHAT_ASR_APPID ]]; then
    wechat_asr_appid_env_option="--env WECHAT_ASR_APPID="$WECHAT_ASR_APPID""
fi

wechat_tts_biz_id_env_option=""
if [[ -v WECHAT_TTS_BIZ_ID ]]; then
    wechat_tts_biz_id_env_option="--env WECHAT_TTS_BIZ_ID="$WECHAT_TTS_BIZ_ID""
fi

# Mounts /data inside container.
data_volume_option=""
if [ -d "/data" ]; then
    if [ -w "/data" ]; then
        # Mounts /data from host if it is existing and writable.
        data_volume_option="--volume "/data:/data""
    else
        WARN "/data folder has no write permission. Use [sudo chown $(id -un): /data] to change ownership if any data need to be logged there."
    fi
else
    WARN "/data folder does not exist. Use [sudo mkdir /data && sudo chown $(id -un): /data] to create if any data need to be logged there."
fi
if [ -z "$data_volume_option" ]; then
    data_volume_option="--tmpfs "/data:rw,uid=$(id -u)""
    WARN "A temporary /data folder is used for this container, and it will be removed after exiting docker."
fi
# Mounts VS Code extensions inside container if have.
extensions_volume_option=""
if [ -d "$HOME/.vscode/extensions" ]; then
    extensions_volume_option="--volume "$HOME/.vscode/extensions:$HOME/.vscode-server/extensions""
fi
# Mounts Git configuration file inside container if have.
gitconfig_volume_option=""
if [ -f "$HOME/.gitconfig" ]; then
    gitconfig_volume_option="--volume "$HOME/.gitconfig:$HOME/.gitconfig:ro""
fi
# Mounts ROS default data directory inside container if have.
ros_volume_option=""
if [ -d "$HOME/.ros" ]; then
    ros_volume_option="--volume "$HOME/.ros:$HOME/.ros""
fi
# Creates bazel output directory if not exist in order to mount it inside container.
bazel_output_directory="$HOME/.cache/bazel"
if [ ! -d "$bazel_output_directory" ]; then
    mkdir -p $bazel_output_directory
fi
# Uses host ROS environment variables if have.
host_ros_hostname="localhost"
if [ ! -z "$ROS_HOSTNAME" ]; then
    host_ros_hostname=$ROS_HOSTNAME
fi
host_ros_ip=""
if [ ! -z "$ROS_IP" ]; then
    host_ros_ip=$ROS_IP
fi
host_ros_master_uri="http://localhost:11311"
if [ ! -z "$ROS_HOSTNAME" ]; then
    host_ros_master_uri=$ROS_MASTER_URI
fi
# Reads platform name if defined.
tairos_platform_name_env_option=""
if [ ! -z "$TAIROS_PLATFORM_NAME" ]; then
    tairos_platform_name_env_option="--env TAIROS_PLATFORM_NAME=$TAIROS_PLATFORM_NAME"
elif [ -f "/etc/robotics_platform_name" ]; then
    tairos_platform_name_env_option="--env TAIROS_PLATFORM_NAME=$(cat /etc/robotics_platform_name)"
else
    WARN "TAIROS_PLATFORM_NAME is not defined."
    WARN "Supported platform names are: unitree_g1, engineai_pm01, astribot_s1, dobot_hexplorer"
    WARN "Please set TAIROS_PLATFORM_NAME environment variable and log in again to take effect: "
    WARN "       export TAIROS_PLATFORM_NAME=<PLATFORM_NAME>"
fi
# Starts docker with nvidia gpu if found.
start_nvidia=""
if [ $(which nvidia-container-cli) ]; then
    nvidia-container-cli info > /dev/null 2>&1
    if [ $? == 0 ]; then
        start_nvidia="--gpus all"
    else
        warn_msg="Detected nvidia-container-runtime tool with invalid driver.
                  Check Nvidia driver installation if any GPU device is intended to be used inside Docker container.
                  \nCurrent container will not mount Nvidia GPU devices."
        WARN $warn_msg
    fi
fi

mkdir -p $HOME/.ccache

if [ -n "$exec_command" ]; then
    exec_commands=("bash" "--rcfile" "$HOME/.bashrc" "-c" "($start_log_agent_script_path || true) & $exec_command")
    tty_options=""
    echo "exec commands: ${exec_commands[*]}"
else
    exec_commands=("bash" "--rcfile" "$HOME/.bashrc" "-c" "($start_log_agent_script_path || true) & bash")
    tty_options="--interactive --tty"
fi

# Starts docker container.
xhost + > /dev/null 2>&1
echo "Start container $id."
# Options description:
#  NVIDIA_DRIVER_CAPABILITIES=all: Mount Nvidia libraries inside the container to support OpenGL applications.
$run_docker run \
    --name=$id \
    --rm \
    $tty_options \
    --network host \
    --privileged \
    $robotics_root_workdir_option \
    $robotics_root_perception_env_option \
    $robotics_root_volume_option \
    $robotics_root_bashrc_volume_option \
    --env DISPLAY \
    --env GDK_SCALE \
    --env GDK_DPI_SCALE \
    --env COLORTERM \
    --env LANG \
    --env LS_COLORS \
    --env DISABLE_ROS1_EOL_WARNINGS=True \
    --env TERM \
    --env VTE_VERSION \
    --env TRAG_TOKEN=$trag_token \
    --env TRAG_NAMESPACE_CODE=$trag_namespace_code \
    --env TRAG_COLLECTION_CODE=$trag_collection_code \
    --env XAUTHORITY \
    --env ROS_HOSTNAME=$host_ros_hostname \
    --env ROS_IP=$host_ros_ip \
    --env ROS_MASTER_URI=$host_ros_master_uri \
    $tairos_platform_name_env_option \
    --env PLATFORM_NAME=$platform_name \
    --env NVIDIA_DRIVER_CAPABILITIES=all \
    --env no_proxy="localhost" \
    --env PULSE_RUNTIME_PATH=/run/user/$(id -u)/pulse \
    --env PULSE_COOKIE=/run/user/$(id -u)/pulse/cookie \
    $wechat_asr_appid_env_option \
    $wechat_tts_biz_id_env_option \
    --group-add audio \
    $input_group_option \
    $nvidia_runtime_option \
    --volume "/usr/local/upload_agent:/usr/local/upload_agent" \
    --volume "/usr/local/zed:/usr/local/zed" \
    --volume "/run/user:/run/user" \
    --volume "/tmp:/tmp" \
    --volume "/dev:/dev" \
    --volume "$HOME/.ssh:$HOME/.ssh" \
    --volume "$HOME/Downloads:$HOME/Downloads" \
    --volume "/etc/localtime:/etc/localtime:ro" \
    --volume "/etc/passwd:/etc/passwd:ro" \
    --volume "/etc/shadow:/etc/shadow:ro" \
    --volume "/etc/group:/etc/group:ro" \
    --volume "/etc/gshadow:/etc/gshadow:ro" \
    --volume "/opt/tairos:/opt/tairos:ro" \
    $main_codebase_env_option \
    $main_codebase_volume_option \
    --volume "$HOME/.cache:$HOME/.cache:rw" \
    --volume "$HOME/.ccache:$HOME/.ccache:rw" \
    --volume "$bazel_output_directory:$bazel_output_directory:rw" \
    --tmpfs "$HOME:exec,rw,uid=$(id -u)" \
    --tmpfs "$HOME/.vscode-server:exec,rw,uid=$(id -u)" \
    --user $(id -u) \
    --group-add sudo \
    $data_volume_option \
    $ros_volume_option \
    $extensions_volume_option \
    $gitconfig_volume_option \
    $start_nvidia \
    $docker_image \
    "${exec_commands[@]}"
