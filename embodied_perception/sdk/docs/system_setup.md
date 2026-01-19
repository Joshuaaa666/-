# SDK配置

## 1. 账号配置
* 在体验SDK之前请完成多模态感知模型SDK接入要求文档中的SDK接入准备获取账号、Access Token
* [下载SDK](./sdk_download.mdx)并在SDK中输入配置
    1. 打开embodied_perception_sdk/embodied_perception/sdk/client_configs/client_config.yaml
    2. 将AccessToken写入`cloud_algo_token`字段中
    3. 为当前机器人定一个名字并写入`robot_name`字段中, 若置空则默认为当前机器的`username@hostname`

## 2. 系统配置
* 安装Docker Engine
    - 参考官方安装步骤: https://docs.docker.com/engine/install/ubuntu/

* 创建建图结果存储目录
    ```bash
    sudo mkdir -p /data/scene_cache && sudo chown $(id -un): /data/scene_cache
    sudo mkdir -p /data/roboticsx && sudo chown $(id -un): /data/roboticsx
    ```

* 配置机器ID
    ```bash
    sudo ./embodied_perception/scripts/setup_hardware_info.sh
    ```

* 进入镜像前修改机器人环境变量配置，对应文件为`embodied_perception/scripts/bashrc`

    修改内容包括：**ROS网络配置**和**语音服务秘钥**

* 运行Docker镜像
    ```bash
    # 进入镜像后`embodied_perception/scripts/bashrc`会自动生效，如果二次修改需再次进入镜像
    ./embodied_perception/scripts/run_docker.sh client
    ```

* 成功启动镜像后的终端

    ![进入镜像后的终端](imgs/docker_terminal.png "进入镜像后的终端")

---
