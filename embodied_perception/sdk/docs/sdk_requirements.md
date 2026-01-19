# SDK接入要求

## 系统要求
    - Ubuntu20/22/24 + ROS1
    - Ubuntu发行的docker.io（而非docker.com发行的docker-ce或docker-desktop）
    - Python3.8

## 硬件要求
    - x86 + Nvidia GPU
    或
    - NVIDIA Jetson Orin NX 16GB
    - NVIDIA Jetson Orin 64GB

## 传感器要求
    * RGBD相机(选其一)
        - Intel Realsense D455/D455F
        - 奥比中光Gemini 336L/335L
        - 奥比中光FemtoBolt
        - Zed X/Zed X Mini

    * 雷达：使用自带IMU的360度视角雷达
        - Livox Mid360

## SDK接入准备
    * 账号/Access Token准备
        - 在 Tairos 平台注册账号并[下载SDK](./sdk_download.mdx)，同时[申请模型试用服务](https://tairos.tencent.com/token/apply)，获取Access Token
