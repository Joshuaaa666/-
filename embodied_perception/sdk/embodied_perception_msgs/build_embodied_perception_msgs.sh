#!/usr/bin/env bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EMBODIED_PERCEPTION_MSGS_SRC="${SCRIPT_DIR}/../embodied_perception_msgs"
EMBODIED_PERCEPTION_SDK_DIR=$(readlink -f $SCRIPT_DIR/..)


if [ ! -d "$EMBODIED_PERCEPTION_MSGS_SRC" ]; then
    echo "未找到 embodied_perception_msgs 源码目录: $EMBODIED_PERCEPTION_MSGS_SRC"
    exit 1
fi


ROS_DISTRO=""
ROS_TYPE=""

if [ -f "/opt/ros/noetic/setup.bash" ]; then
    ROS_DISTRO="noetic"
    ROS_TYPE="ros1"
elif [ -f "/opt/ros/melodic/setup.bash" ]; then
    ROS_DISTRO="melodic"
    ROS_TYPE="ros1"
elif [ -f "/opt/ros/foxy/setup.bash" ]; then
    ROS_DISTRO="foxy"
    ROS_TYPE="ros2"
elif [ -f "/opt/ros/humble/setup.bash" ]; then
    ROS_DISTRO="humble"
    ROS_TYPE="ros2"
elif [ -f "/opt/ros/galactic/setup.bash" ]; then
    ROS_DISTRO="galactic"
    ROS_TYPE="ros2"
else
    echo "未检测到已安装的ROS"
    exit 1
fi

echo "检测到 $ROS_TYPE 版本: $ROS_DISTRO"


WS=~/ros_ws_perception
SRC=$WS/src

if [ "$ROS_TYPE" = "ros2" ]; then

    MSGS_SRC_DIR="$SCRIPT_DIR/../embodied_perception_msgs"
    ROS2_SDK_DIR="$SCRIPT_DIR/../embodied_perception_msgs/ros2"

    PKG_NAME="embodied_perception_msgs_ros2"
    TARGET_PKG_DIR="$SRC/$PKG_NAME"

    mkdir -p "$SRC"

    rm -rf "$TARGET_PKG_DIR"

    mkdir -p "$TARGET_PKG_DIR"
    cp -r "$MSGS_SRC_DIR/msg" "$TARGET_PKG_DIR/"
    cp -r "$MSGS_SRC_DIR/srv" "$TARGET_PKG_DIR/"

    cp "$ROS2_SDK_DIR/CMakeLists.txt" "$TARGET_PKG_DIR/"
    cp "$ROS2_SDK_DIR/package.xml" "$TARGET_PKG_DIR/"

    sed -i "s/<name>embodied_perception_msgs<\/name>/<name>$PKG_NAME<\/name>/g" "$TARGET_PKG_DIR/package.xml"

    sed -i "s/project(embodied_perception_msgs)/project($PKG_NAME)/g" "$TARGET_PKG_DIR/CMakeLists.txt"

    source /opt/ros/$ROS_DISTRO/setup.bash

    cd "$WS"
    colcon build --packages-select $PKG_NAME

    source "$WS/install/setup.bash"
    echo "$WS/install/setup.bash"
    export ROS_PACKAGE_PATH=$ROS_PACKAGE_PATH:$EMBODIED_PERCEPTION_SDK_DIR

    echo "$PKG_NAME (ROS2) generated successfully!"

    cd $EMBODIED_PERCEPTION_SDK_DIR

elif [ "$ROS_TYPE" = "ros1" ]; then
    PKG_NAME="embodied_perception_msgs_ros1"
    TARGET_PKG_DIR="$SRC/$PKG_NAME"
    ROS1_SDK_DIR="$SCRIPT_DIR/../embodied_perception_msgs/ros1"

    mkdir -p "$SRC"
    rm -rf "$TARGET_PKG_DIR"
    mkdir -p "$TARGET_PKG_DIR"
    cp -r "$EMBODIED_PERCEPTION_MSGS_SRC/msg" "$TARGET_PKG_DIR/"
    cp -r "$EMBODIED_PERCEPTION_MSGS_SRC/srv" "$TARGET_PKG_DIR/"
    cp "$ROS1_SDK_DIR/CMakeLists.txt" "$TARGET_PKG_DIR/"
    cp "$ROS1_SDK_DIR/package.xml" "$TARGET_PKG_DIR/"


    sed -i "s/<name>embodied_perception_msgs<\/name>/<name>$PKG_NAME<\/name>/g" "$TARGET_PKG_DIR/package.xml"

    sed -i "s/project(embodied_perception_msgs)/project($PKG_NAME)/g" "$TARGET_PKG_DIR/CMakeLists.txt"

    source /opt/ros/$ROS_DISTRO/setup.bash

    cd "$WS"
    catkin_make

    source "$WS/devel/setup.bash"
    echo "$WS/devel/setup.bash"
    export ROS_PACKAGE_PATH=$ROS_PACKAGE_PATH:$EMBODIED_PERCEPTION_SDK_DIR

    echo "$PKG_NAME (ROS1) generated successfully!"

    cd $EMBODIED_PERCEPTION_SDK_DIR

else
    echo "ROS Type不可知: $ROS_TYPE"

fi
