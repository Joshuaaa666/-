# SDK API

## ROS服务接口规范

### 1. 感知结果查询服务
#### 基础信息
- **功能**: 查询场景图及物体信息
- **服务类型**: `QueryPerception.srv`
- **服务名称**: `/perception/query`

#### 服务定义
```ros
# Request
string text_prompt                # 自然语言查询指令
sensor_msgs/CompressedImage image_prompt  # 图像提示（可选）
bool enable_pointcloud            # 是否返回点云数据
---
# Response
string response_text    # 模型回复文本
string graph            # Base64场景图数据
string pcd              # Base64点云数据
string[] object_ids     # 匹配物体ID列表
int32 status            # HTTP状态码
```

---

### 2. 人机交互服务
#### 基础信息
- **功能**: 人机交互更新物体属性
- **服务类型**: `HumanInteract.srv`
- **服务名称**: `/perception/human_interact`

#### 服务定义
```ros
# Request
string text_prompt                # 自然语言指令
sensor_msgs/CompressedImage image_prompt  # 参考图像（可选）
---
# Response
string response_text  # 响应消息文本
int32 status          # HTTP状态码
```

---

## ROS消息规范

### RGBD图像消息
#### 基础信息
- **功能**: 传输RGBD相机数据
- **消息类型**: `KinectImages.msg`
- **Topic名称**: `/perception/rgbd_images`

#### 消息定义
```ros
std_msgs/Header header
sensor_msgs/CompressedImage color_image  # JPEG格式RGB图像
sensor_msgs/CompressedImage depth_image  # PNG格式深度图（无损压缩）
sensor_msgs/CompressedImage ir_image     # 红外图像（可选）
sensor_msgs/PointCloud2 point_cloud      # 点云数据（可选）
```

#### 数据要求
- **深度图必须使用PNG格式**
- **时间戳必须严格递增**
