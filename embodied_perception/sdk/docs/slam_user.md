
# 建图定位工具

### 目录

- [SDK提供的配置文件](#sdk提供的配置文件)
- [在线定位模式（所有配置文件默认都是在线定位模式）](#在线定位模式所有配置文件默认都是在线定位模式)
- [离线建图模式](#离线建图模式)
- [基于离线地图的重定位模式](#基于离线地图的重定位模式)
- [其他模式：基于离线地图的在线定位修正（特殊使用场景）](#其他模式基于离线地图的在线定位修正特殊使用场景)
- [定位频率修改（所有配置文件默认频率为10hz）](#定位频率修改所有配置文件默认频率为10hz)
- [Lidar与RGBD相机外参配置](#lidar与rgbd相机外参配置)

---

### SDK提供的配置文件

- Livox Mid360官方设备

    - 使用场景：将官方Livox Mid360设备连接至个人电脑，使用方法见`sdk_demo.md`，请关注ip配置的部分（将个人电脑ip配置为`192.168.1.5`）

    - 配置文件：`handheld_lidar_rgbd_tairos.yaml`，可用于
        - 单Lidar测试（其中关于RGB、Depth相机的外参配置可以忽略）
        - Lidar+RGB/Depth相机（手持平台等）测试：[跳转到 Lidar与RGBD相机外参配置](#lidar与rgbd相机外参配置)
        - Tairos SDK同时提供了不同手持平台相关的配置文件，参数是类似的

- 其他机器人平台Livox Mid360设备

    - 机器人厂商通常会修改Lidar ipv4网段，相应的需要使用对应的配置文件：`unitree_g1_tairos.yaml`, `dobot_hexplorer_tairos.yaml`, `astribot_s1_tairos.yaml`, `engineai_pm01_tairos.yaml`等

---

### 在线定位模式（所有配置文件默认都是在线定位模式）

- 解释：启用该模式后，以Livox Mid360内置的IMU初始位置为世界系（完成重力对齐后），移动过程中会获取每一时刻Lidar在世界系下的位姿

- 运行

    ```bash
    # 以Unitree G1为例：如果使用众擎PM01机器人，`site_config`参数修改为`engineai_pm01_tairos.yaml`
    roslaunch embodied_perception_sdk run_slam.launch site_config:=unitree_g1_tairos.yaml mode:=online rviz:=true
    ```

- 运行后出现下面的字样，说明LIO-SLAM初始化成功

    ![在线模式运行成功](imgs/slam-online-success.jpg "在线模式运行成功")

---

### 离线建图模式

- 解释：启用该模式后，基于在线定位的方式扫图，结束程序后会将实时定位过程中的稀疏点云地图保存为离线的PCD文件，可用于重定位等需求

- 运行

    ```bash
    # 以Unitree G1为例：如果使用众擎PM01机器人，`site_config`参数修改为`engineai_pm01_tairos.yaml`
    # `offline_pcd_file`：如果不设置该参数，默认保存为`slam/offline_pcd_file/scene.pcd`；同时需要注意的是YAML文件中的参数`pcd_file`在launch模式下无效
    roslaunch embodied_perception_sdk run_slam.launch site_config:=unitree_g1_tairos.yaml mode:=offline_mapping rviz:=true offline_pcd_file:=${ROBOTICS_CONFIG_ROOT}/slam/offline_pcd_file/scene.pcd offline_pcl_file:=${ROBOTICS_CONFIG_ROOT}/slam/offline_pcd_file/pcl.bag
    ```

    - 其余参数修改见文件`run_slam.launch`，比如PCD文件的名字

- 运行后LIO-SLAM是否成功初始化的判定同在线定位模式

- 建图结束后（比如Ctrl+C后）出现下面的字样，说明地图保存成功

    ![离线建图运行成功](imgs/slam-map-saved-success.jpg "离线建图运行成功")

---

### 基于离线地图的重定位模式

- 解释：启用该模式后，会加载离线建图模式获取的PCD数据生成点云地图，重定位是指基于Lidar实时获取到的点云与IMU数据，与离线点云地图完成匹配优化，最终得到Lidar在离线地图下的定位结果

- 运行

    ```bash
    # 以Unitree G1为例：如果使用众擎PM01机器人，`site_config`参数修改为`engineai_pm01_tairos.yaml`
    # `offline_pcd_file`：如果不设置该参数，默认保存为`slam/offline_pcd_file/scene.pcd`；同时需要注意的是YAML文件中的参数`pcd_file`在launch模式下无效
    roslaunch embodied_perception_sdk run_slam.launch site_config:=unitree_g1_tairos.yaml mode:=reloc rviz:=true offline_pcd_file:=${ROBOTICS_CONFIG_ROOT}/slam/offline_pcd_file/scene.pcd
    ```

    - 如果离线建图过程修改了参数`offline_pcd_file`，这里也要使用对应的参数

- 状态检查：红框字样表示启用了基于离线地图的定位模式；蓝框表示基于离线地图定位成功

    ![基于离线地图重定位运行成功](imgs/slam-relocation-success.jpg "基于离线地图重定位运行成功")

- 重定位要求

    - 机器人需要`离线建图`的起始点附近启动LIO-SLAM，能偏离`离线建图`起点位置多远很难量化，与Lidar安装方式或环境都有关系，保守估计，位移&lt;0.5m，旋转&lt;30度即可成功完成重定位
        - 未来会提供在场景任意位置实现重定位的功能...

    - 重要参数`X_OfflinemapSlam_guess`，该参数表示重定位过程中Lidar的起始坐标系（A）与离线建图过程中世界系之间的外参（B），即A到B的变换关系，下面是一些示例：
        - 如果重定位过程中Lidar与离线建图Lidar的朝向位置近乎一致，则该参数中的平移值可设为全零向量，旋转为单位阵
        - 如果重定位过程中Lidar与离线建图Lidar的朝向绕x轴调转180度（类似Unitree G1的安装方式），则该参数中的平移值可设为全零向量，旋转为绕x轴旋转180度后的结果。具体见`unitree_g1_tairos.yaml`

- 可选修改参数（默认关闭）：
    ```yaml
    enable_slam_status_monitor: true
    ```
    - 开启之后代码会自动检测初始化阶段在线点云与离线地图对齐的稳定性

        ![基于离线地图重定位稳定](imgs/slam-monitor.jpg "基于离线地图重定位稳定")

        - 出现上述字样说明重定位稳定，可以移动机器人

---

### 其他模式

#### 基于离线传感器数据测试SLAM（非重定位）

- 解释：启用该模式后，可以加载离线ros bag数据并执行SLAM测试

- 运行

    ```bash
    # `mode`: 获取原始数据运行SLAM
    # `data_source`: 原始数据来源为离线的ros bag的replay结果；默认值为sensor
    roslaunch embodied_perception_sdk run_slam.launch site_config:=handheld_lidar_rgbd_tairos.yaml mode:=online data_source:=replayer rviz:=true
    ```

#### 基于离线地图的在线定位修正（特殊使用场景）

- 解释：启用该模式后，会同时运行现在定位和基于离线地图的定位，同时会估计两者之间的位姿变换

- 运行

    ```bash
    # 以Unitree G1为例：如果使用众擎PM01机器人，`site_config`参数修改为`engineai_pm01_tairos.yaml`
    # `offline_pcd_file`：如果不设置该参数，默认保存为`slam/offline_pcd_file/scene.pcd`；同时需要注意的是YAML文件中的参数`pcd_file`在launch模式下无效
    roslaunch embodied_perception_sdk run_slam.launch site_config:=unitree_g1_tairos.yaml mode:=online_and_reloc rviz:=true offline_pcd_file:=${ROBOTICS_CONFIG_ROOT}/slam/offline_pcd_file/scene.pcd
    ```

- 状态检查：红框与前面类似，绿色表示启用该模式并成功初始化

    ![基于离线地图的在线定位修正成功运行标志](imgs/slam-master-and-slave-mode.jpg "基于离线地图的在线定位修正成功运行标志")

---

### 定位频率修改（所有配置文件默认频率为10hz）

- 10hz

    ```yaml
    point_cloud_capture_freq: 10
    scan_merge_max_count: 1
    enhance_newest_scan: false
    ```

- 100hz

    ```yaml
    point_cloud_capture_freq: 100
    # 根据平台计算能力可以适当调大该参数
    scan_merge_max_count: 5
    enhance_newest_scan: true
    ```

- 根据平台计算能力，理论上定位频率可以实现500hz（已测试）或更高，自适应参数修改功能会在未来的升级版本提供...

    - 平台计算能力不足的表现：红框表示数据处理速度跟不上数据产生的速度，如果红框中的数值在不断增大，说明参数`scan_merge_max_count`设置的过大，需要适当调小该参数

        ![平台计算能力不足](imgs/slam-high-freq-failed.jpg "平台计算能力不足")

---

### Lidar与RGBD相机外参配置

- 以文件`handheld_lidar_rgbd_tairos.yaml`为例，其余配置文件的修改是类似的，该模式涉及下面几个参数的设置：

    ```yaml
    X_ImuDepth:
        # Unit: m
        translation: [0.0001696829810098003, -0.003934756240992397, -0.03086490138690102]
        rotation: !xyzw [-0.501535, 0.496364, -0.50393, 0.498136]
    X_ImuRgb:
        # Unit: m
        translation: [0.0001696829810098003, -0.003934756240992397, -0.03086490138690102]
        rotation: !xyzw [-0.501535, 0.496364, -0.50393, 0.498136]
    ```

    - `X_ImuDepth`表示Depth相机到Livox Mid360（LIO-SLAM所使用IMU）的外参

    - `X_ImuRgb`表示RGB相机到Livox Mid360（LIO-SLAM所使用IMU）的外参

    - 最终Depth相机和RGB相机在LIO-SLAM世界系下的位姿会以TF的形式发布出来

        ```
        frame_id: "xman/world_link"
        child_frame_id: "xman/depth_camera_link"

        frame_id: "xman/world_link"
        child_frame_id: "xman/rgb_camera_link"
        ```

    - 关于Lidar RGB标定部分可以使用开源工具完成或者使用Tairos SDK中提供的工具：`chessboard_lidar_cam_calib/README.md`

---
