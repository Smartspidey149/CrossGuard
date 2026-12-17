<p align="center">
  <img src="./CrossGuard%20Road%20Safety%20Intelligence%20Banner.png"
       alt="CrossGuard - Road Safety Intelligence System"
       width="100%">
</p>


# CrossGuard — Road Safety Intelligence

CrossGuard is a local, experimental desktop prototype for visualising road-user
detections, ByteTrack IDs, short image-space trajectories, and potential
interactions. It is not a certified traffic-control, collision-warning, or
collision-prevention system.

## Requirements

- Windows 11, Python 3.11, and the project's `.venv311` virtual environment.
- CPU inference is supported. CUDA is not required.
- A local `yolov8n.pt` Ultralytics YOLOv8n model file in the project root.
- Optional: an OpenCV-compatible camera or stream; optional Arduino Uno.

## Install and run

From the project directory in PowerShell:

```powershell
& .\.venv311\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

If the model file is missing, download the official YOLOv8n weights once while
internet is available:

```powershell
python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"
```

The application then loads the local model file. Video analysis itself does not
use a cloud inference service or paid API.

## Select a source

- Use **Browse video** for MP4, AVI, MOV, MKV, M4V, WMV, WebM, MPEG, and MPG
  files supported by the installed OpenCV build.
- Choose `Camera 0` (or another camera index) and use **Detect cameras** to scan
  indexes 0–5. Camera-number assignments depend on Windows and connected devices.
- Enter a supported OpenCV stream URL such as `rtsp://...` or `http(s)://...`
  in the editable source field. Stream authentication/transport and codec support
  depend on the OpenCV/FFmpeg build and camera; unsupported sources report an
  error rather than being treated as compatible.
- Press **Start analysis**. Live streams keep only the newest frame, preventing
  an ever-growing queue; file playback applies bounded backpressure to retain
  frames for tracking. Live streams retry after read/open failures; finite video
  files stop at end-of-file.
- Use **Stop** to end a session. Check **Save annotated video** before or during
  analysis to record annotated MP4 clips.

## Risk model limitations

The application estimates short-term movement from bounding-box bottom-centre
positions in image pixels. Relative velocity, closing direction, and predicted
closest approach are evaluated in image space, with per-pair persistence and
release hysteresis. The configurable CPA ratios are fractions of the frame
diagonal, not metres. Values labelled as time-to-closest-approach are
experimental extrapolations from image-space velocity, not calibrated TTC/PET.
An optional conflict-zone polygon can be entered in **Settings** as normalized
`[x, y]` points (for example `[[0.4,0.4],[0.6,0.4],[0.6,0.8],[0.4,0.8]]`).
Coordinates are fractions of frame width/height and must describe at least three
points; zone-entry time is still an image-space estimate.
No camera calibration, road-plane homography, physical distance, or collision
probability is claimed. Perspective, frame rate, occlusion, detector error,
tracking-ID switches, and viewpoint changes can all produce false/missed alerts.
Validate any threshold against labelled footage before using it for research.

## Arduino Uno

The serial interface sends newline-terminated `SAFE`, `CAUTION`, or `DANGER`
commands at 9600 baud, only when the desired risk state changes. The dashboard
attempts automatic port detection; select a COM port manually under **Hardware**
when needed. A disconnected board does not stop video analysis, and a selected
port is retried after disconnects. The hardware test cycles SAFE, CAUTION,
DANGER, and SAFE.

Firmware is provided at `hardware/CrossGuardArduino.ino`:

- D8 red LED
- D9 yellow LED
- D10 green LED
- D11 buzzer control

Upload the firmware to the Uno using the Arduino IDE or CLI. Wire LEDs with
appropriate current-limiting resistors. Use a suitable transistor/driver if the
buzzer load exceeds an Arduino pin's safe current; do not drive a high-current
buzzer directly from a digital pin.

<h3>Arduino Hardware Setup</h3>

<p align="center">
  <img src="docs/images/IMG_20261217_190035729.jpg" width="48%">
  <img src="docs/images/IMG_20261217_190042066.jpg" width="48%">
</p>

<p align="center">
  <img src="docs/images/IMG_20261217_190050310.jpg" width="48%">
  <img src="docs/images/IMG_20261217_190056568.jpg" width="48%">
</p>

## Outputs

Each analysis run creates a unique session directory:

```text
outputs/
  events/<session-id>/
    events.csv
    tracking.csv
    session_summary.json
  videos/<session-id>/
    annotated_01.mp4
  logs/crossguard.log
```

The Events and Reports pages can export session events to CSV. Event rows
include event ID, timestamp, risk level/type, participating track IDs and
classes, image-space closest-approach values, source, and description.

## Tests

Run the focused unit tests without a camera or Arduino:

```powershell
& .\.venv311\Scripts\python.exe -m unittest discover -s tests -v
```

The tests cover source parsing, bounded file-video reading, trajectory
estimation, risk persistence/release, and CSV output. Real camera streams,
tracking quality, and Arduino wiring require hardware-in-the-loop validation.


## Contributors

- **Shrijith R** — B.Tech Computer Science and Engineering, First Year
- **Shamrudh S** — B.Tech Computer Science and Engineering, First Year

**Institution:** Amrita Vishwa Vidyapeetham, Coimbatore Campus



## License and Copyright

Copyright © 2026 Shrijith R and Shamrudh S.

All rights reserved.

This repository is published for project demonstration and academic
evaluation. No permission is granted to reuse, modify, redistribute,
or commercially exploit this source code without prior written
permission from the copyright holders.
