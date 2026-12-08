import numpy as np

from teleopd.frames import G2R, Pose, godot_pose_to_ros, mat_to_quat, quat_to_mat, ros_vec_to_godot, rot_z, yaw_of


def test_godot_forward_is_ros_x():
    assert np.allclose(G2R @ [0, 0, -1], [1, 0, 0])


def test_godot_left_is_ros_y():
    assert np.allclose(G2R @ [-1, 0, 0], [0, 1, 0])


def test_up_is_up():
    assert np.allclose(G2R @ [0, 1, 0], [0, 0, 1])


def test_ros_vec_to_godot_inverts():
    v = np.array([0.3, -0.2, 0.1])
    assert np.allclose(G2R @ ros_vec_to_godot(v), v)


def test_quat_roundtrip():
    rng = np.random.default_rng(1)
    for _ in range(100):
        q = rng.normal(size=4)
        q /= np.linalg.norm(q)
        back = mat_to_quat(quat_to_mat(q))
        assert np.allclose(back, q, atol=1e-9) or np.allclose(back, -q, atol=1e-9)


def test_godot_yaw_left_is_ros_yaw_left():
    # Godot: rotate +30 deg about +Y (turn left). ROS yaw should be +30 deg.
    a = np.radians(30)
    q = np.array([0, np.sin(a / 2), 0, np.cos(a / 2)])
    pose = godot_pose_to_ros([0, 0, 0], q)
    assert isinstance(pose, Pose)
    assert np.isclose(yaw_of(pose.R), a)
    assert np.allclose(rot_z(a), pose.R)
