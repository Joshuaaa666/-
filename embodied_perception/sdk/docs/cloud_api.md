# 云API

## 感知会话创建接口
* 功能
    - 基于客户端及机器人传感器配置创建感知大模型http会话
* Http类型
    - POST
* Http路径
    - /perception/init
```
request:
{
    # SDF内容需包含传感器类型(RGB、Depth、Lidar)、内外参及相机畸变参数
    "model": ""       # 未启用
    "type": "rgbd",   # content内容类型, rgbd: 相机内参, sdf: sdf文件
    "content": base64str    # base64格式
    # 如果type为rgbd: content样例:
    # camera_params = {
    #    camera_name: "femto_bolt"  or "isaacsim" or "ai2thor" or "realsense"
    #    fov: 0
    #    width: 1280
    #    height: 720
    #    # 仿真环境aithor不需要以下5个字段
    #    # 仿真环境isaacsim需要以下5个字段
    #    distorion: [0.074229, -0.070834, -0.000978, 0.000796, 0]
    #    fx: 756.831515
    #    fy: 755.501833
    #    cx: 640.354021
    #    cy: 367.391829
    # }
    # content = base64(camera_params)
    "reset_scene": bool    # 是否清空当前robot_id的层次图信息
    "enable_attrs": bool   # 未启用
}
response:
{
    "code": 0,             # 仅当成功时为0
    "msg": "success"
}
```

## 机器人环境数据上报接口
* 功能
    - 发送机器人多模态数据, 包括RGBD图像以及相机位姿
* Http类型
    - POST
* Http路径
    - /perception/send_env
```
request:
{
    # 数据类型列表
    "data_list": ["pose", "sensor_data"],
     # 机器人位姿
    "pose": {
        # 位姿对应的时间戳(Unix) 微秒
        "ts": "0",
        # 绑定至SDF中的link
        "link": "imu_0",
        # 相机在世界系下位姿或者外参，4x4矩阵
        # isaacsim样例: inverse(events['metadata']['camera']['extrinsics']
        "current_pose": list[list[float]])
    },
    # 发送传感器数据
    # 传感器类型: rgb、depth、lidar、tactile、audio
    "sensor_data":[
        {
            "id": "rgb_0"
            "type": "rgb",
            # 图片帧号，必须是递增的
            "idx":  "0"
            # 图片时间戳，必须是递增的
            "ts": "0",   # 微秒
            # png, jpeg
            "format": "jpeg",
            "data": base64str,
        },
        {
            "id":  "depth_0",
            "type": "depth",
            # 图片帧号，必须是递增的
            "idx":  "0"
            # 图片时间戳，必须是递增的
            "ts":"0",    # 微秒
            # png, jpeg
            "format": "png",  # 深度图必须是png才无损
            "data": base64str,
        },
    ],
    # 端侧物体图像检测结果（未启用）
    "detected_objects": {
        "prompt_classes": list[str],
        "objects": [
            {
                # 物体类别
                "class_id": "Marker",
                # 物体置信度
                "confidence": float,
                # 物体2D检测框
                "bbox2d": list[float],
                # 物体2D分割mask
                "mask": list[float],
                # Optional: 物体在图像中的块
                "image_crop": list[float],
                # 物体特征向量
                "image_feature": list[float],
            },
        ],
    },
}
response:
{
    "code": 0,                # 仅当成功时为0
    "msg": "success"
}
```

## 感知交互接口
* 功能
    - 基于用户输入自然语言与感知大模型交互, 为感知结果中的物体更新或添加更多属性
* Http类型
    - POST
* Http路径
    - /perception/human_interact
```
request:
{
    # 输入文字描述提示，让感知大模型更新或添加相应的感知结果
    "text_prompt":"Add captioning: This marker belongs to RoboticsX",
    # 可选：输入图片描述的查询提示，帮助系统理解查询意图，图片获取通过sdk能力，详细流程待定
    "image_prompt": {
        # png, jpeg
        "format": "jpeg",
        "data":{},
    },
}
response:
{
    "code": 0,
    "msg": "success"
}
```

## 感知结果查询接口
* 功能
    - 用户向感知大模型查询感知结果, 根据用户提示从感知结果中查询相关物体及场景的信息
* Http型
    - POST|GET
* Http路径
    - /perception/query
```
request:
{
    # 输入文字描述的查询提示，帮助系统理解查询意图
    "text_prompt": "Find a marker to write on the whiteboard",
    # 可选：输入图片描述的查询提示，帮助系统理解查询意图
    "image_prompt": {
        # png, jpeg
        "format": "jpeg",
        "data":{},
    },
    "enable_pointcloud": bool,  # 是否在层次图中加入点云，数据量较大，不需要每次查询都为true
}

response:
{
    "code": 0,
    "msg": "success",
    # 多模态感知结果以场景图的方式返回
    # 场景图描述环境中物体及场景的空间属性和语义关联
    "graph": {
        # 场景图中的结点用于描述环境中实体对象(如物体、场景)的空间关系和属性
        "nodes": str   # 层次图序列化后的base64字符串二进制流
        # 解码方式:
        # binary = base64.b64decode(base64_data.encode('utf-8'))
        # msgpack.unpackb(binary, raw=False)
        # 解码后的层次图样例:
        # [
        #    {
        #        # 结点id
        #        "id": "marker_0",
        #        # 结点类型: object, view, scene, floor
        #        "type": "object",
        #        # 结点的文本描述
        #        "caption": "This is a marker for whiteboard",
        #        # 物体在3D空间中的位置: [x, y, z]
        #        "position": list[float],
        #        # 可选: 仅对物体的3D包围框: x0,y0,z0,x1,y1,z1
        #        "bbox3d": list[list[float]],
        #        # 点云数据(可选项)
        #        "pointcloud": "list[list[float]",
        #        # 父结点
        #        "parent": "view_0",
        #        # 子结点
        #        "child": [],
        #        # 跟其他结点之间的位置关系描述
        #        "relations: {"desk_0": "ontop"},
        #    },
        #    {
        #        # 结点id
        #        "id": "view_0",
        #        # 结点类型: object, view, scene, floor
        #        "type": "view",
        #        # 结点的文本描述
        #        "caption": "This is a meeting room",
        #        # room在3D空间中的位置: [x, y, z]
        #        "position": list[float],
        #        # 可选: 仅对空间（room）的3D包围框: x0,y0,z0,x1,y1,z1
        #        "bbox3d": list[list[float]],
        #        # 点云数据(可选项)
        #        "pointcloud": "list[list[float]",
        #        # 父结点
        #        "parent": "floor_0",
        #        # 子结点
        #        "child": ["desk_0", "marker_0", "whiteboard_0"],
        #        # 跟其他结点之间的位置关系描述
        #        "relations": {"room_1": "nextto"},
        #    },
        # ],
    },
    "queried_objects": {"ids":[str]},
    "answer": "text"
}
```
