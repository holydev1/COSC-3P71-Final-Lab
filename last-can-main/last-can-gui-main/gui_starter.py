#!/usr/bin/env python3
"""
COSC 3P71 - Final Lab, Part 1: GUI starter.

A deliberately tiny teleop window for the JetRover. It runs on the LAB PC and
talks to the robot over Wi-Fi, the same way your Lab 1 GUI talked to the
TurboPi:

    commands  ->  rosbridge websocket   (port 9090)   JSON "publish" messages
    camera    <-  web_video_server      (port 8080)   an MJPEG stream over HTTP

What it already does (one working example of each kind of thing):
    - connects to rosbridge and shows the connection status
    - shows the live camera feed
    - drives FORWARD while you hold the on-screen button or the W key
    - STOP button / space bar
    - one slider that moves ONE arm servo (servo 1, the base)

Everything else in README.md is yours to build. This file is a guideline,
not a template you must keep: restructure it, split it into modules, or throw
it away and start from your Lab 1 GUI if you prefer.

    python gui_starter.py

Requires:  pip install websocket-client pillow
"""
import io
import json
import sys
import threading
import time
import tkinter as tk
import urllib.request

try:
    import websocket                    # from the websocket-client package
except ImportError:
    sys.exit("websocket-client is not installed. Run:  pip install websocket-client")
try:
    from PIL import Image, ImageTk
except ImportError:
    sys.exit("Pillow is not installed. Run:  pip install pillow")

# -- Robot settings ----------------------------------------------------------
# Check every one of these against YOUR robot before you trust it.
# docs/robot_guide.md shows how to list the robot's topics and their types.
ROBOT_IP       = "192.168.149.1"        # the robot's own Wi-Fi; ask your TA if yours differs
ROSBRIDGE_PORT = 9090
VIDEO_PORT     = 8080

CAMERA_TOPIC   = "/depth_cam/rgb/image_raw"
CMD_VEL_TOPIC  = "/cmd_vel"
CMD_VEL_TYPE   = "geometry_msgs/msg/Twist"
SERVO_TOPIC    = "/ros_robot_controller/bus_servo/set_position"
SERVO_TYPE     = "ros_robot_controller_msgs/msg/ServosPosition"

DRIVE_SPEED       = 0.15    # m/s. Keep it low until everything works.
PUBLISH_PERIOD_MS = 100     # send /cmd_vel 10 times a second, as in Lab 1

# Bus servos take a position from 0 to 1000 (500 is roughly the middle).
SERVO_MIN, SERVO_MAX = 0, 1000
EXAMPLE_SERVO_ID     = 1    # the arm's base rotation

VIEW_W, VIEW_H = 640, 480   # size of the camera area in the window


# -- Talking to the robot ----------------------------------------------------
class RosbridgeClient:
    """The smallest rosbridge client that can publish. Your Lab 1 client also
    knew how to subscribe; bring that over when you need to READ a topic."""

    def __init__(self, ip, port):
        self.url = f"ws://{ip}:{port}"
        self.ws = None
        self.connected = False
        self._lock = threading.Lock()

    def connect(self):
        try:
            self.ws = websocket.create_connection(self.url, timeout=5)
            self.connected = True
        except Exception as exc:
            self.connected = False
            print(f"[rosbridge] could not connect to {self.url}: {exc}")
        return self.connected

    def send(self, message):
        if not self.connected:
            return
        with self._lock:
            try:
                self.ws.send(json.dumps(message))
            except Exception as exc:
                self.connected = False
                print(f"[rosbridge] send failed: {exc}")

    def advertise(self, topic, msg_type):
        self.send({"op": "advertise", "topic": topic, "type": msg_type})

    def publish(self, topic, msg):
        self.send({"op": "publish", "topic": topic, "msg": msg})

    def close(self):
        self.connected = False
        try:
            self.ws.close()
        except Exception:
            pass


