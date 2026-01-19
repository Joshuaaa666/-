
## 编译并配置ROS消息包

### 编译并配置ROS消息包

#### 方式一：源码编译

源码编译 `embodied_perception_msgs` 消息包前，请确保系统已满足以下条件：

- **已安装 ROS**（支持 ROS1 或 ROS2）
- **安装编译工具链：**

  - **ROS1：**

    ```bash
    sudo apt update
    sudo apt install python3-catkin-tools
    pip install empy==3.3.4 pyyaml
    ```

  - **ROS2：**

    ```bash
    sudo apt update
    sudo apt install python3-colcon-common-extensions
    ```

**编译与配置步骤：**

```bash
source ./sdk/embodied_perception_msgs/build_embodied_perception_msgs.sh ~/my_ros_ws
```

说明：

- 脚本将自动检测当前 ROS 版本（ROS1 或 ROS2），并执行相应编译逻辑。
- 参数 `~/my_ros_ws` 为 ROS 工作空间路径，可自定义。
- 如果未提供参数，脚本将默认创建 `~/ros2_ws_perception` 工作空间。
- **必须使用 `source` 命令运行**，确保环境变量在当前终端中生效。

#### 方式二：使用 Bazel 或 Wheel 包

除了源码构建之外，`embodied_perception_msgs` 还支持另一种构建方式，根据 ROS 版本分别按照如下指引操作：


#####  ROS1 方式：使用 Bazel 编译

1. **进入工作空间sdk/ros根目录**，执行：

   ```bash
   bazel run install
   ```

2. Bazel 会自动解析和构建 `embodied_perception_msgs` 的依赖项，无需手动管理依赖关系。



##### ROS2 方式：使用 Wheel 包安装

1. **编译构建 Wheel 包：**

   ```bash
   bazel build @robotics//embodied_perception/sdk/embodied_perception_msgs:wheel --@com_github_mvukov_rules_ros2_humble//ros2:rosidl_typesupport_introspection_identifier_linking_mode=shared
   ```

2. **安装 Wheel 包：**

   1. 安装：

      ```bash
      pip install /path/to/embodied_perception_msgs_ros2-1.0.0-py3-none-any.whl
      ```

   2. 在外部ROS2 环境下直接使用：

      加载ROS2 环境：
      ```bash
      source /opt/ros/humble/setup.bash
      ```

      设置RMW实现，目前支持rmw_cyclonedds_cpp、rmw_fastrtps_dynamic_cpp：

      如果系统中没有rmw_cyclonedds_cpp 或者 rmw_fastrtps_dynamic_cpp，需要先安装

      ```bash
      sudo apt install ros-humble-rmw-cyclonedds-cpp

      或者

      sudo apt install ros-humble-rmw-fastrtps-dynamic-cpp
      ```

      之后，切换对应的rmw实现
      ```bash
      export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp

      或者

      export RMW_IMPLEMENTATION=rmw_fastrtps_dynamic_cpp
      ```

      之后直接运行 rclpy 节点。

这样即可确保 Python 能正确找到并加载 `embodied_perception_msgs_ros2` 模块。
