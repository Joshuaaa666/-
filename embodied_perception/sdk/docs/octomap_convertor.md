# 导航栅格地图制作工具

### 目录

- [环境配置](#环境配置)
- [运行步骤](#运行步骤)
- [栅格地图使用](#栅格地图使用)
- [备注信息](#备注信息)

---

### 环境配置

推荐在Docker下运行：已经完成依赖环境配置

- 如果在本机运行需要配置环境

    ```bash
    sudo apt install ros-noetic-octomap-ros ros-noetic-octomap-msgs ros-noetic-octomap-server ros-noetic-octomap-rviz-plugins ros-noetic-map-server -y
    ```

---

### 运行步骤

#### 在机器人平台完成栅格地图制作

```bash
# 在SDK Package下运行
cd [pathto]/embodied_perception_sdk/
# 开发者须知：相关文件或代码更新，必须进行SDK打包操作

# 功能：
# - 自动回放离线建图过程中采集到的bag包，等待播放完毕后会自动生成离线栅格地图文件（默认为`occ_map.pgm`和`occ_map.yaml`）
# - 退出方式
#   - Bag回放完成，手动点击`CTRL C`生成离线栅格地图文件
#   - Bag回放过程中，手动点击`CTRL C`提前触发中断并生成离线栅格地图文件
# - 不同的机器人平台需要对应修改参数`pointcloud_min_z`和`pointcloud_max_z`
#   - 下面命令中的默认参数[-1.0, -0.35]为Unitree G1对应的参数
#   - 如果是Astribot S1，可以使用参数[0.0, 1.5]
#   - 如果是Dobot Hexplorer，可以使用参数[-0.2, 1.5]
#   - 如果是Engineai PM01，可以使用参数[-0.8, 0.4]
# - 常用命令（配置参数为Unitree G1平台对应的参数）：
#   注意：需要将`<my_scene>`替换成当前场景对应的名字

# 自动加载障碍物点云高度区间参数: 其中的`update_pointcloud_height_range`默认为false
roslaunch embodied_perception_sdk octomap_generator.launch bag_rate:=2 rviz:=false scene_name:=<my_scene>
# 手动指定障碍物点云高度区间参数
roslaunch embodied_perception_sdk octomap_generator.launch update_pointcloud_height_range:=true pointcloud_min_z:=-1.0 pointcloud_max_z:=-0.35 bag_rate:=2 rviz:=false scene_name:=<my_scene>

# Prepare for GUI: 在线扫图指定障碍物点云高度区间
roslaunch embodied_perception_sdk scene_mapping.launch slam_mode:=offline_mapping launch_octomap_recorder:=true update_pointcloud_height_range:=true octomap_pointcloud_min_z:=-1.0 octomap_pointcloud_max_z:=-0.35 scene_name:=<my_scene>

# 其他支持修改的参数见文件`octomap_generator.launch`
```

- 生成的栅格地图文件`occ_map.pgm`和`occ_map.yaml`（另有`occ_map.bt`文件）保存在`/data/scene_cache/<my_scene>/`目录下（`<my_scene>`为用户设置的场景名称）

- 开发者须知：自动加载障碍物点云高度区间参数（`update_pointcloud_height_range:=false`）的要求
  
  新的机器人平台需要新增对应的`embodied_perception/sdk/navigation/config/<platform_name>/octomap_params.yaml`文件

#### （可选步骤）支持修改栅格地图对应的障碍物高度区间

- 在机器人平台执行（推荐）

    ```bash
    # 首先将`/data/scene_cache/<my_scene>/occ_map.bt`拷贝至PC相同目录下

    # 功能：
    # - 自动生成离线栅格地图文件，默认为`occ_map.pgm`和`occ_map.yaml`，如果目录下有这两个文件会直接覆盖
    #   - 手动点击`CTRL C`退出程序并更新离线栅格地图文件
    # - 如果在机器人平台执行，由于没有可视化功能，需要加上参数`rviz:=false`
    # 注意：需要将`<my_scene>`替换成当前场景对应的名字
    roslaunch embodied_perception_sdk octomap_modifier.launch keep_height_min:=-1.0 keep_height_max:=-0.35 rviz:=false scene_name:=<my_scene>
    ```

#### （可选步骤）栅格地图修改方法：`occ_map.pgm`文件后处理（在PC端完成）

- 按照上述方法生成的栅格地图可能需要二次修改，原因是：（1）场景中如果有移动的物体会导致栅格地图中生成噪点；（2）特殊场景通过修改栅格地图可以限定机器人移动的范围边界

- 将前面生成的`occ_map.pgm`文件回传至PC，使用PhotoShop或Ubuntu下的GIMP软件（其它工具也可以）完成修改

    - `occ_map.pgm`文件中每个像素的颜色表示是否可通行，白色表示可通行，黑色表示不可通行，比如将一些黑色噪声点修改为白色以避免轨迹规划过程中的干扰，将一些不可通行区域用黑色线拦截可以避免机器人移动到这些位置等

- 修改完成后需要将`occ_map.pgm`文件回传至机器人平台原目录，即`/data/scene_cache/<my_scene>/`，直接覆盖旧文件

---

### 栅格地图使用

注意：**如果MoveBase运行在机器人平台，需要将`occ_map.yaml`以及`occ_map.pgm`两个文件回传至机器人平台SDK Package的对应目录，即`/data/scene_cache/<my_scene>/`（`<my_scene>`需要替换为当前场景对应的名字）**

具体操作参考：[导航模块配置](navigation.md)

---

### 备注信息

开发者需关注的信息：

- `occ_map.pgm`中的2D地图坐标系

    - 与3D点云世界系忽略z轴后的坐标系完全一致
    - 需要注意的是生成的`occ_map.pgm`中2D地图坐标系x轴朝右

- `occ_map.yaml`中的origin表示的是`occ_map.pgm`图像左下角在2D地图坐标系下的位置，单位是米

---
