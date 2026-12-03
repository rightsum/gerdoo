import stat
import subprocess
import sys

from teleopd.pairing import ensure_key, write_pair_cfg


def test_ensure_key_creates_private_stable_key(tmp_path):
    p = tmp_path / "gerdoo" / "teleop_key"
    k1 = ensure_key(p)
    assert len(k1) == 32 and stat.S_IMODE(p.stat().st_mode) == 0o600
    assert ensure_key(p) == k1


def test_pair_cfg_format(tmp_path):
    out = tmp_path / "pair.cfg"
    write_pair_cfg("10.1.2.3", b"\xab" * 32, out)
    text = out.read_text()
    assert "[robot]" in text and 'host="10.1.2.3"' in text and "port=47100" in text
    assert f'key_hex="{"ab" * 32}"' in text


def test_cli_pair_never_prints_the_key(tmp_path):
    out = tmp_path / "pair.cfg"
    r = subprocess.run([sys.executable, "-m", "teleopd", "pair", "--host", "10.1.2.3", "--out", str(out),
                        "--key-file", str(tmp_path / "k")], capture_output=True, text=True, check=True)
    key_hex = (tmp_path / "k").read_bytes().hex()
    assert key_hex not in r.stdout + r.stderr
    assert "adb push" in r.stdout


def test_cli_serve_requires_sim_or_robot():
    r = subprocess.run([sys.executable, "-m", "teleopd", "serve"], capture_output=True, text=True)
    assert r.returncode != 0 and "--sim" in r.stderr and "--robot" in r.stderr


def test_cli_robot_needs_teensy_port():
    r = subprocess.run([sys.executable, "-m", "teleopd", "serve", "--robot"], capture_output=True, text=True)
    assert r.returncode != 0 and "--teensy" in r.stderr
