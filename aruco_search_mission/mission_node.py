import os
import sys
import time
import yaml

# Dynamically add current script directory to Python's search path
script_dir = os.path.dirname(os.path.realpath(__file__))
if script_dir not in sys.path:
    sys.path.append(script_dir)

import cv2
from cv_bridge import CvBridge
from geometry_msgs.msg import PoseStamped, Twist
from nav2_msgs.action import NavigateToPose
import rclpy
from rclpy.action import ActionClient
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

from image_processor import detect_aruco_tag

# Global Variables
bridge = CvBridge()
tag_detected = False
latest_cv_image = None

Target_distance = 0.25
Image_center_x = 320
K_linear = 0.5
K_angular = 0.002


def image_callback(msg):
    """Stand-alone image callback operating on global state."""
    global latest_cv_image
    try:
        # Convert ROS Image to OpenCV BGR matrix safely
        if msg.encoding == 'rgb8':
            cv_img = bridge.imgmsg_to_cv2(msg, desired_encoding='rgb8')
            latest_cv_image = cv2.cvtColor(cv_img, cv2.COLOR_RGB2BGR)
        else:
            latest_cv_image = bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')

    except Exception as e:
        print(f"Image conversion error: {e}")


def main():
    global tag_detected, latest_cv_image

    waypoints = '/home/cherry/genesis_sim/aruco_waypoints.yaml'

    with open(waypoints, 'r') as file:
        data = yaml.safe_load(file)

    waypoints_list = []
    for waypoint in data.get('waypoints', []):
        waypoints_list.append((waypoint['x'], waypoint['y']))

    for x, y in waypoints_list:
        print(f"x: {x} , y: {y}")

    rclpy.init()
    node = rclpy.create_node('mission_node')

    nav_client = ActionClient(node, NavigateToPose, 'navigate_to_pose')
    # NOTE: switched to qos_profile_sensor_data (Best Effort) to match typical
    # camera publishers (e.g. Gazebo/Ignition sim cameras). A Reliable
    # subscriber against a Best-Effort publisher silently never receives
    # frames, which was likely why latest_cv_image never populated.
    node.create_subscription(
        Image, '/camera/image_raw', image_callback, qos_profile_sensor_data
    )
    cmd_vel_pub = node.create_publisher(Twist, '/cmd_vel', 10)

    node.get_logger().info('Waiting for Nav2 "navigate_to_pose" action server...')
    if not nav_client.wait_for_server(timeout_sec=10.0):
        node.get_logger().error('Nav2 action server not available! Exiting...')
        rclpy.shutdown()
        return

    for index, (x, y) in enumerate(waypoints_list):
        tag_detected = False

        node.get_logger().info(f"Navigating to waypoint {index+1} -- x:{x} , y:{y}")

        goal_msg = NavigateToPose.Goal()
        goal_msg.pose = PoseStamped()
        goal_msg.pose.header.frame_id = 'map'
        goal_msg.pose.header.stamp = node.get_clock().now().to_msg()

        goal_msg.pose.pose.position.x = float(x)
        goal_msg.pose.pose.position.y = float(y)
        goal_msg.pose.pose.position.z = 0.0
        goal_msg.pose.pose.orientation.w = 1.0

        send_goal_future = nav_client.send_goal_async(goal_msg)
        rclpy.spin_until_future_complete(node, send_goal_future)
        goal_handle = send_goal_future.result()

        result_future = goal_handle.get_result_async()
        rclpy.spin_until_future_complete(node, result_future)
        node.get_logger().info(f'Arrived at waypoint {index+1}')

        node.get_logger().info("Searching the area for ArUco tag...")
        spin_cmd = Twist()
        spin_cmd.angular.z = 0.3

        while rclpy.ok():
            cmd_vel_pub.publish(spin_cmd)
            rclpy.spin_once(node, timeout_sec=0.05)

            if latest_cv_image is not None:
                found, cx, tag_id, current_dist = detect_aruco_tag(latest_cv_image)
                if found:
                    node.get_logger().info(f'ArUco Tag ID {tag_id} found! Distance: {current_dist:.2f}m')
                    tag_detected = True
                    break

        # Stop spin rotation once found
        cmd_vel_pub.publish(Twist())

        if tag_detected:
            node.get_logger().info("Approaching the tag to 0.25m distance...")

            while rclpy.ok():
                rclpy.spin_once(node, timeout_sec=0.05)

                if latest_cv_image is not None:
                    found, cx, tag_id, current_dist = detect_aruco_tag(latest_cv_image)

                    if found:
                        dist_error = current_dist - Target_distance
                        center_error = Image_center_x - cx

                        node.get_logger().info(
                            f"Distance: {current_dist:.3f}m | Error: {dist_error:.3f}m"
                        )

                        if abs(dist_error) < 0.02:
                            node.get_logger().info("Successfully reached 0.25m distance!")
                            cmd_vel_pub.publish(Twist())
                            break

                        approach_cmd = Twist()
                        approach_cmd.linear.x = max(min(K_linear * dist_error, 0.2), 0.03)
                        approach_cmd.angular.z = K_angular * center_error

                        cmd_vel_pub.publish(approach_cmd)

            # Exit waypoint loop after completing approach
            break

    node.get_logger().info('All waypoints processed!')
    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
