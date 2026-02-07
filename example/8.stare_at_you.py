import os
import sys
import time

import numpy as np
import mediapipe as mp

# Prefer the workspace/local vilib over the system-wide install.
# Important: this script is usually run via sudo, so "~" would resolve to /root.
_local_vilib = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '..', '..', 'vilib')
)
if os.path.isdir(_local_vilib) and _local_vilib not in sys.path:
    sys.path.insert(0, _local_vilib)

from picarx import Picarx
from time import sleep
from vilib import Vilib


# Tuning knobs
MAX_ANGLE = 35
PAN_SIGN = 1   # set to -1 if pan moves opposite
TILT_SIGN = 1  # set to -1 if tilt moves opposite

# Stabilization knobs
SMOOTH_ALPHA = 0.25      # 0..1, higher = more responsive, lower = smoother
DEADBAND_PX = 20         # ignore tiny motion around center
MAX_STEP_DEG = 1         # max degrees per update (rate limiting)
PAN_KP = 0.008           # deg per pixel error (tune if needed)
TILT_KP = 0.008

# MediaPipe face detection
MP_MIN_CONF = 0.3
DETECT_INTERVAL_SEC = 0.05
FACE_HOLD_SEC = 0.25

# When no face is found, slowly scan left/right.
SCAN_AFTER_SEC = 1.0
SCAN_STEP_DEG = 1

# When nothing reliable is detected, slowly return to center.
NO_TRACK_RECENTER_SEC = 1.5
RECENTER_STEP_DEG = 1

px = Picarx()

def clamp_number(num,a,b):
  return max(min(num, max(a, b)), min(a, b))

