
# 导览点位采集工具

### 目录

- [采集导览点位](#采集导览点位)
- [支持模式](#支持模式)
- [使用步骤示例](#使用步骤示例)

---

### 采集导览点位

- 环境配置

    建议进入SDK client docker：已完成所有依赖环境配置

- 运行程序

    ```bash
    cd [/path/to]/embodied_perception_sdk/

    # 注意：所有文件默认保存在`/data/scene_cache/<my_scene>/`目录下
    #   - `<my_scene>`为用户设置的场景名称
    #   - 其中语料文件需要用户拷贝至该目录下，命名为`exhibition_data.json`

    # 完整程序（推荐）：导览点位信息收集+导览点位转Hierarchical Graph数据格式
    # 默认参数：
    # - target_frame: 'xman/world_link'
    # - source_frame: 'base_link'
    # - corpus_file: '/data/scene_cache/<my_scene>/exhibition_data.json'
    # - nav_point_output: '/data/scene_cache/<my_scene>/navigation_points.json'
    # - graph_output: '/data/scene_cache/<my_scene>/navigation_points_graph.json'
    # - scene_name: `<my_scene>`需要替换为当前场景对应的名字
    # 假设语料文件为`exhibition_data.json`，可以通过修改路径索引到指定文件，见下方`模式三`
    roslaunch embodied_perception_sdk navigation_point_collector.launch scene_name:=<my_scene>

    # 支持加载已有的`navigation_points.json`文件，见下方`模式四`
    # - pre_build_file: 预加载'/data/scene_cache/<my_scene>/navigation_points.json'，并在此基础上更新点位信息
    roslaunch embodied_perception_sdk navigation_point_collector.launch has_pre_build_file:=true scene_name:=<my_scene>

    # 其他支持修改的参数见文件`navigation_point_collector.launch`
    ```

    - 开发者：命令行模拟TF消息发布（方便测试）

        ```bash
        rosrun tf static_transform_publisher 0 0 0 -0.5 0.5 -0.5 0.5 xman/world_link base_link 100
        ```

- 程序退出

    - 正常退出：按照[使用步骤示例](#使用步骤示例)中的指令输入F/f后退出

    - `Ctrl+C`退出：按下`Ctrl+C`，需要点击回车键退出程序

---

### 支持模式

- 模式一：手动输入导览点位名称并记录

    ![手动或临时新增导览点位](imgs/nav-point-collector-manual.jpg "手动或临时新增导览点位")

    在任何模式下（`模式二`和`模式三`），该模式都是起作用的：见图中红框部分，蓝框部分可能来自`模式二`或`模式三`

    - 使用场景：导览点位信息未知
        - 手动添加导览点位
        - 需要临时新增一个导览点位

- 模式二：预设导览点位名称(参数`corpus_file`为空的情况下起作用，该参数默认为空)

    ![手动或临时新增导览点位](imgs/nav-point-collector-mapping.jpg "手动或临时新增导览点位")

    图中红框部分就是预设的导览点位信息，输入`1`即可选中`start_entrance`导览点位

    - 文件`navigation_point_collector.py`中参数`PRESET_SCENE_MAPPING`可用于预设导览点位名称，预设导览点位来自`location_name_mapping.py`
        - 可通过手动修改文件`location_name_mapping.py`中的参数`PRESET_BLANK_NAV_POINT_MAPPING`设置自定义场景

    - 使用场景：已知导览点位信息
        - 通过编辑文件`location_name_mapping.py`提前写好点位信息，实际采集的时候只需要输入数字，提升效率

- 模式三：从语料文件中读取导览点位名称（通过设置参数`corpus_file`启用该功能）

    ![从语料中获取导览点位信息](imgs/nav-point-collector-corpus.jpg "从语料中获取导览点位信息")

    图中红框部分即为离线的语料文件

    从语料文件中获取导览点位信息后会转回`模式二`，相当于无需手动编辑文件`location_name_mapping.py`

    - 使用场景：已有包含导览点位信息的语料文件

- 模式四：加载已经收集好的导览点位信息文件，进行二次修改（通过设置参数`pre_build_file`启用该功能）

    ![加载已经收集好的导览点位信息文件，进行二次修改](imgs/nav-point-collector-pre-build.jpg "加载已经收集好的导览点位信息文件，进行二次修改")

    - `模式四`与前三种模式不冲突，可以同时存在

    - 使用场景
        1. 已经收集了一遍导览点位信息，但其中某个或某些点位信息有误，需要更新
        2. 已经收集了一遍导览点位信息，但某些点位存在漏记的情况
        3. 已经收集了一遍导览点位信息，但某些点位不再需要，可以删除

---

### 使用步骤示例

确定模式后运行程序（以`模式二`或`模式三`为例）

1. 输入N/n查看场景List

    ![场景List](imgs/nav-point-step0.jpg "场景List")

    - 支持输入`-1`退出场景选择

2. 输入数字或场景名称选择目标场景

    - 如果输入数字即选择预设场景名称

    - 如果直接输入场景名称对应`模式一`

    - 回车后记录当前场景对应的导览点位信息

        ![回车采集当前导览点位Pose](imgs/nav-point-step1.jpg "回车采集当前导览点位Pose")

    - **支持多次回车，在同一个导览点位下记录多个Pose信息**

        ![支持多次回车，在同一个导览点位下记录多个Pose信息](imgs/nav-point-step2.jpg "支持多次回车，在同一个导览点位下记录多个Pose信息")

3. 输入N/n可切换至下一个导览点位并重复`步骤2`

4. 输入D/d可删除某个导览点位的信息

    ![输入D/d可删除某个导览点位的信息](imgs/nav-point-step3.jpg "输入D/d可删除某个导览点位的信息")

    - 使用场景
        - 删除某个场景的导览点位信息
        - 更新某个场景的导览点位信息：先删除，再新增
    - 支持输入`-1`退出场景导览点位删除操作

5. 输入F/f退出程序并将导览点位结果保存为json文件，对应参数`output_file`

    ![输入F/f退出程序并将导览点位结果保存为json文件](imgs/nav-point-step4.jpg "输入F/f退出程序并将导览点位结果保存为json文件")

---
