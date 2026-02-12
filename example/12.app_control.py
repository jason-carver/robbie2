from sunfounder_controller import SunFounderController
from picarx import Picarx
from picarx import utils
from picarx.music import Music
from vilib import Vilib
import os
import time
from time import sleep

try:
    from tflite_runtime.interpreter import Interpreter
    TF_SUPPORTED = True
except ImportError:
    TF_SUPPORTED = False

# reset robot_hat
utils.reset_mcu()
sleep(0.2)

# init SunFounder Controller class
sc = SunFounderController()
sc.set_name('Picarx-001')
sc.set_type('Picarx')
sc.start()

# init picarx
px = Picarx()
speed = 0

# Camera mount + control tuning
CAMERA_HFLIP = True
CAMERA_VFLIP = True
# 50% speed: lower values move slower.
CAM_PAN_TILT_SPEED_SCALE = 0.5
# Max pan/tilt speed (deg/sec) before scaling.
CAM_PAN_MAX_DPS = 180.0
CAM_TILT_MAX_DPS = 180.0
# Ignore small joystick noise around center.
CAM_JOYSTICK_DEADZONE = 5

current_line_state = None
last_line_state = "stop"
LINE_TRACK_SPEED = 10
LINE_TRACK_ANGLE_OFFSET = 20

AVOID_OBSTACLES_SPEED = 40
SafeDistance = 40   # > 40 safe
DangerDistance = 20 # > 20 && < 40 turn around, < 20 backward

DETECT_COLOR = 'red' # red, green, blue, yellow , orange, purple
last_values = {}

# init music player
User = os.popen('echo ${SUDO_USER:-$LOGNAME}').readline().strip()
UserHome = os.popen('getent passwd %s | cut -d: -f 6' %User).readline().strip()

music = Music()
if os.geteuid() != 0:
    print('\033[33mPlay sound needs to be run with sudo.\033[m')

def horn(): 
    _status, _result = utils.run_command('sudo killall pulseaudio')
    music.sound_play_threading(f'{UserHome}/picar-x/sounds/car-double-horn.wav')

def avoid_obstacles():
    distance = px.get_distance()
    if distance >= SafeDistance:
        px.set_dir_servo_angle(0)
        px.forward(AVOID_OBSTACLES_SPEED)
    elif distance >= DangerDistance:
        px.set_dir_servo_angle(30)
        px.forward(AVOID_OBSTACLES_SPEED)
        sleep(0.1)
    else:
        px.set_dir_servo_angle(-30)
        px.backward(AVOID_OBSTACLES_SPEED)
        sleep(0.5) 

def get_status(val_list):
    _state = px.get_line_status(val_list)  # [bool, bool, bool], 0 means line, 1 means background
    if _state == [0, 0, 0]:
        return 'stop'
    elif _state[1] == 1:
        return 'forward'
    elif _state[0] == 1:
        return 'right'
    elif _state[2] == 1:
        return 'left'

def outHandle():
    global last_line_state, current_line_state
    if last_line_state == 'left':
        px.set_dir_servo_angle(-30)
        px.backward(10)
    elif last_line_state == 'right':
        px.set_dir_servo_angle(30)
        px.backward(10)
    while True:
        gm_val_list = px.get_grayscale_data()
        gm_state = get_status(gm_val_list)
        currentSta = gm_state
        if currentSta != last_line_state:
            break
    sleep(0.001)

def line_track():
    global last_line_state
    gm_val_list = px.get_grayscale_data()
    gm_state = get_status(gm_val_list)

    if gm_state != "stop":
        last_line_state = gm_state

    if gm_state == 'forward':
        px.set_dir_servo_angle(0)
        px.forward(LINE_TRACK_SPEED) 
    elif gm_state == 'left':
        px.set_dir_servo_angle(LINE_TRACK_ANGLE_OFFSET)
        px.forward(LINE_TRACK_SPEED) 
    elif gm_state == 'right':
        px.set_dir_servo_angle(-LINE_TRACK_ANGLE_OFFSET)
        px.forward(LINE_TRACK_SPEED) 
    else:
        outHandle()

