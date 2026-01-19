#!/usr/bin/env python3

# Copyright 2025 Tencent. All rights reserved.

import tkinter as tk
from tkinter import ttk
import rospy
import cv2
from PIL import Image, ImageTk
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.sdk.pipeline.workflow import WorkFlow
from embodied_perception.sdk.utils.config_loader import ConfigLoader


# Template prompts list on GUI client
TEMPLATE_PROMPTS = [
    "你面前有什么？",
    "请帮我找一盆开着粉色花的植物",
    "请帮我找一盆盆栽",
    "我需要扔垃圾，请帮我找个垃圾桶",
    "我手有点脏，请给我找洗手液和纸巾",
    "请帮我找一个用于视频会议的电视",
    "我想搬东西出去, 有什么拖运工具可以使用",
    "你有看到过冰箱吗？冰箱是什么颜色, 是关闭还是打开的？",
    "帮我找一张浅棕色的小圆桌",
    "这些房间里一共有多少把椅子",
    "请帮我找一个会议室开会",
    "推荐个安静的地方打电话",
    "推荐个地方，我想做杯咖啡",
    "有看到过一台笔记本电脑吗？他是放在桌子上还是在柜台上？",
    "有看到过洗手液吗，我记得是不是放在餐桌上？"
]


class GuiDemo:
    def __init__(self, ros_node, stop_handler, robot_config, client_config):
        """
        Initializes the GUI client

        Args:
            ros_node: ROS node
            stop_handler: Stop handler
            robot_config_path: Path to the robot configuration file
            robot_id: Robot ID (optional)
            has_planning: Whether to enable planning (optional)
        """
        self.has_perception = rospy.get_param("~has_perception")
        self.has_planning = rospy.get_param("~has_planning")
        self.workflow = WorkFlow(ros_node, stop_handler, client_config)
        self.stop_handler = stop_handler
        self.ros_node = ros_node
        self.client_template_prompts = TEMPLATE_PROMPTS
        # Create GUI
        self.root = tk.Tk()
        self.root.title("Perception Query and Planning Interface")
        self._init_gui()
        self.workflow.set_log_func(self._log)
        self.workflow.set_display_func(self._update_image)
        # If the CheckButton is toggled, call the callback
        if self.enable_pointcloud_toggle.get():
            self._on_enable_pointcloud_toggled()
        self._on_query_pressed(None)

    def _init_gui(self):
        """
        Initializes the GUI components.

        This function creates the main window, left pane for image display,
        right pane for controls and results, and adds buttons and labels to the
        input frame.
        """
        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True)

        # Left pane for image display
        left_frame = ttk.Frame(main_pane)
        main_pane.add(left_frame, weight=1)

        # Image display canvas
        self.canvas = tk.Canvas(left_frame, width=640, height=480)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.tk_image = None  # Keep reference to avoid garbage collection

        # Right pane for controls and results
        right_frame = ttk.Frame(main_pane)
        main_pane.add(right_frame, weight=1)

        # Create text input
        self.input_frame = ttk.Frame(right_frame, padding=10)
        self.input_frame.pack(fill=tk.X)
        ttk.Label(self.input_frame, text="Text Prompt:").pack(side=tk.LEFT)
        self.text_input = ttk.Combobox(self.input_frame, width=28, values=self.client_template_prompts)
        self.text_input.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        self.text_input.bind("<Return>", self._on_query_pressed)
        # Add submit button
        submit_btn = ttk.Button(self.input_frame, text="Query",
                              command=lambda: self._on_query_pressed(None))
        submit_btn.pack(side=tk.LEFT)
        # Add human interact button
        if self.has_planning:
            plan_btn = ttk.Button(self.input_frame, text="Plan",
                                command=lambda: self._on_plan_pressed(None))
            plan_btn.pack(side=tk.LEFT)
        # Add clear button
        clear_btn = ttk.Button(self.input_frame, text="Clear",
                              command=lambda: self._on_clear_pressed(None))
        clear_btn.pack(side=tk.LEFT)
        visualize_btn = ttk.Button(self.input_frame, text="Visualize",
                              command=lambda: self._on_visualize_pressed(None))
        visualize_btn.pack(side=tk.LEFT)
        goal_btn = ttk.Button(self.input_frame, text="Goal",
                              command=lambda: self._on_goal_pressed(None))
        goal_btn.pack(side=tk.LEFT)
        # Add save button
        save_btn = ttk.Button(self.input_frame, text="Save",
                              command=lambda: self._on_save_graph(None))
        save_btn.pack(side=tk.LEFT, padx=5)

        # Add pointcloud enable button
        self.enable_pointcloud_toggle = tk.BooleanVar(value=True)
        enable_pointcloud_button = ttk.Checkbutton(self.input_frame, text="EnablePCL",
                                   variable=self.enable_pointcloud_toggle,
                                   command=self._on_enable_pointcloud_toggled)
        enable_pointcloud_button.pack(side=tk.LEFT, padx=5)
        # Create result display
        self.result_text = tk.Text(right_frame, height=15, wrap=tk.WORD)
        self.result_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

    def _update_canvas(self, color_image):
        """
        Updates the canvas with the provided color image.
        """
        # Converts BGR to RGB
        rgb_image = cv2.cvtColor(color_image, cv2.COLOR_BGR2RGB)

        # Resizes image to fit canvas
        h, w = rgb_image.shape[:2]
        canvas_w = self.canvas.winfo_width()
        canvas_h = self.canvas.winfo_height()
        scale = min(canvas_w/w, canvas_h/h)
        new_size = (int(w*scale), int(h*scale))
        if new_size[0] == 0 or new_size[1] == 0:
            return
        resized = cv2.resize(rgb_image, new_size, interpolation=cv2.INTER_AREA)

        # Converts to Tkinter PhotoImage
        img = Image.fromarray(resized)
        self.tk_image = ImageTk.PhotoImage(image=img)

        # Updates canvas
        self.canvas.delete("all")
        self.canvas.create_image(canvas_w//2, canvas_h//2,
                               image=self.tk_image, anchor=tk.CENTER)

    def _update_image(self, image):
        """
        Updates the canvas with the provided image.
        """
        self.root.after(0, self._update_canvas, image)

    def _update_text(self, content, clear):
        """
        Updates the displayed text.
        """
        if clear:
            self.result_text.delete(1.0, tk.END)
        # Configure tag for error messages
        self.result_text.tag_configure('error', foreground='red')
        # Insert new content
        self.result_text.insert(tk.END, content + "\n")
        # Auto-scroll to bottom
        self.result_text.see(tk.END)
        self.result_text.update()

    def _log(self, content, level='info'):
        clear = False
        self.root.after(0, self._update_text, content, clear)

    def _on_enable_pointcloud_toggled(self):
        """Toggles GUI elements visibility"""
        toggled = self.enable_pointcloud_toggle.get()
        self._log(f"Enable pointcloud: {toggled}")

    def _on_query_pressed(self, event):
        text_prompt = self.text_input.get()
        self.text_input.delete(0, tk.END)
        self.workflow.query(text_prompt, self.enable_pointcloud_toggle.get())

    def _on_plan_pressed(self, event):
        text_prompt = self.text_input.get()
        self.text_input.delete(0, tk.END)
        self.workflow.plan(text_prompt)

    def _on_clear_pressed(self, event):
        clear = True
        self.root.after(0, self._update_text, "", clear)

    def _on_visualize_pressed(self, event):
        self.workflow.visualize_graph()

    def _on_goal_pressed(self, event):
        self.work_flow.publish_goal()

    def _on_save_graph(self, event):
        self.workflow.save_graph()

    def _call_update(self):
        pass

    def _shutdown(self):
        """Handles graceful shutdown"""
        self.root.destroy()
        RosBridge.shutdown(self.ros_node, "gui demo shutdown")

    def _spin_once_ros(self):
        """Performs periodic ROS spin, then schedule another in the GUI event loop."""
        RosBridge.spin_once(node=self.ros_node, timeout_sec=0.01)
        if RosBridge.should_exit(self.stop_handler):
            self._shutdown()
        self.root.after(1, self._spin_once_ros)

    def run(self):
        self.root.protocol("WM_DELETE_WINDOW", self._shutdown)
        # Add periodic ROS spin
        self._spin_once_ros()
        self.root.mainloop()


if __name__ == "__main__":
    ros_node = RosBridge.init_node("GuiDemo")
    robot_config = rospy.get_param("~robot_config")
    robot_id = rospy.get_param("~robot_id", "")
    client_config, _ = ConfigLoader.load()
    robot_config = ConfigLoader.load_robot_config(robot_config_path=robot_config, robot_id=robot_id)
    stop_handler = RosBridge.create_stop_handler()
    gui_demo = GuiDemo(ros_node, stop_handler, robot_config, client_config)
    gui_demo.run()
