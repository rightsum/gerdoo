"""scan_bridge's UDP copy of each scan for teleopd (VR teleop phase 4). rclpy is stubbed: these run off the robot."""
import json
import math
import socket
import sys
import types


def _stub_ros():
    if "rclpy" in sys.modules:
        return
    rclpy = types.ModuleType("rclpy")
    node = types.ModuleType("rclpy.node")
    node.Node = object
    qos = types.ModuleType("rclpy.qos")
    qos.QoSProfile = qos.ReliabilityPolicy = qos.HistoryPolicy = object
    msgs = types.ModuleType("sensor_msgs.msg")
    msgs.LaserScan = object
    sys.modules.update({"rclpy": rclpy, "rclpy.node": node, "rclpy.qos": qos,
                        "sensor_msgs": types.ModuleType("sensor_msgs"), "sensor_msgs.msg": msgs})


_stub_ros()
import scan_bridge  # noqa: E402


class Scan:
    def __init__(self, ranges):
        self.ranges = ranges
        self.angle_min = -math.pi
        self.angle_increment = 2 * math.pi / len(ranges)
        self.range_min, self.range_max = 0.05, 12.0


def test_payload_downsamples_and_nulls_no_returns():
    p = scan_bridge.scan_payload(Scan([1.0, 9.0, float("inf"), 9.0, 2.0, 9.0, float("nan"), 9.0] * 90), 360)
    assert p["count"] == 360 and p["ranges"][:4] == [1.0, None, 2.0, None]
    assert abs(p["angle_increment"] - 2 * (2 * math.pi / 720)) < 1e-6


def test_udp_copy_arrives_as_the_same_json():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(1.0)
    tx = scan_bridge.udp_socket()
    p = scan_bridge.scan_payload(Scan([1.5] * 720), 360)
    assert scan_bridge.send_udp(tx, p, rx.getsockname())
    assert json.loads(rx.recv(65535)) == p


def test_udp_failure_never_raises():
    class Broken:
        def sendto(self, *_):
            raise OSError("no buffer space")

    assert scan_bridge.send_udp(Broken(), {"ranges": []}, ("127.0.0.1", 9)) is False


def test_udp_socket_is_non_blocking():
    assert scan_bridge.udp_socket().getblocking() is False
