"""The paced video sender: video leaves on its own thread and socket, so a big frame can never stall the 100 Hz loop
(1080p did on the robot, 2026-12-07: ticks up to 47 s late), and it leaves in small spaced bursts, so the Quest's
receive buffer isn't flooded (it dropped more fragments than it received)."""
from teleopd import protocol as P
from teleopd.video_send import VideoSender, split_video

DEST = ("10.0.0.2", 47111)


class FakeSock:
    def __init__(self):
        self.sent = []

    def sendto(self, data, addr):
        self.sent.append((data, addr))


def frame(cam, fid, n):
    return P.fragment_jpeg(cam, fid, 1000 * fid, 0.0, 0.0, bytes(P.FRAG_PAYLOAD * (n - 1) + 1))


def ids(sock):
    return [(f.cam, f.frame_id, f.frag_idx) for f in (P.parse_fragment(d) for d, _ in sock.sent)]


def test_split_video_groups_fragments_by_frame_and_keeps_the_rest():
    other = (b"GDS1....", ("10.0.0.2", 47110))
    out = [other] + [(f, DEST) for f in frame(0, 7, 3)] + [(f, DEST) for f in frame(1, 2, 2)]
    rest, frames = split_video(out)
    assert rest == [other]
    assert [(k, len(v[0]), v[1]) for k, v in frames.items()] == [((0, 7), 3, DEST), ((1, 2), 2, DEST)]


def test_a_frame_leaves_whole_and_in_order():
    s = VideoSender(sock=FakeSock(), start=False)
    s.offer(0, frame(0, 1, 5), DEST)
    assert s.pump(100) == 5
    assert ids(s.sock) == [(0, 1, i) for i in range(5)]
    assert all(a == DEST for _, a in s.sock.sent)


def test_pump_sends_at_most_its_budget():
    s = VideoSender(sock=FakeSock(), start=False)
    s.offer(0, frame(0, 1, 40), DEST)
    assert s.pump(16) == 16
    assert s.pump(16) == 16
    assert s.pump(16) == 8
    assert s.pump(16) == 0


def test_a_started_frame_finishes_then_the_newest_one_goes():
    """Abandoning a half-sent frame would waste it (the app drops partial frames); frames queued behind it are stale."""
    s = VideoSender(sock=FakeSock(), start=False)
    s.offer(0, frame(0, 1, 10), DEST)
    s.pump(3)
    s.offer(0, frame(0, 2, 4), DEST)
    s.offer(0, frame(0, 3, 4), DEST)
    s.pump(100)
    assert ids(s.sock) == [(0, 1, i) for i in range(10)] + [(0, 3, i) for i in range(4)]


def test_cameras_take_turns_frame_by_frame():
    s = VideoSender(sock=FakeSock(), start=False)
    s.offer(0, frame(0, 1, 2), DEST)
    s.offer(1, frame(1, 1, 2), DEST)
    s.offer(2, frame(2, 1, 2), DEST)
    s.pump(100)
    cams = [c for c, _, _ in ids(s.sock)]
    assert sorted(cams) == [0, 0, 1, 1, 2, 2]
    assert cams[0:2] == [cams[0]] * 2 and cams[2:4] == [cams[2]] * 2   # whole frames, not interleaved fragments


def test_the_thread_sends_and_stops():
    s = VideoSender(sock=FakeSock())
    s.offer(0, frame(0, 1, 50), DEST)
    import time
    t0 = time.monotonic()
    while len(s.sock.sent) < 50 and time.monotonic() - t0 < 2.0:
        time.sleep(0.005)
    s.close()
    assert len(s.sock.sent) == 50
    assert not s.thread.is_alive()
