#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Map Enclosure Check ROS Node
从地图原点检测地图封闭性的ROS节点
"""

import os
from collections import deque
import cv2
import numpy as np
import yaml

import rospy
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.common.utils.colored_logger import ColoredLogger


class MapEnclosureChecker:
    """
    Map Enclosure Check ROS Node

    This node provides functionality to check if a map is enclosed
    """

    def __init__(self):
        self.ros_node = RosBridge.init_node("MapEnclosureChecker")
        self.logger = ColoredLogger.get_logger(__name__)

        # Get parameters
        self.map_path = rospy.get_param("~map_path", "")
        self.map_yaml_path = rospy.get_param("~map_yaml_path", "")
        self.min_cluster_size = rospy.get_param("~min_cluster_size", 10)
        self.origin_x = 0
        self.origin_y = 0

        # Visualization parameters
        self.enable_visualization = rospy.get_param("~enable_visualization", True)

        self.logger.info("地图封闭性检查节点已初始化")
        self._print_info()

    def _print_info(self):
        """Print node information"""
        self.logger.info("=" * 70)
        self.logger.info("地图封闭性检查节点")
        self.logger.info("=" * 70)
        self.logger.info(f"地图路径: {self.map_path}")
        self.logger.info(f"地图YAML路径: {self.map_yaml_path}")
        self.logger.info(f"最小集群大小: {self.min_cluster_size}")
        self.logger.info(f"原点: ({self.origin_x}, {self.origin_y})")

    def load_map_yaml(self, yaml_path):
        """加载地图配置文件"""
        try:
            with open(yaml_path, "r") as f:
                map_config = yaml.safe_load(f)
            return map_config
        except FileNotFoundError as e:
            self.logger.error(f"错误: 找不到 yaml 文件: {e}")
            return None
        except yaml.YAMLError as e:
            self.logger.error(f"错误: yaml 文件格式错误: {e}")
            return None
        except PermissionError as e:
            self.logger.error(f"错误: 没有权限读取 yaml 文件: {e}")
            return None

    def world_to_map(self, wx, wy, origin, resolution):
        """世界坐标转换为地图坐标"""
        mx = int((wx - origin[0]) / resolution)
        my = int((wy - origin[1]) / resolution)
        return mx, my

    def filter_isolated_cells(self, unknown_cells, min_cluster_size=10):
        """
        过滤孤立的未知区域点
        使用连通性分析，只保留大的未知区域集群

        Args:
            unknown_cells: 发现的未知区域像素列表 [(x, y), ...]
            ros_map: ROS格式的地图
            min_cluster_size: 最小集群大小，小于此值的集群会被过滤

        Returns:
            filtered_cells: 过滤后的未知区域像素列表
        """
        if len(unknown_cells) == 0:
            return []

        # 创建未知区域的查找集合
        unknown_set = set(unknown_cells)

        # 使用BFS对未知区域进行聚类
        visited = set()
        clusters = []

        for start_cell in unknown_cells:
            if start_cell in visited:
                continue

            # 从这个点开始BFS，找到所有连通的未知区域
            cluster = []
            queue = deque([start_cell])
            visited.add(start_cell)

            while queue:
                x, y = queue.popleft()
                cluster.append((x, y))

                # 检查8个方向的邻居（包括对角线）
                for dx in [-1, 0, 1]:
                    for dy in [-1, 0, 1]:
                        if dx == 0 and dy == 0:
                            continue

                        nx, ny = x + dx, y + dy

                        # 检查是否在未知区域集合中且未访问
                        if (nx, ny) in unknown_set and (nx, ny) not in visited:
                            visited.add((nx, ny))
                            queue.append((nx, ny))

            clusters.append(cluster)

        # 只保留足够大的集群
        filtered_cells = []
        for cluster in clusters:
            if len(cluster) >= min_cluster_size:
                filtered_cells.extend(cluster)

        return filtered_cells

    def check_map_enclosure_from_origin(self, map_path):
        """
        从地图原点检查地图封闭性

        Args:
            map_path: 地图文件路径

        Returns:
            bool: True表示地图封闭，False表示不封闭
        """
        if not os.path.exists(map_path):
            self.logger.error(f"地图文件不存在: {map_path}")
            return False

        # 加载地图
        ros_map = cv2.imread(map_path, cv2.IMREAD_GRAYSCALE)
        if ros_map is None:
            self.logger.error(f"无法加载地图文件: {map_path}")
            return False

        # 获取对应的yaml文件路径
        yaml_path = self.map_yaml_path
        if not yaml_path:
            yaml_path = map_path.replace(".pgm", ".yaml")

        # 检查YAML文件是否存在
        if not os.path.exists(yaml_path):
            self.logger.error(f"找不到配置文件: {yaml_path}")
            self.logger.error("地图封闭性检测必须提供YAML配置文件")
            return False

        # 加载地图配置
        map_config = self.load_map_yaml(yaml_path)
        if map_config is None:
            self.logger.error("配置文件读取失败")
            return False

        # 从YAML配置中读取参数
        self.logger.info("地图配置:")
        self.logger.info(f"  图像文件: {map_config.get('image', '未设置')}")
        self.logger.info(f"  分辨率: {map_config.get('resolution', '未设置')} m/pixel")
        self.logger.info(f"  原点: {map_config.get('origin', '未设置')}")
        self.logger.info(f"  占用阈值: {map_config.get('occupied_thresh', 0.65)}")
        self.logger.info(f"  自由阈值: {map_config.get('free_thresh', 0.196)}")
        self.logger.info(f"  negate: {map_config.get('negate', 0)}")

        resolution = map_config.get("resolution", 0.05)
        origin = map_config.get("origin", [0.0, 0.0, 0.0])
        occ_th = map_config.get("occupied_thresh", 0.65)
        free_th = map_config.get("free_thresh", 0.196)
        negate = map_config.get("negate", 0)

        self.logger.info(f"地图分辨率: {resolution}")

        height, width = ros_map.shape

        # 将世界坐标原点转换为地图坐标
        origin_x, origin_y = self.world_to_map(0, 0, origin, resolution)
        # 注意：图像坐标系Y轴向下，地图坐标系Y轴向上，需要翻转
        origin_y = height - origin_y - 1

        # 检查原点是否在地图范围内
        if not (0 <= origin_x < width and 0 <= origin_y < height):
            self.logger.error(
                f"原点 ({origin_x}, {origin_y}) 超出地图范围 ({width}, {height})"
            )
            return False

        self.logger.info(f"地图原点: ({origin_x}, {origin_y})")

        # 将原始像素值转换为 ROS 地图格式
        # 模拟 map_server 的处理逻辑
        if negate:
            color_avg = 255 - ros_map.astype(np.float64)
        else:
            color_avg = ros_map.astype(np.float64)

        occ = (255 - color_avg) / 255.0

        ros_map = np.zeros_like(ros_map, dtype=np.int8)
        ros_map[occ > occ_th] = 100  # 障碍物
        ros_map[occ < free_th] = 0  # 自由空间
        ros_map[(occ >= free_th) & (occ <= occ_th)] = -1  # 未知区域

        # 统计地图内容
        free_count = np.sum(ros_map == 0)
        obstacle_count = np.sum(ros_map == 100)
        unknown_count = np.sum(ros_map == -1)

        print(f"\n地图内容统计:")
        print(f"  自由空间: {free_count} 像素")
        print(f"  障碍物: {obstacle_count} 像素")
        print(f"  未知区域: {unknown_count} 像素")

        # 4. 计算原点在地图中的位置
        origin_mx, origin_my = self.world_to_map(0, 0, origin, resolution)

        # 注意：图像坐标系Y轴向下，地图坐标系Y轴向上，需要翻转
        origin_my = height - origin_my - 1

        print(f"\n原点在地图中的位置: ({origin_mx}, {origin_my})")

        # 检查原点是否在地图范围内
        if origin_mx < 0 or origin_mx >= width or origin_my < 0 or origin_my >= height:
            print(f"错误: 原点不在地图范围内")
            return False

        # 检查原点是否为自由空间 (ROS地图中0表示自由空间)
        if ros_map[origin_y, origin_x] != 0:
            origin_value = ros_map[origin_y, origin_x]
            if origin_value == 100:
                self.logger.warning("原点位置是障碍物！")
            elif origin_value == -1:
                self.logger.warning("原点位置是未知区域！")
            else:
                self.logger.warning(f"原点位置值异常: {origin_value}")

            # 尝试在原点附近查找自由空间，使用聚类算法避免噪点
            self.logger.info("尝试在原点附近查找自由空间...")
            found = False

            # 收集原点附近的所有自由空间点
            nearby_free_cells = []
            search_radius = 100  # 扩大搜索半径

            for dy in range(-search_radius, search_radius + 1):
                for dx in range(-search_radius, search_radius + 1):
                    ny, nx = origin_y + dy, origin_x + dx
                    if 0 <= nx < width and 0 <= ny < height and ros_map[ny, nx] == 0:
                        nearby_free_cells.append((nx, ny))

            if len(nearby_free_cells) > 0:
                # 使用聚类算法过滤自由空间点
                filtered_free_cells = self.filter_isolated_cells(
                    nearby_free_cells,
                    20,
                )

                if len(filtered_free_cells) > 0:
                    # 选择距离原点最近的有效自由空间点
                    best_distance = float("inf")
                    best_point = None

                    for fx, fy in filtered_free_cells:
                        distance = ((fx - origin_x) ** 2 + (fy - origin_y) ** 2) ** 0.5
                        if distance < best_distance:
                            best_distance = distance
                            best_point = (fx, fy)

                    if best_point:
                        origin_x, origin_y = best_point
                        self.logger.info(
                            f"找到附近的自由空间集群: ({origin_x}, {origin_y})"
                        )
                        found = True
                    else:
                        self.logger.warning("找到自由空间但聚类过滤后为空")
                else:
                    self.logger.warning("找到自由空间但聚类过滤后为空")
            else:
                self.logger.warning("原点附近没有找到自由空间")

            if not found:
                self.logger.error("无法在原点附近找到合适的自由空间")
                return False

        # 创建掩码，floodFill需要比图像大2的掩码
        mask = np.zeros((height + 2, width + 2), dtype=np.uint8)

        # 将ROS地图转换为适合floodFill的格式
        # 0 = 自由空间, 100 = 障碍物, -1 = 未知区域
        # 转换为: 0 = 自由空间, 其他 = 不可通行
        flood_map = np.where(ros_map == 0, 0, 255).astype(np.uint8)

        # 使用floodFill填充所有连通的自由空间
        num_filled, _, _, _ = cv2.floodFill(
            flood_map,  # 输入图像（会被修改）
            mask,  # 掩码
            (origin_x, origin_y),  # 种子点
            128,  # 填充值
            0,  # loDiff
            0,  # upDiff
            cv2.FLOODFILL_MASK_ONLY,  # 只修改掩码
        )

        # 提取填充区域（mask的值为1表示已填充）
        visited = mask[1 : height + 1, 1 : width + 1] > 0

        # 统计探索的像素数
        explored_count = num_filled

        # 查找与已探索区域相邻的未知区域
        unknown_cells = []
        reached_unknown = False

        # 使用形态学膨胀找到已探索区域的边界
        kernel = np.ones((3, 3), np.uint8)
        dilated = cv2.dilate(visited.astype(np.uint8), kernel, iterations=1)
        boundary = dilated - visited.astype(np.uint8)

        # 在边界上查找未知区域
        for y in range(height):
            for x in range(width):
                if boundary[y, x] > 0 and ros_map[y, x] == -1:
                    unknown_cells.append((x, y))
                    if not reached_unknown:
                        reached_unknown = True
                        self.logger.info(f"发现未知区域: ({x}, {y})")

        # 过滤孤立的未知区域
        filtered_unknown_cells = self.filter_isolated_cells(
            unknown_cells, self.min_cluster_size
        )

        self.logger.info(f"探索了 {explored_count} 个像素")
        self.logger.info(f"发现未知区域点数: {len(unknown_cells)}")
        self.logger.info(f"过滤后未知区域点数: {len(filtered_unknown_cells)}")
        self.logger.info(
            f"已过滤掉 {len(unknown_cells) - len(filtered_unknown_cells)} 个孤立/稀疏的未知点"
        )

        # 判断是否真的到达了有效的未知区域
        reached_valid_unknown = len(filtered_unknown_cells) > 0

        if reached_valid_unknown:
            self.logger.info("✓ 从原点可以到达未知区域，地图不是封闭的")
        else:
            self.logger.info("✗ 从原点无法到达未知区域，地图是封闭的")

        # 生成可视化图像
        if self.enable_visualization:
            self._create_visualization(
                ros_map,
                visited,
                unknown_cells,
                filtered_unknown_cells,
                origin_x,
                origin_y,
            )

        self.logger.info(f"\n搜索完成!")
        self.logger.info(f"  探索的自由空间像素: {explored_count}")
        self.logger.info(f"  发现的有效未知区域像素: {len(filtered_unknown_cells)}")

        return not reached_valid_unknown  # 返回True表示封闭，False表示不封闭

    def _create_visualization(
        self,
        ros_map,
        visited,
        unknown_cells,
        filtered_unknown_cells,
        origin_x,
        origin_y,
    ):
        """创建可视化图像 - 参考原始map_enclosure_checker.py的方法"""
        try:
            height, width = ros_map.shape

            # 创建彩色可视化地图
            vis_map = np.zeros((height, width, 3), dtype=np.uint8)

            # 自由空间 = 绿色（不可达）
            # vis_map[ros_map == 0] = [0, 255, 0]
            vis_map[ros_map == 0] = [0, 0, 0]
            # 标记已探索的区域为白色（可达）
            vis_map[visited & (ros_map == 0)] = [255, 255, 255]
            # 障碍物 = 黑色
            vis_map[ros_map == 100] = [0, 0, 0]
            # 未知区域 = 灰色
            vis_map[ros_map == -1] = [128, 128, 128]

            # 标记原点为红色十字
            cv2.drawMarker(
                vis_map, (origin_x, origin_y), (0, 0, 255), cv2.MARKER_CROSS, 20, 2
            )

            # 标记过滤后的未知区域为蓝色
            for nx, ny in filtered_unknown_cells:
                if 0 <= nx < width and 0 <= ny < height:
                    cv2.circle(vis_map, (nx, ny), 2, (255, 0, 0), -1)

            # 标记被过滤掉的孤立点为蓝色
            filtered_out = set(unknown_cells) - set(filtered_unknown_cells)
            for nx, ny in list(filtered_out):
                if 0 <= nx < width and 0 <= ny < height:
                    # cv2.circle(vis_map, (nx, ny), 1, (0, 255, 255), -1)
                    cv2.circle(vis_map, (nx, ny), 1, (255, 0, 0), -1)

            # 保存可视化地图 - 保存到地图文件同一目录
            if self.enable_visualization:
                # 获取地图文件所在目录
                map_dir = os.path.dirname(self.map_path)
                map_name = os.path.splitext(os.path.basename(self.map_path))[0]

                # 保存带标记的可视化地图
                output_vis_path = os.path.join(
                    map_dir, f"{map_name}_enclosure_check.png"
                )
                cv2.imwrite(output_vis_path, vis_map)
                self.logger.info(f"可视化图像已保存到: {output_vis_path}")

                # 保存转换后的ROS地图（无标记）
                ros_map_vis = np.zeros((height, width, 3), dtype=np.uint8)
                ros_map_vis[ros_map == 0] = [255, 255, 255]  # 自由空间 = 白色
                ros_map_vis[ros_map == 100] = [0, 0, 0]  # 障碍物 = 黑色
                ros_map_vis[ros_map == -1] = [205, 205, 205]  # 未知区域 = 浅灰色

                output_ros_path = os.path.join(map_dir, f"{map_name}_ros_format.png")
                cv2.imwrite(output_ros_path, ros_map_vis)
                self.logger.info(f"ROS格式地图已保存到: {output_ros_path}")

                # 输出说明
                self.logger.info(f"\n已保存可视化结果:")
                self.logger.info(f"  1. 封闭性检查图: {output_vis_path}")
                self.logger.info(f"     - 红色十字 = 原点位置")
                self.logger.info(f"     - 白色 = 原点可达的空间")
                self.logger.info(f"     - 黑色 = 原点不可达的空间")
                self.logger.info(f"     - 灰色 = 未知区域")
                self.logger.info(f"     - 蓝色 = 未知区域边界")
                self.logger.info(f"  2. ROS格式地图: {output_ros_path}")
                self.logger.info(f"     - 白色 = 自由空间 (0)")
                self.logger.info(f"     - 黑色 = 障碍物 (100)")
                self.logger.info(f"     - 灰色 = 未知区域 (-1)")

        except Exception as e:  # pylint: disable=broad-except
            self.logger.exception(f"可视化图像创建失败，详细错误信息:{e}")

    def run(self):
        """运行节点"""
        self.logger.info("地图封闭性检查节点已启动")

        # 如果设置了地图路径，自动检查一次
        if self.map_path:
            self.logger.info("正在自动检查地图封闭性...")
            try:
                is_enclosed = self.check_map_enclosure_from_origin(self.map_path)
                if is_enclosed:
                    self.logger.info("检查结果: 地图是封闭的")
                else:
                    self.logger.info("检查结果: 地图不是封闭的")

                self.logger.info("检查完成，程序即将退出")

            except Exception as e:  # pylint: disable=broad-except
                self.logger.exception(f"自动检查失败，详细错误信息:{e}")
        else:
            self.logger.info("未设置地图路径，程序即将退出")


def main():
    """主函数"""
    try:
        checker = MapEnclosureChecker()
        checker.run()
    except rospy.ROSInterruptException:
        pass
    except Exception as e:  # pylint: disable=broad-except
        rospy.logerr(f"Map Enclosure Checker node failed, detailed error: {e}")


if __name__ == "__main__":
    main()