def main():
    Vilib.camera_start()
    # Running over SSH (no GUI) is expected; web view is enough.
    Vilib.display(local=False, web=True)

    mp_face = mp.solutions.face_detection.FaceDetection(
        model_selection=0,
        min_detection_confidence=MP_MIN_CONF,
    )

    last_print = 0.0

    # Filtered target and servo state
    filtered_x = None
    filtered_y = None
    last_track_time = 0.0
    pan_angle = 0.0
    tilt_angle = 0.0
    scan_dir = 1
    last_detect_time = 0.0
    last_face_count = 0
    last_source = None

    # Start from a known pose.
    px.set_cam_pan_angle(0)
    px.set_cam_tilt_angle(0)
    while True:
        now = time.time()

        measurement_x = None
        measurement_y = None
        got_measurement = False
        source = None
        face_count = 0
        detection_ran = False

        # Run face detection at a limited rate.
        if now - last_detect_time >= DETECT_INTERVAL_SEC:
            last_detect_time = now
            detection_ran = True
            frame = Vilib.img
            if frame is not None:
                if not isinstance(frame, np.ndarray):
                    frame = np.array(frame)

                if isinstance(frame, np.ndarray) and frame.ndim == 3 and frame.shape[2] >= 3:
                    h, w = frame.shape[0], frame.shape[1]
                    rgb = frame[:, :, :3]
                    # Speed hint for MediaPipe
                    rgb.flags.writeable = False
                    results = mp_face.process(rgb)
                    detections = results.detections if results is not None else None
                    if detections:
                        face_count = len(detections)
                        best_det = max(
                            detections,
                            key=lambda d: float(d.score[0]) if getattr(d, 'score', None) else 0.0,
                        )
                        score = float(best_det.score[0]) if getattr(best_det, 'score', None) else 0.0
                        bbox = best_det.location_data.relative_bounding_box
                        cx = (bbox.xmin + bbox.width * 0.5) * w
                        cy = (bbox.ymin + bbox.height * 0.5) * h
                        measurement_x = cx
                        measurement_y = cy
                        got_measurement = True
                        source = f"mp_face({score:.2f})"

        if detection_ran:
            last_face_count = face_count
            last_source = source

        # Update filtered target only when we got a fresh measurement.
        if got_measurement and measurement_x is not None and measurement_y is not None:
            if filtered_x is None:
                filtered_x = float(measurement_x)
                filtered_y = float(measurement_y)
            else:
                filtered_x = (1.0 - SMOOTH_ALPHA) * filtered_x + SMOOTH_ALPHA * float(measurement_x)
                filtered_y = (1.0 - SMOOTH_ALPHA) * filtered_y + SMOOTH_ALPHA * float(measurement_y)
            last_track_time = now

        if got_measurement:
            coordinate_x = filtered_x
            coordinate_y = filtered_y
        else:
            # If detection flickers, keep steering briefly toward last known face.
            if filtered_x is not None and (now - last_track_time) <= FACE_HOLD_SEC:
                coordinate_x = filtered_x
                coordinate_y = filtered_y
                last_source = 'hold'
            else:
                coordinate_x = None
                coordinate_y = None

        if coordinate_x is not None and coordinate_y is not None:

            frame_w = float(getattr(Vilib, 'camera_width', 640) or 640)
            frame_h = float(getattr(Vilib, 'camera_height', 480) or 480)
            err_x = filtered_x - (frame_w / 2.0)
            err_y = filtered_y - (frame_h / 2.0)

            # Deadband to avoid twitching around center.
            if abs(err_x) < DEADBAND_PX:
                err_x = 0.0
            if abs(err_y) < DEADBAND_PX:
                err_y = 0.0

            # Incremental control + rate limiting.
            pan_step = PAN_SIGN * (-err_x) * PAN_KP
            tilt_step = TILT_SIGN * (err_y) * TILT_KP

            pan_step = clamp_number(pan_step, -MAX_STEP_DEG, MAX_STEP_DEG)
            tilt_step = clamp_number(tilt_step, -MAX_STEP_DEG, MAX_STEP_DEG)

            pan_angle = clamp_number(pan_angle + pan_step, -MAX_ANGLE, MAX_ANGLE)
            tilt_angle = clamp_number(tilt_angle + tilt_step, -MAX_ANGLE, MAX_ANGLE)

            pan_i = int(round(pan_angle))
            tilt_i = int(round(tilt_angle))
            px.set_cam_pan_angle(pan_i)
            px.set_cam_tilt_angle(tilt_i)
        else:
            # No reliable target: scan to acquire.
            scanning = (now - last_track_time) >= SCAN_AFTER_SEC
            if scanning:
                pan_angle += scan_dir * SCAN_STEP_DEG
                if pan_angle >= MAX_ANGLE:
                    pan_angle = MAX_ANGLE
                    scan_dir = -1
                elif pan_angle <= -MAX_ANGLE:
                    pan_angle = -MAX_ANGLE
                    scan_dir = 1
                px.set_cam_pan_angle(int(round(pan_angle)))

            # If we haven't had a real detection recently, ease back to center.
            if last_track_time and (now - last_track_time) >= NO_TRACK_RECENTER_SEC:
                # Don't fight the scanning motion; only recenter pan when not scanning.
                if (not scanning) and abs(pan_angle) > 0.1:
                    pan_angle -= clamp_number(pan_angle, -RECENTER_STEP_DEG, RECENTER_STEP_DEG)
                if abs(tilt_angle) > 0.1:
                    tilt_angle -= clamp_number(tilt_angle, -RECENTER_STEP_DEG, RECENTER_STEP_DEG)
                pan_angle = clamp_number(pan_angle, -MAX_ANGLE, MAX_ANGLE)
                tilt_angle = clamp_number(tilt_angle, -MAX_ANGLE, MAX_ANGLE)
                px.set_cam_pan_angle(int(round(pan_angle)))
                px.set_cam_tilt_angle(int(round(tilt_angle)))

        # Print a lightweight status line once per second for SSH debugging.
        if now - last_print >= 1.0:
            last_print = now
            print(
                f"mp_faces={last_face_count} track={last_source} "
                f"pan={locals().get('pan_i', None)} tilt={locals().get('tilt_i', None)}"
            )

        sleep(0.05)


if __name__ == "__main__":
    try:
       main()
    
    
    finally:
        px.stop()
        print("stop and exit")
        sleep(0.1)
