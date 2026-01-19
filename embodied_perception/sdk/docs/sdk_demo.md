# SDK体验教程

* 参照[系统配置文档](system_setup.md)配置SDK和系统环境

* SDK体验Demo提供以下三种体验方式
    - 基于内置预建场景体验离线感知结果
    - 基于离线数据进行场景建图体验在线感知结果
    - 基于手持硬件平台在线感知建图体验在线感知结果

## 1. 基于内置预建场景体验离线感知结果
```bash
# 运行`embodied_perception_sdk`ROS包中的launch文件, 使用内置预建场景的机器人配置输入给launch文件
roslaunch embodied_perception_sdk pipeline.launch robot_config:=robot_config_isaacsim_prebuilt.yaml use_gui:=true launch_perception:=true launch_rgbd:=false launch_slam:=false launch_movebase:=false scene_name:=<my_scene>
```
* 成功启动程序后可以看到GUI操作界面及rviz窗口:

![GUI界面](imgs/demo_gui.png "GUI界面")

![rviz界面](imgs/demo_rviz.png "rviz界面")

## 2. 基于离线数据进行场景建图体验在线感知结果
* 执行此步骤之前需要按照步骤3.1至3.3对场景进行扫描得到bag文件用于在线感知
    ```bash
    # 新开一个终端窗口并进入Docker镜像
    # 运行`embodied_perception_sdk`ROS包中的launch文件, 使用相应相机的配置输入给launch文件
    # 如果离线数据使用的相机是奥比中光Gemini 336L, 则使用robot_config_handheld_gemini_336L.yaml配置文件
    # 如果离线数据使用的相机是奥比中光FemtoBolt, 则使用robot_config_handheld_femto_bolt.yaml配置文件
    # 以下命令假设离线数据使用的是Gemini 336L
    roslaunch embodied_perception_sdk pipeline.launch robot_config:=robot_config_handheld_gemini_336L.yaml use_gui:=true launch_perception:=true  launch_rgbd:=false launch_slam:=false launch_movebase:=false scene_name:=<my_scene>
    # bag文件为手持平台扫描得到的数据文件
    rosbag play test_rgbd_slam_data.bag
    ```
* 成功启动程序后可以看到与步骤1一样的操作界面及rviz窗口

## 3 基于手持硬件平台在线感知建图体验在线感知结果

### 3.1 手持传感器硬件平台搭建

- 选购以下传感器及硬件
    * RGBD相机(选其一)
        - 奥比中光Gemini 336L
        - 奥比中光Realsense 455F
        - 奥比中光FemtoBolt
    * 雷达
        - Livox Mid360
    * 可输出15V供电的移动充电宝

- 根据SDK内附带手持硬件平台3D模型, 3D打印响应传感器的手持平台的结构件并组装一套手持最小传感器硬件

- 将RGBD相机及雷达安装至打印好的结构件并用螺丝固定好

- 将雷达电源线接入充电宝15V供电口

- 将RGBD相机USB接入PC的任一USB3.0接口

- 将Livox的网线接入PC的任一以太网口
    * 也可以使用以太网口转USB转换器接入PC, 但请注意不要将Livox网线与RGBD相机数据线接入同一个PC USB3.0口，否则将导致因带宽不够而引起的相机大量丢帧及长延时等待

- 雷达网口静态IP设置
    * 打开Settings并点击点击USB Ethernet设置按钮

        ![设置LidarIP步骤1](imgs/lidar_ip_step1.png "设置LidarIP步骤1")

    * 设置IPV4 Method为Manual并在Address处输入192.168.1.5, Netmask处输入255.255.255.0

        ![设置LidarIP步骤2](imgs/lidar_ip_step2.png "设置LidarIP步骤2")

    * 在DNS处输入192.168.1.1

        ![设置LidarIP步骤3](imgs/lidar_ip_step3.png "设置LidarIP步骤3")

    * 点击开启USB Ethernet开启按钮

        ![设置LidarIP步骤4](imgs/lidar_ip_step4.png "设置LidarIP步骤4")

    - 雷达PTP时间同步设置(可选)
        * https://livox-wiki-cn.readthedocs.io/zh-cn/latest/tutorials/new_product/common/time_sync.html#gptp

    - 手持硬件平台搭建好后:

        ![手持平台](imgs/handheld.png "手持平台")


### 3.2 录制相机及Slam数据到ROSBag中(可选)
此步骤用于数据扫描供步骤2使用
```bash
rosbag record /tf /perception/rgbd_images -O test_rgbd_slam_data.bag
```

### 3.3 启动SDK主程序及Demo
```bash
# 新开一个终端窗口并进入Docker镜像
# 运行`embodied_perception_sdk`ROS包中的launch文件, 使用相应相机的配置输入给launch文件
# 如果使用的相机是奥比中光Gemini 336L, 则使用robot_config_handheld_gemini_336L.yaml和handheld_lidar_orbbec_336L_tairos.yaml配置文件
# 如果使用的相机是奥比中光FemtoBolt, 则使用robot_config_handheld_femto_bolt.yaml和handheld_lidar_femto_bolt_tairos.yaml配置文件
# 以下命令假设使用的相机是Gemini 336L
roslaunch embodied_perception_sdk pipeline.launch robot_config:=robot_config_handheld_gemini_336L.yaml use_gui:=true launch_perception:=true rgbd_type:=orbbec launch_movebase:=false scene_name:=<my_scene>
```
* 成功启动程序后可以看到与步骤1一样的操作界面及rviz窗口

## 4. Demo窗口使用说明
* 查询感知结果
    - prompt为空时, 点击Query将返回完整的层次图, 不查询, 并将层次图在rviz中进行可视化
    - prompt为非空时, 点击Query将返回完整的层次图及查询到的物体和场景ID, 并在rviz窗口中进行高亮可视化

        ![rviz可视化](imgs/query_rviz.png "rviz可视化")

    * 开启或关闭建图
        - 若当前仅希望查询感知结果而不希望建图, 则可以将EnableGraphBuilding按钮点击为关闭状态

## 5. FAQ

* 进入Docker镜像后用户名显示"I have no name"
    - 请确认当前安装的docker版本是Ubuntu发行的docker.io。如果是docker.com官网发行的docker-desktop或者docker-ce, 则需要卸载(sudo apt remove docker-desktop docker-ce; rm -r ~/.docker)并重新安装docker.io(sudo apt install docker.io)

* roslaunch启动时报错"ERROR: cannot launch node of type [embodied_perception_sdk/run_perception.py]: Cannot locate node of type [run_perception.py] in package [embodied_perception_sdk]. Make sure file exists in package path and permission is set to executable (chmod +x)"
    - 使用通过命令为可执行文件重新设置可执行权限: "chmod +x embodied_perception_sdk/embodied_perception/sdk/run_perception.py"

* 编译ROS消息时报错"Unable to find either executable 'empy' or Python module 'em'"
    - 使用命令安装empy: sudo apt update && sudo apt install python3-empy && pip3 install empy
    - 如果还是报错, 请删除ros_ws_perception下的build和devel文件夹, 重新编译
