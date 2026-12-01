"""Stage 1: delayed replay. Shows the camera feed N seconds late (side by side with live, optionally)."""
import argparse
import collections
import time

import cv2


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera", default="0", help="device index or video file path")
    p.add_argument("--delay", type=float, default=10.0, help="seconds of delay")
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--fps", type=int, default=30)
    args = p.parse_args()

    src = int(args.camera) if args.camera.isdigit() else args.camera
    cap = cv2.VideoCapture(src)
    if isinstance(src, int):
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
        cap.set(cv2.CAP_PROP_FPS, args.fps)
    if not cap.isOpened():
        raise SystemExit("Cannot open camera/video")

    buf = collections.deque()  # (timestamp, frame)
    mode = "d"
    cv2.namedWindow("pool", cv2.WINDOW_NORMAL)
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        now = time.time()
        buf.append((now, frame))
        # drop frames older than needed, keep the oldest one that is >= delay old
        while len(buf) > 1 and buf[1][0] <= now - args.delay:
            buf.popleft()

        delayed_ready = buf[0][0] <= now - args.delay
        if mode == "d" and delayed_ready:
            shown = buf[0][1].copy()
            cv2.putText(shown, f"REPLAY -{args.delay:.0f}s", (20, 40),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 200, 255), 2)
        else:
            shown = frame.copy()
            label = "LIVE" if mode == "l" else f"buffering {now - buf[0][0]:.0f}/{args.delay:.0f}s"
            cv2.putText(shown, label, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.imshow("pool", shown)

        k = cv2.waitKey(1) & 0xFF
        if k == ord("q"):
            break
        if k in (ord("l"), ord("d")):
            mode = chr(k)

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
