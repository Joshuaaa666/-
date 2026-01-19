#!/usr/bin/env python3
# Copyright 2025 Tencent. All rights reserved.
import os
import re
import shutil
import subprocess

from embodied_perception.common.utils.colored_logger import ColoredLogger


class MapSaver:
    """
    Map Saver Utility Class

    This class provides functionality to save octomap as 2D and 3D map files,
    handle YAML file fixes, and manage file operations.
    """

    def __init__(self, map_filename='occ_map', map_root=None):
        self.map_filename = map_filename
        self.logger = ColoredLogger.get_logger(__name__)
        self.map_root = map_root
        if self.map_root is not None:
            # Check if map_root directory exists, create if not
            if not os.path.exists(self.map_root):
                self.logger.info(f"map_root目录不存在，正在创建: {self.map_root}")
                os.makedirs(self.map_root, exist_ok=True)
                self.logger.info(f"成功创建map_root目录: {self.map_root}")
            elif not os.path.isdir(self.map_root):
                raise ValueError(f"map_root路径存在但不是目录: {self.map_root}")
        else:
            raise ValueError(f"必须设置地图根目录")

        self.active_processes = []  # Track active processes for cleanup
        self.map_saver_process = None  # Current map_saver process

    def save_2d_map(self, custom_filename=None):
        """Save 2D map using map_server"""
        # Use custom filename if provided, otherwise use instance default
        filename = custom_filename or self.map_filename

        try:
            cmd = ["rosrun", "map_server", "map_saver", "map:=/projected_map", "-f", filename]

            self.logger.info(f"执行地图保存命令: {' '.join(cmd)}")
            self.logger.info(f"地图将保存为: {filename}.yaml 和 {filename}.pgm")
            self.map_2d_saver_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )

            # Add to active processes for cleanup
            self.active_processes.append(self.map_2d_saver_process)

            # Wait for map_saver to complete
            stdout, stderr = self.map_2d_saver_process.communicate(timeout=5)

            if self.map_2d_saver_process.returncode == 0:
                self.logger.info(f"地图保存成功: {filename}.yaml, {filename}.pgm")
                self.logger.info(f"输出: {stdout.decode()}")

                # Fix the -nan issue in the YAML file
                if self._fix_yaml_origin(filename):
                    self.logger.info("YAML文件已自动修复")
                else:
                    self.logger.warning("YAML文件修复失败，请手动检查origin字段")

                return True
            else:
                self.logger.error(f"地图保存失败，返回码: {self.map_2d_saver_process.returncode}")
                self.logger.error(f"错误信息: {stderr.decode()}")
                return False

        except subprocess.TimeoutExpired:
            self.logger.error("地图保存超时")
            if self.map_2d_saver_process:
                self.map_2d_saver_process.kill()
                # Remove from active processes
                if self.map_2d_saver_process in self.active_processes:
                    self.active_processes.remove(self.map_2d_saver_process)
            return False
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"保存地图时发生错误: {e}")
            return False

    def save_3d_map(self, custom_filename=None):
        """Save octomap as 3D map file directly to target directory"""
        # Use custom filename if provided, otherwise use instance default
        filename = custom_filename or self.map_filename

        try:
            # Define target directory
            target_dir = self.map_root

            # Define target file path
            target_path = os.path.join(target_dir, f"{filename}.bt")

            cmd = ["rosrun", "octomap_server", "octomap_saver", "-f", target_path]

            self.logger.info(f"执行3D地图保存命令: {' '.join(cmd)}")
            self.logger.info(f"3D地图将直接保存到: {target_path}")

            self.map_3d_saver_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )

            # Add to active processes for cleanup
            self.active_processes.append(self.map_3d_saver_process)

            self.logger.warning("等待3D地图保存完成...对于大型地图，这可能需要一些时间...")
            # Wait for octomap_saver to complete (increased timeout for large maps)
            stdout, stderr = self.map_3d_saver_process.communicate(timeout=120)

            if self.map_3d_saver_process.returncode == 0:
                self.logger.info(f"3D地图保存成功: {target_path}")
                self.logger.info(f"输出: {stdout.decode()}")
                # Remove from active processes after successful completion
                if self.map_3d_saver_process in self.active_processes:
                    self.active_processes.remove(self.map_3d_saver_process)
                return True
            else:
                self.logger.error(f"3D地图保存失败，返回码: {self.map_3d_saver_process.returncode}")
                self.logger.error(f"错误信息: {stderr.decode()}")
                # Remove from active processes after failure
                if self.map_3d_saver_process in self.active_processes:
                    self.active_processes.remove(self.map_3d_saver_process)
                return False

        except subprocess.TimeoutExpired:
            self.logger.error("3D地图保存超时")
            if self.map_3d_saver_process:
                self.map_3d_saver_process.kill()
                # Remove from active processes
                if self.map_3d_saver_process in self.active_processes:
                    self.active_processes.remove(self.map_3d_saver_process)
            return False
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"保存3D地图时发生错误: {e}")
            return False

    def _fix_yaml_origin(self, yaml_filename):
        """Fix -nan issue in YAML file origin field"""
        try:
            yaml_path = f"{yaml_filename}.yaml"

            # Read the file
            with open(yaml_path, 'r') as file:
                original_content = file.read()

            # Print original file content
            self.logger.info(f"修复前的完整文件内容 ({yaml_path}):")
            print("=" * 50)
            print(original_content)
            print("=" * 50)

            # Replace -nan with 0 in the origin line
            # Pattern matches: origin: [x, y, -nan] and replaces -nan with 0
            pattern = r'(origin:\s*\[.*?,.*?,\s*)-?nan(\s*\])'
            replacement = r'\g<1>0\g<2>'

            fixed_content = re.sub(pattern, replacement, original_content)

            # Check if any changes were made
            if fixed_content == original_content:
                self.logger.info("YAML文件中未发现-nan，无需修复")
                return True

            # Print fixed file content
            self.logger.info(f"修复后的完整文件内容 ({yaml_path}):")
            print("=" * 50)
            print(fixed_content)
            print("=" * 50)

            # Write back the fixed content
            with open(yaml_path, 'w') as file:
                file.write(fixed_content)

            self.logger.info(f"已修复 {yaml_path} 中的 origin -nan 问题")
            return True

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"修复YAML文件时发生错误: {e}")
            return False

    def move_to_map_dir(self, custom_filename=None):
        """Move generated 2D map files to the target directory"""
        # Use custom filename if provided, otherwise use instance default
        filename = custom_filename or self.map_filename

        try:
            # Define target directory
            target_dir = self.map_root

            # Define source file paths (current working directory)
            yaml_source = f"{filename}.yaml"
            pgm_source = f"{filename}.pgm"

            # Define target file paths
            yaml_target = os.path.join(target_dir, f"{filename}.yaml")
            pgm_target = os.path.join(target_dir, f"{filename}.pgm")

            # Move 2D map files if they exist
            moved_files = []

            if os.path.exists(yaml_source):
                shutil.move(yaml_source, yaml_target)
                moved_files.append(f"{filename}.yaml")
                self.logger.info(f"已移动 {yaml_source} 到 {yaml_target}")
            else:
                self.logger.error(f"YAML文件不存在: {yaml_source}")

            if os.path.exists(pgm_source):
                shutil.move(pgm_source, pgm_target)
                moved_files.append(f"{filename}.pgm")
                self.logger.info(f"已移动 {pgm_source} 到 {pgm_target}")
            else:
                self.logger.error(f"PGM文件不存在: {pgm_source}")

            if not moved_files:
                self.logger.error("没有找到要移动的2D地图文件")
            else:
                self.logger.info(f"成功将地图文件移动至: {target_dir}")

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"移动地图文件时发生错误: {e}")

    def save_map(self, custom_filename=None, save_2d=True, save_3d=True):
        """
        Save octomap as 2D and/or 3D map files

        Args:
            custom_filename (str, optional): Custom filename for the maps
            save_2d (bool): Whether to save 2D map (default: True)
            save_3d (bool): Whether to save 3D map (default: True)
        """
        filename = custom_filename or self.map_filename

        success = True

        if save_2d:
            if self.save_2d_map(filename):
                self.move_to_map_dir(filename)
            else:
                success = False

        if save_3d:
            if not self.save_3d_map(filename):
                success = False

        return success

    def set_map_filename(self, filename):
        """Set the default map filename"""
        self.map_filename = filename

    def cleanup_processes(self):
        """Clean up any active map saving processes"""
        if not self.active_processes:
            return

        self.logger.info("清理MapSaver活动进程...")

        for process in self.active_processes[:]:  # Create a copy to iterate
            if process and process.poll() is None:  # Process is still running
                try:
                    process.terminate()
                    process.wait(timeout=3)
                    self.logger.info(f"进程 {process.pid} 已正常终止")
                except subprocess.TimeoutExpired:
                    process.kill()
                    self.logger.info(f"进程 {process.pid} 已强制终止")
                except Exception as e:  # pylint: disable=broad-except
                    self.logger.error(f"终止进程 {process.pid} 时发生错误: {e}")

            # Remove from active processes
            self.active_processes.remove(process)

        # Clear the current map_saver_process reference
        self.map_saver_process = None
        self.logger.info("MapSaver进程清理完成")

    def has_active_processes(self):
        """Check if there are any active processes"""
        return any(p and p.poll() is None for p in self.active_processes)
