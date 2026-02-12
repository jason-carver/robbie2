#!/usr/bin/env python3

"""IMX500 (Raspberry Pi AI Camera) on-sensor object detection demo.

Prereqs (per Raspberry Pi docs):
  sudo apt update && sudo apt full-upgrade
  sudo apt install imx500-all
  sudo reboot

Then run:
  sudo python3 22.imx500_object_detection.py

This uses SunFounder `vilib` for streaming + overlays, but enables IMX500
inference so the detections come from the camera sensor.
"""

import glob
import os
import time

from vilib import Vilib


def pick_default_model() -> str:
    # Raspberry Pi docs reference a MobileNet SSD model with this name.
    preferred = "/usr/share/imx500-models/imx500_network_ssd_mobilenetv2_fpnlite_320x320_pp.rpk"
    if os.path.exists(preferred):
        return preferred

    # Fallback: pick the first .rpk model if available.
    candidates = sorted(glob.glob("/usr/share/imx500-models/*.rpk"))
    if candidates:
        return candidates[0]

    raise FileNotFoundError(
        "No IMX500 model .rpk files found in /usr/share/imx500-models/. "
        "Install them with: sudo apt install imx500-all"
    )


if __name__ == "__main__":
    model_file = pick_default_model()
    print(f"Using IMX500 model: {model_file}")

    # Camera is mounted upside-down: 180° rotation is hflip+vflip.
    vflip = True
    hflip = True

    # Enable on-sensor inference BEFORE starting the camera.
    Vilib.imx500_enable(model_file, threshold=0.55, draw=True, preserve_aspect_ratio=True)

    Vilib.camera_start(vflip=vflip, hflip=hflip, size=(640, 480))
    Vilib.show_fps()
    Vilib.display(local=False, web=True)

    try:
        while True:
            # Detections are available for your future LLM pipeline.
            dets = Vilib.get_imx500_detections()
            if dets:
                # Print at most once per second to avoid spamming.
                print(f"detections: {dets[:5]}" + (" ..." if len(dets) > 5 else ""))
                time.sleep(1.0)
            else:
                time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        Vilib.camera_close()
