# 导航避障工具

### 目录

- [系统环境准备](#系统环境准备)
- [导航规划模块安装](#导航规划模块安装)
- [SBPL全局规划器安装(x86&Arm)](#sbpl全局规划器安装x86arm)
- [栅格地图的配置与更新](#栅格地图的配置与更新)

**注意：目前已支持x86和arm平台Docker，下面的手动环境配置步骤可以跳过**

---

### 系统环境准备

- 系统要求：ROS Noetic
- [ROS官方文档](https://wiki.ros.org/noetic)
---

### 导航规划模块安装

- 如果使用SDK Package的Docker环境（仅支持x86），可跳过此步骤（环境已配好）

- 手动环境配置

    ```bash
    sudo apt-get update
    sudo apt-get install ros-noetic-move-base ros-noetic-map-server ros-noetic-teb-local-planner ros-noetic-octomap-server -y
    ```

---

### SBPL全局规划器安装(x86&Arm)

#### X86架构
- 安装命令：

    ```bash
    sudo apt-get install ros-noetic-sbpl-lattice-planner -y
    ```

#### ARM架构

##### SBPL库源码编译安装
- 解释：由于ARM架构下char类型为unsigned，直接安装sbpl库会导致路径规划在某些位置无效的问题（x小于0或y小于0的区域均无效）。因此sbpl库需要源码编译安装

- 编译安装步骤：
    ```bash
    # 步骤一：源码编译安装sbpl
    mkdir ~/tairos && cd ~/tairos/
    git clone https://github.com/sbpl/sbpl.git
    cd sbpl/

    # 注意
    # 修改`CMakeLists.txt`，新增如下代码，比如放在`set(CMAKE_BUILD_TYPE Release)`之后：
    # if(CMAKE_COMPILER_IS_GNUCXX)
    #     set(CMAKE_CXX_FLAGS "-fsigned-char")
    # endif(CMAKE_COMPILER_IS_GNUCXX)

    mkdir -p build && cd build
    cmake ..
    make
    sudo make install

    # 步骤二：源码编译navigation_experimental
    cd ../../
    mkdir -p ws_nav_exp/src && cd ws_nav_exp/src
    git clone https://github.com/ros-planning/navigation_experimental.git

    cd ../
    # 编译
    catkin_make

    # 步骤三：配置环境，如果不使用`tairos`目录，需要修改为对应目录
    echo "source /home/unitree/tairos/ws_nav_exp/devel/setup.bash" >> ~/.bashrc
    source ~/.bashrc
    ```

##### 系统sbpl库清理

- 解释：删除系统安装的sbpl库，避免与源码编译版本冲突

- 清理命令：

    ```bash
    sudo apt remove ros-noetic-sbpl
    ```

---

### 栅格地图的配置与更新

#### 栅格地图文件准备

- 参照[栅格地图制作文档](octomap_convertor.md)

- 栅格地图由两个文件组成：YAML配置文件和PGM图像文件，需要放置在 `/data/scene_chache/<my_scene>/` 目录下（`<my_scene>`需要替换为当前场景对应的名字）

    - 如果在其他PC上生成上述文件（非机器人平台），需要回传至机器人平台

    - 文件结构：
        ```
        /data/scene_chache/<my_scene>/
        ├── occ_map.pgm     # 栅格地图文件
        └── occ_map.yaml    # 栅格地图配置文件
        ```

### 栅格地图封闭性检测

地图封闭性检测工具用于检查栅格地图是否封闭，即从指定起点是否能够到达地图边界或未知区域。

#### 启动命令
```bash
# 基本用法（必需参数）
roslaunch embodied_perception_sdk map_enclosure_checker.launch \
  map_path:=/path/to/your/map.pgm

# 完整参数用法
roslaunch embodied_perception_sdk map_enclosure_checker.launch \
  map_path:=/path/to/your/map.pgm \
  enable_visualization:=true
```

#### 参数说明
- `map_path`: 地图PGM文件路径（必需）
- `enable_visualization`: 是否启用可视化并保存图像（默认: true）

#### 输出结果

##### 控制台输出
```
地图封闭性检查节点已启动
正在自动检查地图封闭性...
地图尺寸: 4000 x 4000
地图配置:
  分辨率: 0.05 m/pixel
  原点: [-100.0, -100.0, 0.0]
  占用阈值: 0.65
  自由阈值: 0.196
  地图内容统计:
  自由空间: 1863 像素
  障碍物: 15969714 像素
  未知区域: 28423 像素
地图封闭性检查完成：地图是封闭的
检查完成，程序即将退出
```

##### 生成的可视化文件
- `{map_name}_enclosure_check.png`: 带标记的可视化图
  - 红色十字 = 原点位置
  - 白色 = 原点可达的空间
  - 黑色 = 原点不可达的空间
  - 灰色 = 未知区域
  - 蓝色 = 未知区域边界

- `{map_name}_ros_format.png`: ROS格式地图
  - 白色 = 自由空间
  - 黑色 = 障碍物
  - 灰色 = 未知区域

---
