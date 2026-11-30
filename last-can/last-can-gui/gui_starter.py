#!/usr/bin/env python3
"""
COSC 3P71 - Final Lab, Part 1: GUI starter.
Names : Georgia, Evan, Prince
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
from ultralytics import YOLO
from arm_pose_example  import connect, lift, tilt, rotate, grab, drop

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
ROTATE_SPEED      = 1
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
        self.ws = connect()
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

        main = tk.Frame(self.root)
        main.pack(padx=10, pady=4)

        view_side = tk.Frame(main)
        view_side.grid(row=0, column=0, padx=(0, 16))

        self.model = YOLO("C:\\Users\\vx24nw.CAMPUS\\3p71\\Final\\COSC-3P71-Final-Lab\\last-can\\last-can-eyes\\runs\\cans\\cans_v1\\weights\\best.pt")

        # A Canvas, not a Label: a canvas can also draw shapes and text on top
        # of the picture (create_rectangle, create_text, ...).
        self.view = tk.Canvas(view_side, width=VIEW_W, height=VIEW_H,
                              bg="black", highlightthickness=0, bd=0)
        self.view.pack(padx=8, anchor=tk.NW)

        self.count_label = tk.Label(view_side, text="redbull count: 0")
        self.count_label.pack(pady=4)

        controls = tk.Frame(main)
        controls.grid(row=0, column=1, sticky="n")

        function_pad = tk.Frame(controls)
        function_pad.pack(padx=10, pady=4)

        

        function_pad.grid_columnconfigure(1, minsize=25)

        start_button = tk.Button(function_pad, text="START", width=8, height=3, command=tilt)
        start_button.grid(row = 0, column = 0)
        
        grab_button = tk.Button(function_pad, text="GRAB", width=8, height=3, command=grab)
        grab_button.grid(row = 0, column = 1)

        lift_button = tk.Button(function_pad, text="LIFT", width=8, height=3, command=lift)
        lift_button.grid(row = 0, column = 2)


        rotate_button = tk.Button(function_pad, text="ROTATE", width=8, height=3, command=rotate)
        rotate_button.grid(row = 0, column = 3)


        drop_button = tk.Button(function_pad, text="DROP", width=8, height=3, command=drop)
        drop_button.grid(row = 0, column = 4)

        control_label = tk.Label(controls, text="Robot manual controls (you can also use WASD + QE and ZX): ", anchor="w")
        control_label.pack(padx=10, pady=4)

        move_pad = tk.Frame(controls)
        move_pad.pack(pady=4)

        # hold to drive grid
        forward_button = tk.Button(move_pad, text="▲", width=8, height=2)
        forward_button.grid(row=0, column=1)
        forward_button.bind("<ButtonPress-1>",   lambda e: self.set_drive(lx=DRIVE_SPEED))
        forward_button.bind("<ButtonRelease-1>", lambda e: self.set_drive(lx=0.0))

        left_button = tk.Button(move_pad, text="◀", width=8, height=2)
        left_button.grid(row=1, column=0)
        left_button.bind("<ButtonPress-1>",   lambda e: self.set_drive(ly=DRIVE_SPEED))
        left_button.bind("<ButtonRelease-1>", lambda e: self.set_drive(ly=0.0))

        right_button = tk.Button(move_pad, text="▶", width=8, height=2)
        right_button.grid(row=1, column=2)
        right_button.bind("<ButtonPress-1>",   lambda e: self.set_drive(ly=-DRIVE_SPEED))
        right_button.bind("<ButtonRelease-1>", lambda e: self.set_drive(ly=0.0))

        back_button = tk.Button(move_pad, text="▼", width=8, height=2)
        back_button.grid(row=2, column=1)
        back_button.bind("<ButtonPress-1>",   lambda e: self.set_drive(lx=-DRIVE_SPEED))
        back_button.bind("<ButtonRelease-1>", lambda e: self.set_drive(lx=0.0))

        rotate_l_button = tk.Button(move_pad, text="⟲", width=8, height=2)
        rotate_l_button.grid(row=0, column=0)
        rotate_l_button.bind("<ButtonPress-1>",   lambda e: self.set_drive(az=ROTATE_SPEED))
        rotate_l_button.bind("<ButtonRelease-1>", lambda e: self.set_drive(az=0.0))

        rotate_l_button = tk.Button(move_pad, text="⟳", width=8, height=2)
        rotate_l_button.grid(row=0, column=2)
        rotate_l_button.bind("<ButtonPress-1>",   lambda e: self.set_drive(az=-ROTATE_SPEED))
        rotate_l_button.bind("<ButtonRelease-1>", lambda e: self.set_drive(az=0.0))

        stop_button = tk.Button(move_pad, text="STOP", width=8, height=2, command=self.stop)
        stop_button.grid(row=1, column=1)

        # One servo slider. The arm has more servos than this - find out which.

        # The command is attached AFTER set(), so opening the window does not
        # move the arm. The slider therefore starts at 500 wherever the servo
        # really is: the GUI does not know the arm's true position.

        slider_grid = tk.Frame(controls)
        slider_grid.pack(pady=4)
        
        tk.Label(slider_grid, text=f"Rotate base").grid(row=0, column=0, padx=(16, 4))
        slider1 = tk.Scale(slider_grid, from_=SERVO_MAX, to=SERVO_MIN, orient=tk.HORIZONTAL, length=220)
        slider1.set(500)
        slider1.config(command=lambda v: self.set_servo(1, int(v)))
        slider1.grid(row=0, column=1)

        tk.Label(slider_grid, text=f"Arm joint 1").grid(row=1, column=0, padx=(16, 4))
        slider2 = tk.Scale(slider_grid, from_= SERVO_MIN, to=SERVO_MAX, orient=tk.HORIZONTAL, length=220)
        slider2.set(500)
        slider2.config(command=lambda v: self.set_servo(2, int(v)))
        slider2.grid(row=1, column=1)

        tk.Label(slider_grid, text=f"Arm joint 2").grid(row=2, column=0, padx=(16, 4))
        slider3 = tk.Scale(slider_grid, from_=SERVO_MIN, to=SERVO_MAX, orient=tk.HORIZONTAL, length=220)
        slider3.set(500)
        slider3.config(command=lambda v: self.set_servo(3, int(v)))
        slider3.grid(row=2, column=1)

        tk.Label(slider_grid, text=f"Grabber vertical").grid(row=3, column=0, padx=(16, 4))
        slider4 = tk.Scale(slider_grid, from_=SERVO_MIN, to=SERVO_MAX, orient=tk.HORIZONTAL, length=220)
        slider4.set(500)
        slider4.config(command=lambda v: self.set_servo(4, int(v)))
        slider4.grid(row=3, column=1)

        tk.Label(slider_grid, text=f"Rotate grabber").grid(row=4, column=0, padx=(16, 4))
        slider5 = tk.Scale(slider_grid, from_=SERVO_MIN, to=SERVO_MAX, orient=tk.HORIZONTAL, length=220)
        slider5.set(500)
        slider5.config(command=lambda v: self.set_servo(5, int(v)))
        slider5.grid(row=4, column=1)

        tk.Label(slider_grid, text=f"Grabber grabbing").grid(row=5, column=0, padx=(16, 4))
        slider6 = tk.Scale(slider_grid, from_=SERVO_MIN, to=SERVO_MAX, orient=tk.HORIZONTAL, length=220)
        slider6.set(500)
        slider6.config(command=lambda v: self.set_servo(10, int(v)))
        slider6.grid(row=5, column=1)
        

        # TODO while grab and drop are running, stop GUI
        # TODO (README requirement 9): make it something you'd want to use.

    def bind_keys(self):
        self.root.bind("<KeyPress-w>",   lambda e: self.set_drive(lx=DRIVE_SPEED))
        self.root.bind("<KeyRelease-w>", lambda e: self.set_drive(lx=0.0))
        self.root.bind("<KeyPress-a>",   lambda e: self.set_drive(ly=DRIVE_SPEED))
        self.root.bind("<KeyRelease-a>", lambda e: self.set_drive(lx=0.0))
        self.root.bind("<KeyPress-d>",   lambda e: self.set_drive(ly=-DRIVE_SPEED))
        self.root.bind("<KeyRelease-d>", lambda e: self.set_drive(lx=0.0))
        self.root.bind("<KeyPress-s>",   lambda e: self.set_drive(lx=-DRIVE_SPEED))
        self.root.bind("<KeyRelease-s>", lambda e: self.set_drive(lx=0.0))
        self.root.bind("<KeyPress-q>",   lambda e: self.set_drive(az=ROTATE_SPEED))
        self.root.bind("<KeyRelease-q>", lambda e: self.set_drive(az=0.0))
        self.root.bind("<KeyPress-s>",   lambda e: self.set_drive(lx=-ROTATE_SPEED))
        self.root.bind("<KeyRelease-s>", lambda e: self.set_drive(lx=0.0))
        self.root.bind("<KeyPress-z>",   lambda e: self.grab())
        self.root.bind("<KeyPress-x>",   lambda e: self.drop())
        self.root.bind("<space>",        lambda e: self.stop())
    
    def grab(self):
        pass

    def drop(self):
        pass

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

    def set_servo(self, servo_id, position, duration=2):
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
        rb_count = 0
        if frame is not None:
            # The frame is shrunk to fit the view. Anything you later draw on
            # top that was measured in CAMERA pixels has to be scaled the same way.
            self.view.config(width=VIEW_W, height=VIEW_H)
            shown = frame.copy()
            shown.thumbnail((VIEW_W, VIEW_H))
            self._photo = ImageTk.PhotoImage(shown)
            self.view.delete("all")
            self.view.create_image(0, 0, anchor=tk.NW, image=self._photo)

            results = self.model(shown, conf=0.15, verbose=False)

            for result in results:
                for box in result.boxes:
                    rb_count += 1
                    x1, y1, x2, y2 = box.xyxy[0].tolist()
                    label = self.model.names[int(box.cls[0])]
                    conf = float(box.conf[0])

                    self.view.create_rectangle(x1, y1, x2, y2, outline="#00FF00", width=2)
                    self.view.create_text(
                        x1, max(y1 - 5, 15),  # Keeps label from going off the top edge
                        text=f"{label} {conf:.2f}",
                        fill="#00FF00",
                        anchor=tk.SW,
                        font=("Arial", 10, "bold")
                    )
        self.count_label.config(text= f"redbull count: {rb_count}")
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
