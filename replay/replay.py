"""Stage 1: delayed replay. Shows the camera feed N seconds late."""

import argparse
import time

import cv2
from delay_buffer import DelayBuffer


def main() -> None:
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

    buf = DelayBuffer(args.delay)
    mode = "d"
    cv2.namedWindow("pool", cv2.WINDOW_NORMAL)
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        now = time.time()
        buf.push(now, frame)

        delayed = buf.delayed(now)
        if mode == "d" and delayed is not None:
            shown = delayed.copy()
            cv2.putText(
                shown, f"REPLAY -{args.delay:.0f}s", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 200, 255), 2
            )
        else:
            shown = frame.copy()
            label = "LIVE" if mode == "l" else f"buffering {buf.buffered_seconds(now):.0f}/{args.delay:.0f}s"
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
