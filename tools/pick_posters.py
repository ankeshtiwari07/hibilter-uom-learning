"""Pick Product Academy (c12) video posters. Run on haow with OpenCV 4 (opencv-python-headless<5):
    sudo python pick_posters.py <media>/studio/out/c12 <out dir>
then copy each <out>/<item>.jpg to <item>/poster-v2.jpg (new name: /media is served immutable) and rerun build_academy.py.

Poster per c12 video: title card window 8.5-13.0 s; frames every 0.1 s; keep frames where two open eyes are detected
(Haar eye cascade, strict), score by openness (dark iris pixels in the eye boxes) and quiet audio (mouth closed); write the best."""
import array, json, subprocess, sys
from pathlib import Path
import cv2, numpy as np
D = Path(sys.argv[1]); OUT = Path(sys.argv[2]); OUT.mkdir(exist_ok=True)
FACE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
EYE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye.xml")
A0, A1, STEP = 8.5, 13.0, 0.1
res = {}
for d in sorted(D.iterdir()):
    mp4 = d / "lecture.mp4"
    if not mp4.exists():
        continue
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(A0), "-t", str(A1 - A0 + 0.2), "-i", str(mp4), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    s = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    cap = cv2.VideoCapture(str(mp4))
    cands = []
    t = A0
    while t <= A1 + 1e-6:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        faces = FACE.detectMultiScale(g, 1.1, 6, minSize=(200, 200))
        if len(faces):
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            top = g[y:y + h // 2, x:x + w]
            eyes = EYE.detectMultiScale(top, 1.05, 10, minSize=(w // 10, w // 10))
            if len(eyes) >= 2:
                eyes = sorted(eyes, key=lambda e: e[2] * e[3], reverse=True)[:2]
                dark = sum(int((top[ey:ey + eh, ex:ex + ew] < 60).sum()) / (ew * eh) for ex, ey, ew, eh in eyes) / 2
                i = int((t - A0) * 8000); seg = s[max(0, i - 800): i + 800]
                rms = float(np.sqrt((seg ** 2).mean())) if len(seg) else 0.0
                cands.append((t, dark, rms))
        t = round(t + STEP, 2)
    cap.release()
    if cands:
        dk = np.array([c[1] for c in cands]); rm = np.array([c[2] for c in cands])
        z = lambda v: (v - v.mean()) / (v.std() + 1e-6)
        score = z(dk) - z(rm)  # eyes open (more iris) and quiet (mouth closed)
        bt = cands[int(score.argmax())][0]
    else:
        bt = 9.0
    res[d.name] = {"t": bt, "cands": len(cands)}
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(bt), "-i", str(mp4), "-frames:v", "1", "-q:v", "3", str(OUT / f"{d.name}.jpg")], check=True)
print(json.dumps(res))
