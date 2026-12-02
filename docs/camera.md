# The table camera

Measured on 2 December 2026 with the 180° fisheye USB camera (shows up in Windows as "HD USB Camera"),
plugged straight into the PC, with OpenCV's default Windows backend (Media Foundation).

## Which mode to use
| Asked for | What we get | Field of view |
|---|---|---|
| 1920x1080 at 30 fps | 1920x1080 at 30 fps | **Full 180° circle** (top and bottom of the circle cut off) |
| 1280x720 at 60 fps | 1280x720 at 60 fps | **Cropped**: a zoomed-in window of the sensor, the edges of the view are lost |
| 1280x720 at 30 fps | 1280x720 at **9 fps** | Falls back to a slow uncompressed mode |

So `replay.py` asks for **1080p at 30 fps** by default. We chose a 180° lens because a narrower view came up
short of the table edges, and the 60 fps mode throws that width away again. Try 720p at 60 only if the table
still fits in it once the camera hangs from the lamp.

The app logs what it really gets a few seconds after connecting, for example
`table: 1920x1080 at 30.4 fps`. If the replay looks choppy, check that line first.

## Opening the camera quickly
Media Foundation normally takes about **14 seconds** to open this camera. With the setting
`OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS=0` it takes about 1 second. `replay.py` sets it for you. It has to
be set before OpenCV is loaded, so it sits at the very top of `replay.py`. It matters for every start and
every reconnect.

The other Windows backend (DirectShow) only reaches 30 fps if MJPG is requested *after* the frame size, and
it opens in about 3 seconds. We don't use it.

## Load on the PC
1080p at 30 fps with a 10 s replay: about 220 MB of memory and about 14% of the CPU (all 16 threads).

## Pointing it the right way
- Upside down? Add `--rotate 180`.
- The fisheye image is a circle. Once the camera hangs over the table, use `--crop x,y,w,h` to cut the
  picture down to the table. Straightening the fisheye curve comes with ball tracking (stage 3).
