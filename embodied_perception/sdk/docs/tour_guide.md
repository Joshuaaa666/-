# 导览解说具身智能机器人搭建教程

### 目录

- [前期准备](#1-前期准备)
  - [环境配置](#11-环境配置)
  - [编写讲解语料库](#12-编写讲解语料库)
  - [加装相机(可选)](#13-加装相机可选)
- [环境信息收集(建图等)](#2-环境信息收集建图等)
  - [离线建图(自动完成栅格地图制作)](#21-离线建图自动完成栅格地图制作)
  - [同步采集导览点位](#22-同步采集导览点位)
  - [PC端可视化模块(可选)](#23-pc端可视化模块可选)
  - [导航避障数据检查(推荐)](#24-导航避障数据检查推荐)
- [在线运行SDK](#3-在线运行sdk)
  - [机器人运控进入行走模式](#31-机器人运控进入行走模式)
  - [启动在线运行](#32-启动在线运行)
- [运行用户指令输入程序(三选一)](#4-运行用户指令输入程序三选一)
  - [可选方式一：使用手机语音小程序](#41-可选方式一使用手机语音小程序)
  - [可选方式二：使用PC端语音程序](#42-可选方式二使用pc端语音程序)
- [结束导览流程](#5-结束导览流程)
- [FAQ](#6-faq)

---

### 1. 前期准备

#### 1.1 环境配置
- 参照[系统配置文档](system_setup.md)配置SDK和系统环境
- 当前已支持多种机器人平台：Unitree G1, Engineai PM01, Astribot S1, Dobot Hexplorer等

#### 1.2 编写讲解语料库
基于格式化的语料库, 提供点位讲解信息, 语料库文件格式如下:

- 语料文件（用户需要按照下面三个文件的格式提供对应导览场景的语料文件）:
  - 导览点位语料文件：[exhibition_data.json](exhibition_data.json)
  - QA语料文件：[qa_data.json](qa_data.json)
  - 导览路线语料文件：[my_scene.json](zbh_2025.json)
    - 其中`my_scene.json`的文件名称需要修改为实际使用的场景名称

  **注意：上述三个文件编写完成后需要同步给TAIROS支持团队，否则云端功能无法启用**

- 导览点位采集所需的语料文件配置：假设用户场景名字为`<my_scene>`，则编写完语料后
  - 在机器人平台创建文件夹`/data/scene_cache/<my_scene>`
  - 将上述编写好的`exhibition_data.json`文件放入该文件夹中

#### 1.3 加装相机（可选）
- VQA功能, 无需该功能可以跳过当前步骤
- 如果机器人自带的RGB相机视角不合适, 可以加装水平朝向的相机, 推荐使用[SDK接入要求](sdk_requirements.md)中的传感器要求列表中的相机

---

### 2. 环境信息收集(建图等)

#### 2.1 离线建图（自动完成栅格地图制作）
* 观察并明确当前起始位置, 该位置为机器人在地图中的起始位置, 后续的重定位需要在起始位置启动
* 启动定位模块进入离线建图模式并指定稀疏点云地图和稠密点云地图文件
  ```bash
  # 注意：将<my_scene>替换成当前场景的名字
  roslaunch embodied_perception_sdk scene_mapping.launch slam_mode:=offline_mapping launch_octomap_recorder:=true scene_name:=<my_scene>
  ```
* **建议同步采集导览点位信息，具体操作见[同步采集导览点位](#22-同步采集导览点位)**

<details>
<summary><strong>重定位模式：常规流程下可跳过该步骤，如果点位需要重新采集但又不想重新建图，点击展开详情</strong></summary>

* 说明：若当前场景已经完成离线建图，但点位信息有误或没有采集点位信息，方案一：重复[离线建图(自动完成栅格地图制作)](#21-离线建图自动完成栅格地图制作)并记录新的点位；方案二：不再重复建图，直接进行`重定位`并完成点位采集

* 重定位初始化位置必须在离线建图的起始位置附近
  ```bash
  # Note1: 将<my_scene>替换成当前场景的名字
  roslaunch embodied_perception_sdk scene_mapping.launch slam_mode:=reloc scene_name:=<my_scene>
  ```
* 需要重新采集点位信息或更新点位信息可使用重定位模式

</details>

#### 2.2 同步采集导览点位
* 可在[离线建图(自动完成栅格地图制作)](#21-离线建图自动完成栅格地图制作)的过程中同步采集导览点位信息；也可选择在`重定位`模式下单独采集或更新点位信息
* 在机器人上使用以下命令运行点位记录工具(语料库模式), 需要保证`/data/scene_cache/<my_scene>`目录下已有导览点位语料文件`exhibition_data.json`
  ```bash
  roslaunch embodied_perception_sdk navigation_point_collector.launch scene_name:=<my_scene>
  ```

* 以上模块启动完成后，操作遥控器让机器人尽可能在整个场景里行走建立精确的点云定位地图, 同时操作点位记录工具将语料中相应讲解点位记录下来
  - 最终会在`/data/scene_cache/<my_scene>`目录下输出以下文件:
    1. 稀疏点云地图: scene.pcd
    2. 稠密点云地图: pcl.bag
    3. 点位信息图: navigation_points_graph.json
    4. 栅格地图: occ_map.pgm
    5. 栅格地图配置: occ_map.yaml
    6. 其他文件

* 建图或点位采集结束后，手动停止程序（定位使用CTRL-C，点位采集输入`f`），仅保留`robot_runner.launch`继续保持运行
* 如果使用同样的`<my_scene>`多次运行上述命令，最新命令生成的文件会覆盖同场景（`<my_scene>`）下的旧文件，如有需求，请注意备份

#### 2.3 PC端可视化模块(可选)
* 修改PC端镜像的ROS多机通信网络配置，设置环境变量为ROS_MASTER_URI和ROS_HOSTNAME，对应文件为`embodied_perception/scripts/bashrc`

  ```bash
  # 进入docker后使用以下命令运行rviz
  roslaunch embodied_perception_sdk rviz.launch
  ```

#### 2.4 导航避障数据检查(推荐)

栅格地图质量检查：查看机器人平台`/data/scene_cache/<my_scene>/`目录下的`occ_map.pgm`文件，检查是否需要修改，具体参考[栅格地图修改方法](octomap_convertor.md#可选步骤栅格地图修改方法occ_mappgm文件后处理在pc端完成)

<details>
<summary><strong>如果栅格地图需要重新生成，点击展开详情（注意：<a href="#21-离线建图同步完成栅格地图制作">离线建图(同步完成栅格地图制作)</a>部分已自动生成栅格地图）</strong></summary>

* **注意：当前版本已经在[离线建图(自动完成栅格地图制作)](#21-离线建图自动完成栅格地图制作)部分完成了栅格地图的生成，即`/data/scene_cache/<my_scene>/`目录下已经可以看到occ_map.pgm，occ_map.yaml等文件**

- 在机器人平台Docker下执行

  ```bash
  # 功能：
  # - 自动回放离线建图过程中采集到的bag包，等待播放完毕后会自动生成离线栅格地图文件（默认为`occ_map.pgm`和`occ_map.yaml`）
  # 需要将`<my_scene>`替换成当前场景对应的名字

  # 加载默认的障碍物点云高度区间
  roslaunch embodied_perception_sdk octomap_generator.launch bag_rate:=2 rviz:=false scene_name:=<my_scene>

  # 手动设置障碍物点云高度区间
  # - 下面命令中的参数`pointcloud_min_z`和`pointcloud_max_z`表示相对于机器人Lidar位置的相对高度区间，该高度区间内的点云会参与栅格地图生成（被视为障碍物）
  roslaunch embodied_perception_sdk octomap_generator.launch update_pointcloud_height_range:=true pointcloud_min_z:=-1.0 pointcloud_max_z:=-0.35 bag_rate:=2 rviz:=false scene_name:=<my_scene>
  ```

</details>

---

### 3. 在线运行SDK

#### 3.1. 机器人运控进入行走模式
- Unitree G1
  * 若当前G1不在行走模式, 请将G1吊起或坐下并运行以下命令
    ```bash
    # 发送控制命令进入行走模式
    # 进入damped模式
    ./loco-cmd.sh 900 0
    # 进入stand模式
    ./loco-cmd.sh 901 0
    # 进入walk模式
    ./loco-cmd.sh 902 0
    ```
  * 若当前G1已在行走模式，请直接运行以下命令
    ```bash
    # 进入walk模式
    ./loco-cmd.sh 902 0
    ```
- Engineai PM01
  * 若当前PM01不在行走模式，请将PM01吊起或坐下并做以下操作
    1. 白色钥匙按一下电机驱动器上电，后腰部的白灯亮起
    2. 操作遥控器进入行走模式(需用吊车吊着)：
        ```
        LB+start（失能）
        LB+RB（零力矩）
        LB+A（站立）
        LB+X (过渡状态)
        RB+start（basic walk）
        ```
- 启动运控接口
  ```bash
  roslaunch embodied_perception_sdk robot_runner.launch
  ```
- 若需要支持其他机器人请与我们联系，我们评估后会协助提供对应的运控接口

#### 3.2 启动在线运行
  ```bash
  # Note1: 将<my_scene>替换成当前场景的名字
  # Note2: 如果使用orbbec相机, 以下命令的参数修改为`rgbd_type:=orbbec`
  # Note3: 如果暂时不使用rgbd相机的VQA功能，可以新增参数`launch_rgbd:=false`
  roslaunch embodied_perception_sdk pipeline.launch rgbd_type:=realsense slam_mode:=reloc scene_name:=<my_scene>
  ```

* 操作遥控器让机器人回到起始位置, 否则后续的重定位会失败
  - 如果出现下面的Log，说明算法还在尝试重定位，请耐心等待

    ![正在尝试重定位](imgs/try-reloc.jpg "正在尝试重定位")

  - 如果出现下面的Log，说明重定位成功，可以移动机器人

    ![基于离线地图重定位稳定](imgs/slam-monitor.jpg "基于离线地图重定位稳定")

* 语音模块成功运行后应该可以看到log: `G1 SDK 导入成功` 和 `G1音频系统初始化成功`
* `robot_id`获取：log中会输出`获取到的server_role_id为: ***`

### 4. 运行用户指令输入程序(三选一)

#### 4.1 可选方式一：使用手机语音小程序
- 请联系我们开通语音小程序权限用于语音交互
- 打开语音小程序，并将填入`client_config.yaml`的AccessToken填入小程序的AccessToken框中
- 选择相应的robot_name或robot_id并进行语音对话

#### 4.2 可选方式二：使用PC端语音程序
- 在PC上插入麦克风
- 修改`embodied_perception/sdk/audio/config/platform_config.yaml`并填入机器人端运行SDK时获取到的robot_id
- 运行PC语音程序
  ```bash
  python3 embodied_perception/sdk/audio/pc_client.py
  ```

### 5. 结束导览流程
- Unitree G1
    ```bash
    # 进入sit模式
    ./loco-cmd.sh 903 0
    # 进入damped模式
    ./loco-cmd.sh 900 0
    ```
- Engineai PM01
  * 操作遥控器进入零力矩模式(需用吊车吊着)：
    ```
    LB+A（站立）
    LB+RB（零力矩）
    LB+start（失能）
    ```

 ---

### 6. FAQ

* 相机驱动报错`Failed to find device`或`No connected device found`
  - 请确认当前使用的相机与指定的rgbd_type参数是否一致

* [在线运行SDK](#3-在线运行sdk)时报错module `numpy` has no attribute `typeDict`
  - 请将scipy升级至最新或将numpy降至1.21以下

* [在线运行SDK](#3-在线运行sdk)时报错`Object xxx not found in graph`
  - 请确认当前使用的`navigation_points_graph.json`文件内容是否与提供的语料内容对齐

* 运行[同步采集导览点位](#22-同步采集导览点位)时报错`target_frame xman/world_link does not exist`
  - 请确认[离线建图(自动完成栅格地图制作)](#21-离线建图自动完成栅格地图制作)模块已经成功启动

* PC上运行keyboard_user_input.py或audio_user_input.py报错`rospy.exceptions.ROSException: timeout exceeded while waiting for service`
  - PC的ROS环境没有连接到机器人端, 请确认已经参照[系统配置文档](system_setup.md)配置PC的环境

* [机器人运控进入行走模式](#31-机器人运控进入行走模式)时报错`Check failed: false unitree G1 29Dof: current mode_machine 5 is difference from lowstate 4`
  - 请按照[官方文档](https://support.unitree.com/home/zh/G1_developer/waist_fastener)查看当前机器人是否设置为了29自由度模式

* [在线运行SDK](#3-在线运行sdk)跟大模型交互时没有语音输出
  - 请确认[系统配置文档](system_setup.md#2-系统配置)步骤中关于`语音服务秘钥`的设置已经完成

* 机器人只能往左前方走，其他方向无法移动
  - 一般在Orin上运行导航模块容易出现这个问题，问题原因是sbpl没有被正确编译，请确认[导航避障数据检查(推荐)](#24-导航避障数据检查推荐)的配置是否正确

* 程序运行时报错: `Request retrieve_robot_id failed`
  - 请确认当前系统时间是否正确，时间不正确会导致http证书校验失败
  - 请确认`ip route`输出的default网关是正确的，若含有无效的网关请通过`ip route del xxx`的方式将其删除

---
