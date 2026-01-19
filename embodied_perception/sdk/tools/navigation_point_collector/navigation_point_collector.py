# Copyright 2025 Tencent. All rights reserved.
import time
import json
import argparse
import numpy as np
from scipy.spatial.transform import Rotation

from embodied_perception.sdk.tools.navigation_point_collector.location_name_extractor import LocationNameExtractor
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.sdk.tools.navigation_point_collector import location_name_mapping
from embodied_perception.common.utils.json_saver import JsonSaver
from embodied_perception.common.utils.json_loader import JsonLoader
from embodied_perception.common.utils.colored_logger import ColoredLogger


class NavigationPointCollector:
    """Navigation point collector class for collecting and managing scene navigation point information"""

    def __init__(self, target_frame, source_frame, pre_build_file, corpus_file, output_file):
        """
        Initialize navigation point collector

        Args:
            target_frame: Target coordinate frame for TF messages
            source_frame: Source coordinate frame for TF messages
            pre_build_file: Load pre-build navigation points from a file
            corpus_file: Corpus file path for obtaining preset scene names
            output_file: Output file path to save collected navigation points
        """
        self.target_frame = target_frame
        self.source_frame = source_frame
        self.pre_build_file = pre_build_file
        self.corpus_file = corpus_file
        self.output_file = output_file

        self.scene_navigation_points = {}
        self._initialize_ros()

        self.logger = ColoredLogger.get_logger(__name__)
        self._load_preset_scenes()
        self._create_output_directory()
        if self.pre_build_file:
            self._load_pre_build_file()

    def _initialize_ros(self):
        """Initialize ROS node and related components"""
        self.stop_handler = RosBridge.create_stop_handler()
        self.tf_listener = RosBridge.create_tf_listener()
        time.sleep(1.0)

    def _load_preset_scenes(self):
        """Load preset scene mapping"""
        self.preset_scene_mapping = {}
        if self.corpus_file:
            try:
                extractor = LocationNameExtractor(self.corpus_file)
                if extractor.validate_file():
                    self.logger.info("文件验证成功")
                    location_names = extractor.get_location_names_as_dict()
                    self.logger.info(f"提取位置名称（共 {len(location_names)} 个）")
                    self.preset_scene_mapping = location_names
                else:
                    raise ValueError(f"语料库文件验证失败：{self.corpus_file}")
            except FileNotFoundError:
                raise ValueError(f"语料库文件未找到：{self.corpus_file}")
            except ValueError as e:
                raise ValueError(f"语料库文件格式无效：{e}")
            except Exception as e:  # pylint: disable=broad-except
                raise ValueError(f"加载语料库文件失败：{e}")
        else:
            self.preset_scene_mapping = location_name_mapping.PRESET_CUSTOM_NAV_POINT_MAPPING

    def _create_output_directory(self):
        """Create output directory if it doesn't exist"""
        import os
        data_dir = os.path.dirname(self.output_file)
        if os.path.dirname(data_dir) and not os.path.exists(data_dir):
            os.makedirs(data_dir)
            self.logger.info(f"Created directory: {data_dir}")

    def _load_pre_build_file(self):
        """Load pre-build navigation points from file"""
        try:
            self.scene_navigation_points = JsonLoader().load(self.pre_build_file)
            self.logger.info(f"成功从 {self.pre_build_file} 加载预构建导航点数据")
            self.logger.info(f"已加载 {len(self.scene_navigation_points)} 个场景的数据")
            self._show_scene_navigation_points()
        except FileNotFoundError:
            raise ValueError(f"预构建文件 {self.pre_build_file} 不存在")
        except json.JSONDecodeError as e:
            raise ValueError(f"解析预构建文件失败: {e}")
        except Exception as e:  # pylint: disable=broad-except
            raise ValueError(f"加载预构建文件时发生错误: {e}")

    def _show_scene_navigation_points(self):
        """Display current scene navigation points status"""
        print("-" * 50)

        collected_scenes = []
        uncollected_scenes = []

        for num, scene_name in self.preset_scene_mapping.items():
            if scene_name in self.scene_navigation_points:
                collected_scenes.append(f"{num}:{scene_name}")
            else:
                uncollected_scenes.append(f"{num}:{scene_name}")

        print("已收集导览点位（绿色）:")
        if collected_scenes:
            print(f"\033[92m{' '.join(collected_scenes)}\033[0m")

        print("未收集导览点位（白色）:")
        if uncollected_scenes:
            print(' '.join(uncollected_scenes))

        collected_scenes_set = set(self.scene_navigation_points.keys())
        preset_scenes = set(self.preset_scene_mapping.values())
        new_scenes = collected_scenes_set - preset_scenes

        if new_scenes:
            print("\n新增场景（不在预设列表中）:")
            new_scene_list = [f"{scene_name}" for scene_name in sorted(new_scenes)]
            print(f"\033[93m{' '.join(new_scene_list)}\033[0m")

        print("-" * 50)

    def get_scene_name(self, delete_mode=False):
        """Get scene name"""
        while not RosBridge.should_exit(self.stop_handler):
            # Display current collection status
            self._show_scene_navigation_points()

            # Display available options
            print("步骤1: 输入Scene名称或选择预设场景:")
            for num, name in self.preset_scene_mapping.items():
                print(f"  {num}: {name}")

            if delete_mode:
                user_input = input("\033[91m输入待清除的场景名称或数字（输入-1跳过当前操作）: \033[0m")
            else:
                user_input = input("输入场景名称或数字（输入-1跳过当前操作）: ")

            if user_input == '':
                continue

            # Check if input is a number and exists in mapping
            if user_input.isdigit():
                num = int(user_input)
                if num in self.preset_scene_mapping:
                    scene_name = self.preset_scene_mapping[num]
                else:
                    self.logger.info(f"无效的数字选项，请重试")
                    continue
            elif user_input == '-1':
                return None
            else:
                scene_name = user_input

            return scene_name

    def get_yaw_quaternion(self, quat):
        """Extract quaternion containing only yaw from input quaternion"""
        # [x, y, z, w]
        x, y, z, w = quat

        # Calculate yaw angle (rotation around Z axis)
        yaw = np.arctan2(2 * (w * z + x * y), 1 - 2 * (y**2 + z**2))

        # Generate quaternion containing only yaw (rotation around Z axis)
        yaw_quat = Rotation.from_euler('z', yaw).as_quat()  # [x, y, z, w]

        return yaw_quat

    def get_tf_message(self, scene_name):
        """Get TF message and record navigation point"""
        try:
            # Get TF message
            translation, quaternion = RosBridge.lookup_transform(
                self.tf_listener,
                self.target_frame,
                self.source_frame,
                RosBridge.get_time(),
                timeout=0.5
            )

            # The same scene can record multiple point information
            if scene_name not in self.scene_navigation_points:
                self.scene_navigation_points[scene_name] = {'pose': [], 'navigation_point': []}

            scene_data = self.scene_navigation_points[scene_name]
            scene_data['pose'].append({'position': translation, 'rotation': quaternion})

            # Quaternion: [x, y, z, w]
            quat_only_yaw = self.get_yaw_quaternion(quaternion)
            t_without_z = [translation[0], translation[1], 0.0]
            scene_data['navigation_point'].append({
                'position': t_without_z,
                'rotation': quat_only_yaw.tolist()
            })

            self.logger.info(f"Collect navigation_point for scene '{scene_name}':\n {scene_data}")
        except Exception as e:  # pylint: disable=broad-except
            self.logger.info(f"获取TF消息失败: {str(e)}")

    def _check_json(self):
        """Check JSON data integrity"""
        # Get all values from preset_scene_mapping
        required_values = set(self.preset_scene_mapping.values())

        # Check if scene_navigation_points contains all required_values
        if isinstance(self.scene_navigation_points, dict):
            actual_values = set(self.scene_navigation_points.keys())
        elif isinstance(self.scene_navigation_points, list):
            actual_values = set(self.scene_navigation_points)
        else:
            raise ValueError("scene_navigation_points must be a dict or list")

        # Calculate missing values
        missing_values = required_values - actual_values
        if missing_values:
            self.logger.warning(f"未采集导览信息的场景: {missing_values}")

        return required_values.issubset(actual_values)

    def collect_points(self):
        """Start collecting navigation points"""
        scene_name = None
        while not RosBridge.should_exit(self.stop_handler):
            user_input = input("\033[92m输入n/N选择场景 | 回车采集当前场景导航点 | 输入d/D选择场景并清空其信息 | 输入f/F保存导航点信息并退出\n\033[0m")
            if user_input.lower() == 'n':
                scene_name = self.get_scene_name()
            elif user_input.lower() == 'd':
                # Let the user choose the scene to clear
                target_scene = self.get_scene_name(delete_mode=True)
                if target_scene is None:
                    scene_name = None
                elif target_scene in self.scene_navigation_points:
                    del self.scene_navigation_points[target_scene]
                    self.logger.info(f"已清除场景 '{target_scene}' 的导航点信息")
                    scene_name = None
                else:
                    self.logger.warning(f"场景 '{target_scene}' 不存在，无法执行删除操作")
                    scene_name = None
            elif user_input.lower() == 'f':
                self.logger.info(f"当前场景导航点\n: {self.scene_navigation_points}")
                _ = self._check_json()
                JsonSaver().save(self.scene_navigation_points, self.output_file)
                break
            elif user_input == '' and scene_name is not None:
                # Press `Enter`
                self.get_tf_message(scene_name)
            else:
                self.logger.warning("无效输入，请重试")

    def get_collected_points(self):
        """Get collected navigation points"""
        return self.scene_navigation_points

    def run(self):
        """Run navigation point collector"""
        self.collect_points()


def main():
    # Initialize ROS node
    ros_node = RosBridge.init_node("NavigationPointCollectorNode")

    """Command line entry function"""
    parser = argparse.ArgumentParser(description='Navigation Point Collector')
    parser.add_argument('--target_frame', type=str, default='xman/world_link',
                        help='The target frame of the TF message')
    parser.add_argument('--source_frame', type=str, default='base_link',
                        help='The source frame of the TF message')
    parser.add_argument('--pre_build_file', type=str, default='',
                        help='Load pre-build navigation points from a file')
    parser.add_argument('--corpus_file', type=str, default='',
                        help='Get a list of point names from a corpus file')
    parser.add_argument('--output_file', type=str,
                        default='tools/navigation_point_collector/data/navigation_points.json',
                        help='File path to save collected navigation points')
    args = parser.parse_args()

    collector = NavigationPointCollector(
        target_frame=args.target_frame,
        source_frame=args.source_frame,
        pre_build_file=args.pre_build_file,
        corpus_file=args.corpus_file,
        output_file=args.output_file
    )

    collector.run()

    RosBridge.shutdown(ros_node)


if __name__ == "__main__":
    main()