def read_mjpeg(url, on_frame, keep_running):
    """Read an MJPEG stream forever and hand each frame (a PIL image) to
    on_frame. Runs on its own thread: on_frame must NOT touch tkinter."""
    while keep_running():
        try:
            stream = urllib.request.urlopen(url, timeout=8)
            buf = b""
            while keep_running():
                chunk = stream.read(8192)
                if not chunk:
                    break                               # stream closed: reconnect
                buf += chunk
                while True:
                    start = buf.find(b"\xff\xd8")       # a JPEG starts with FF D8
                    end = buf.find(b"\xff\xd9", start + 2)   # and ends with FF D9
                    if start == -1 or end == -1:
                        break
                    jpg, buf = buf[start:end + 2], buf[end + 2:]
                    try:
                        frame = Image.open(io.BytesIO(jpg))
                        frame.load()
                        on_frame(frame)
                    except Exception:
                        pass                            # a damaged frame: skip it
        except Exception as exc:
            if keep_running():
                print(f"[camera] {exc} - retrying")
                time.sleep(2)


# -- The window --------------------------------------------------------------
class StarterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("JetRover - starter")
        self.running = True

        self.client = RosbridgeClient(ROBOT_IP, ROSBRIDGE_PORT)
        self.lx = self.ly = self.az = 0.0       # the velocity we keep publishing
        self.latest_frame = None                # newest camera frame (PIL image)
        self._photo = None                      # tkinter needs us to keep a reference

        self.build_layout()
        self.bind_keys()

        threading.Thread(target=self.connect_loop, daemon=True).start()
        camera_url = (f"http://{ROBOT_IP}:{VIDEO_PORT}/stream"
                      f"?topic={CAMERA_TOPIC}&type=mjpeg&quality=65")
        threading.Thread(target=read_mjpeg, daemon=True,
                         args=(camera_url, self.on_frame, lambda: self.running)).start()

        self.publish_loop()
        self.refresh_camera()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)

    # -- layout --------------------------------------------------------------
    def build_layout(self):
        self.status = tk.Label(self.root, text="rosbridge: connecting...", anchor="w")
        self.status.pack(fill=tk.X, padx=8, pady=4)

        # A Canvas, not a Label: a canvas can also draw shapes and text on top
        # of the picture (create_rectangle, create_text, ...).
        self.view = tk.Canvas(self.root, width=VIEW_W, height=VIEW_H,
                              bg="black", highlightthickness=0)
        self.view.pack(padx=8)

        controls = tk.Frame(self.root)
        controls.pack(fill=tk.X, padx=8, pady=8)

        # A "hold to drive" button: press sets a velocity, release clears it.
        forward = tk.Button(controls, text="Forward (hold)", width=14)
        forward.pack(side=tk.LEFT)
        forward.bind("<ButtonPress-1>",   lambda e: self.set_drive(lx=DRIVE_SPEED))
        forward.bind("<ButtonRelease-1>", lambda e: self.set_drive(lx=0.0))

        tk.Button(controls, text="STOP", width=8, command=self.stop).pack(side=tk.LEFT, padx=8)

        # One servo slider. The arm has more servos than this - find out which.
        tk.Label(controls, text=f"servo {EXAMPLE_SERVO_ID}").pack(side=tk.LEFT, padx=(16, 4))
        slider = tk.Scale(controls, from_=SERVO_MIN, to=SERVO_MAX, orient=tk.HORIZONTAL, length=220)
        slider.set(500)
        # The command is attached AFTER set(), so opening the window does not
        # move the arm. The slider therefore starts at 500 wherever the servo
        # really is: the GUI does not know the arm's true position.
        slider.config(command=lambda v: self.set_servo(EXAMPLE_SERVO_ID, int(v)))
        slider.pack(side=tk.LEFT)

        # TODO (README requirement 2): back, strafe left/right, rotate left/right.
        # TODO (README requirement 3): a control for EVERY arm servo, gripper included.
        # TODO (README requirement 6): a Grab button and a Drop button.
        # TODO (README requirement 9): make it something you'd want to use.

    def bind_keys(self):
        self.root.bind("<KeyPress-w>",   lambda e: self.set_drive(lx=DRIVE_SPEED))
        self.root.bind("<KeyRelease-w>", lambda e: self.set_drive(lx=0.0))
        self.root.bind("<space>",        lambda e: self.stop())
        # TODO (README requirements 5 and 7): the rest of the keyboard.
        # Heads-up: HOLDING a key makes Windows send the key-press event over
        # and over (auto-repeat), not once.

    # -- robot commands ------------------------------------------------------
    def set_drive(self, lx=None, ly=None, az=None):
        """Change only the parts of the velocity that were given."""
        if lx is not None: self.lx = lx
        if ly is not None: self.ly = ly
        if az is not None: self.az = az

    def stop(self):
        self.lx = self.ly = self.az = 0.0
        self.publish_velocity()

    def publish_velocity(self):
        # geometry_msgs/msg/Twist. You met it in Lab 1; the JetRover's mecanum
        # wheels mean linear.y (strafe) works here too.
        self.client.publish(CMD_VEL_TOPIC, {
            "linear":  {"x": self.lx, "y": self.ly, "z": 0.0},
            "angular": {"x": 0.0, "y": 0.0, "z": self.az},
        })

    def set_servo(self, servo_id, position, duration=0.2):
        """Move one bus servo. `duration` is how long (seconds) the servo takes
        to get there: small = fast and violent, large = slow and gentle."""
        position = max(SERVO_MIN, min(SERVO_MAX, int(position)))
        self.client.publish(SERVO_TOPIC, {
            "duration": float(duration),
            "position": [{"id": servo_id, "position": position}],
        })

    # -- loops ---------------------------------------------------------------
    def connect_loop(self):
        """Background thread: keep trying until rosbridge answers."""
        while self.running and not self.client.connected:
            if self.client.connect():
                self.client.advertise(CMD_VEL_TOPIC, CMD_VEL_TYPE)
                self.client.advertise(SERVO_TOPIC, SERVO_TYPE)
            else:
                time.sleep(3)

    def publish_loop(self):
        """Main thread, 10 times a second: send the current velocity."""
        if not self.running:
            return
        self.publish_velocity()
        if self.client.connected:
            self.status.config(text=f"rosbridge: connected to {ROBOT_IP}", fg="green")
        else:
            self.status.config(text=f"rosbridge: NOT connected to {ROBOT_IP}", fg="red")
        self.root.after(PUBLISH_PERIOD_MS, self.publish_loop)

    def on_frame(self, frame):
        """Camera thread: just remember the newest frame. If frames arrive
        faster than we can draw them, the old ones are dropped, not queued."""
        self.latest_frame = frame

    def refresh_camera(self):
        """Main thread, ~30 times a second: draw the newest frame."""
        if not self.running:
            return
        frame, self.latest_frame = self.latest_frame, None
        if frame is not None:
            # The frame is shrunk to fit the view. Anything you later draw on
            # top that was measured in CAMERA pixels has to be scaled the same way.
            shown = frame.copy()
            shown.thumbnail((VIEW_W, VIEW_H))
            self._photo = ImageTk.PhotoImage(shown)
            self.view.delete("all")
            self.view.create_image(VIEW_W // 2, VIEW_H // 2, image=self._photo)
            # TODO (README requirement 1): run your detector and draw its boxes.
            # Think about WHERE the model runs: a slow model called right here
            # would freeze the whole window.
        self.root.after(33, self.refresh_camera)

    def quit(self):
        self.running = False
        self.stop()                 # never leave the robot driving
        time.sleep(0.1)
        self.client.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    StarterApp(root)
    root.mainloop()