def main():
    global speed

    ip = utils.get_ip()
    print('ip : %s'%ip)
    sc.set('video','http://'+ip+':9000/mjpg')

    Vilib.camera_start(vflip=CAMERA_VFLIP, hflip=CAMERA_HFLIP)
    Vilib.display(local=False, web=True)
    speak = None

    # Velocity-controlled camera pan/tilt (release joystick = stop, no auto-center)
    pan_current = 0.0
    tilt_current = 0.0
    last_cam_update_ts = time.monotonic()

    while True:
        # --- send data ---
        sc.set("A", speed)

        grayscale_data = px.get_grayscale_data()
        sc.set("D", grayscale_data )

        distance = px.get_distance()
        sc.set("F", distance)

        # --- control ---

        # # horn
        if sc.get('M') == True:
            horn()

        # speaker
        if sc.get('J') != None:
            speak=sc.get('J')
            print(f'speaker: {speak}')
        if speak in ["forward"]:
            px.forward(speed)
        elif speak in ["backward"]:
            px.backward(speed)
        elif speak in ["left"]:
            px.set_dir_servo_angle(-30)
            px.forward(60)
            sleep(1.2)
            px.set_dir_servo_angle(0)
            px.forward(speed)
        elif speak in ["right", "white", "rice"]:
            px.set_dir_servo_angle(30)
            px.forward(60)
            sleep(1.2)
            px.set_dir_servo_angle(0)
            px.forward(speed)
        elif speak in ["stop"]:
            px.stop()

        # line_track and avoid_obstacles
        line_track_switch = sc.get('I')
        avoid_obstacles_switch = sc.get('E')
        if line_track_switch == True:
            speed = LINE_TRACK_SPEED
            line_track()
        elif avoid_obstacles_switch == True:
            speed = AVOID_OBSTACLES_SPEED
            avoid_obstacles()
    
        # joystick moving
        if line_track_switch != True and avoid_obstacles_switch != True:
            Joystick_K_Val = sc.get('K')
            if Joystick_K_Val != None and isinstance(Joystick_K_Val, list) and len(Joystick_K_Val) == 2:
                dir_angle = utils.mapping(Joystick_K_Val[0], -100, 100, -30, 30)
                speed = Joystick_K_Val[1]
                px.set_dir_servo_angle(dir_angle)
                if speed > 0:
                    px.forward(speed)
                elif speed < 0:
                    speed = -speed
                    px.backward(speed)
                else:
                    px.stop()

        # camera servos control
        Joystick_Q_Val = sc.get('Q')
        if Joystick_Q_Val != None and isinstance(Joystick_Q_Val, list) and len(Joystick_Q_Val) == 2:
            # SunFounder controller typically reports joystick axes in [-100, 100].
            pan_axis = float(Joystick_Q_Val[0])
            tilt_axis = float(Joystick_Q_Val[1])

            now_ts = time.monotonic()
            dt = now_ts - last_cam_update_ts
            # Clamp dt to avoid big jumps if the loop stalls.
            if dt < 0:
                dt = 0.0
            elif dt > 0.2:
                dt = 0.2
            last_cam_update_ts = now_ts

            if abs(pan_axis) < CAM_JOYSTICK_DEADZONE:
                pan_axis = 0.0
            if abs(tilt_axis) < CAM_JOYSTICK_DEADZONE:
                tilt_axis = 0.0

            pan_dps = (pan_axis / 100.0) * (CAM_PAN_MAX_DPS * CAM_PAN_TILT_SPEED_SCALE)
            tilt_dps = (tilt_axis / 100.0) * (CAM_TILT_MAX_DPS * CAM_PAN_TILT_SPEED_SCALE)

            pan_current += pan_dps * dt
            tilt_current += tilt_dps * dt

            # Clamp to the physical/mechanical limits used elsewhere in this script.
            pan_current = float(min(90, max(-90, pan_current)))
            tilt_current = float(min(65, max(-35, tilt_current)))

            px.set_cam_pan_angle(pan_current)
            px.set_cam_tilt_angle(tilt_current)

        # image recognition
        n_value = sc.get('N')
        if n_value != last_values.get('N'):
            last_values['N'] = n_value
            if n_value == True:
                Vilib.color_detect(DETECT_COLOR)
            else:
                Vilib.color_detect("close")

        o_value = sc.get('O')
        if o_value != last_values.get('O'):
            last_values['O'] = o_value
            Vilib.face_detect_switch(o_value)  

        p_value = sc.get('P')
        if p_value != last_values.get('P'):
            last_values['P'] = p_value
            if not TF_SUPPORTED:
                print("[WARNING] Object detection is currently not available for this OS.")
            else:
                Vilib.object_detect_switch(p_value) 


if __name__ == "__main__":
    try:
        main()
    finally:
        print("stop and exit")
        px.stop()
        Vilib.camera_close()




