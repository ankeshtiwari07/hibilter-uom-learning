"""Matte the lecturer out of OmniHuman stage takes and re-anchor them in the right third, clear of the slide panel.

Runs in the lms-rvm image (torch + Robust Video Matting). For every stage/intro take given it writes, beside the take:
  <take>.anch_fg.mp4  colour, lecturer placed at a fixed scale/position for the whole take
  <take>.anch_a.mkv   matching lossless alpha
and writes the clean studio plate keyframes/<lecturer>/plate.png from the approved stage keyframe.
The studio (compose.segment) then lays: plate → slide panels → lecturer → badge, so she never passes behind a panel.

  python anchor_stage.py --keyframes /data/media/studio/keyframes/komal [--keyframes …] take1.mp4 take2.mp4 …
"""
import argparse, json, os, subprocess, sys
import cv2, numpy as np, torch

W, H = 1920, 1080
CLEAR_L, CLEAR_R, CENTRE = 1195, 1895, 1545   # panel ends at x=1160; badge is above y≈90
torch.set_num_threads(int(os.environ.get("THREADS", "6")))
model = torch.hub.load("PeterL1n/RobustVideoMatting", "mobilenetv3", trust_repo=True).eval()


def plate(kf_dir):
    """Clean backdrop: the keyframe's empty left half, mirrored onto the right (the lecturer stands right)."""
    im = cv2.resize(cv2.imread(os.path.join(kf_dir, "stage.png")), (W, H), interpolation=cv2.INTER_AREA)
    im[:, W // 2:] = im[:, :W // 2][:, ::-1]
    cv2.imwrite(os.path.join(kf_dir, "plate.png"), im)


def mattes(path):
    cap, rec, al = cv2.VideoCapture(path), [None] * 4, []
    fps = cap.get(cv2.CAP_PROP_FPS)
    while True:
        ok, f = cap.read()
        if not ok:
            break
        s = cv2.resize(f, (960, 540), interpolation=cv2.INTER_AREA)
        src = torch.from_numpy(s[..., ::-1].copy()).permute(2, 0, 1)[None].float() / 255
        with torch.no_grad():
            _, pha, *rec = model(src, *rec, downsample_ratio=0.5)
        al.append((pha[0, 0].numpy() * 255).astype(np.uint8))
    return fps, al


def placement(al):
    L, R, T = [], [], []
    for a in al:
        m = a > 128
        cols, rows = np.where(m.any(0))[0], np.where(m.any(1))[0]
        if len(cols):
            L.append(cols.min() * 2); R.append(cols.max() * 2); T.append(rows.min() * 2)
    L, R = np.percentile(L, 20), np.percentile(R, 80)        # typical stance; brief gestures may reach past, in front of the slide
    k = float(np.clip((CLEAR_R - CLEAR_L) / max(1, R - L), 0.72, 1.0))
    tx = CENTRE - k * (L + R) / 2
    tx = max(tx, CLEAR_L - k * L) if k * L + tx < CLEAR_L else tx
    tx = min(tx, CLEAR_R - k * R) if k * R + tx > CLEAR_R else tx
    ty = H * (1 - k)                                          # scale about the bottom edge: she stays cut at the frame bottom
    return k, tx, ty, dict(L=float(L), R=float(R), top=float(min(T)), k=k, tx=tx, left_after=k * L + tx, right_after=k * R + tx)


def write(path, fps, al, k, tx, ty):
    base = path[:-4]
    M = np.float32([[k, 0, tx], [0, k, ty]])
    enc = lambda out, pf, extra: subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", pf, "-s", f"{W}x{H}",
                                                     "-r", f"{fps}", "-i", "-", *extra, out], stdin=subprocess.PIPE)
    pf = enc(base + ".anch_fg.mp4", "bgr24", ["-c:v", "libx264", "-crf", "12", "-preset", "medium", "-pix_fmt", "yuv420p"])
    pa = enc(base + ".anch_a.mkv", "gray", ["-c:v", "ffv1", "-pix_fmt", "gray"])
    cap, i = cv2.VideoCapture(path), 0
    while True:
        ok, f = cap.read()
        if not ok or i >= len(al):
            break
        if f.shape[1] != W:
            f = cv2.resize(f, (W, H), interpolation=cv2.INTER_CUBIC)
        a = cv2.resize(al[i], (W, H), interpolation=cv2.INTER_LINEAR)
        pf.stdin.write(cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).tobytes())
        pa.stdin.write(cv2.warpAffine(a, M, (W, H), flags=cv2.INTER_LINEAR, borderValue=0).tobytes())
        i += 1
    for p in (pf, pa):
        p.stdin.close(); p.wait()


ap = argparse.ArgumentParser()
ap.add_argument("--keyframes", action="append", default=[])
ap.add_argument("takes", nargs="+")
a = ap.parse_args()
for kd in a.keyframes:
    plate(kd)
for t in a.takes:
    fps, al = mattes(t)
    k, tx, ty, info = placement(al)
    write(t, fps, al, k, tx, ty)
    print(os.path.basename(t), json.dumps({x: round(v, 1) if isinstance(v, float) else v for x, v in info.items()}), flush=True)
