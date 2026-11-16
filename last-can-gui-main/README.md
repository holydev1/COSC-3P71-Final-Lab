# The Last Can — Part 1: The Cockpit (GUI) — 10 marks

> *A rover with no cockpit is a rover nobody can steer. Before it can hunt, its
> crew needs to see what it sees and reach every wheel and every joint.*

You build the window your group uses to run the whole mission: the camera
feed, the detections, the driving, the arm, and the Grab and Drop controls.

This part is **marked mostly from the code you submit**, so it has to run on a
marker's computer, not only on yours.

The assignment as a whole (mission, rules, setup, attendance, full rubric) is
in the [main repository](https://github.com/ccorbett0116/last-can). Do its
"Getting started" section first. Paths like `docs/robot_guide.md` and
`tools/list_topics.py` on this page are in that repository.

---

## What your GUI must have, and what it's worth

| # | Requirement | Marks | Full marks when |
|---|---|---|---|
| 1 | **Boxes drawn around recognised objects** on the camera image, using your group's model from [Part 2](https://github.com/ccorbett0116/last-can-eyes) | 1.5 | Detections from your own model are drawn on the live image, in the right place, and follow the can as it moves |
| 2 | **On-screen driving controls** for forward, back, strafing (left and right) and rotation (left and right) | 1.5 | All six work from the GUI, and the robot stops when the control is released |
| 3 | **A slider or other control for every servo in the arm**, including the gripper | 1.5 | Every servo has its own control, labelled so you can tell which is which |
| 4 | **A live camera feed** showing what the robot sees | 1 | The robot's camera is shown live in the GUI |
| 5 | **Keyboard driving**: the robot can be moved with keys | 1 | The robot can be driven in every direction from the keyboard |
| 6 | **A Grab button and a Drop button** that start the routines from [Part 3](https://github.com/ccorbett0116/last-can-grabber) | 1 | One button starts the grab routine and another starts the drop routine |
| 7 | **Grab and Drop from the keyboard** as well | 0.5 | Both routines can also be started with a key press |
| 8 | *(Optional)* A **latency display** | — | No marks of its own |
| 9 | **Make it pretty.** A style and functionality grade is part of this section | 2 | See below |
|   | **Total** | **10** | |

Requirement 8 has no marks of its own, but a working latency display counts
in your favour under style and functionality. Decide for yourselves what
"latency" should mean here (camera delay? command delay? inference time?) and
say what you measured.

**Style and functionality (2 marks)** covers how the GUI looks *and* how well
it works as a tool:

| Marks | What it looks like |
|---|---|
| 2 | Clear, organised layout. Related controls are grouped and labelled. The GUI shows the robot's state (connected or not, what it's doing). It stays responsive, starts without errors and handles a missing robot gracefully. A new user could operate it without help |
| 1 | It works, but it's cluttered or unlabelled, gives little feedback, or has rough edges such as freezing or errors in the console |
| 0 | The starter's appearance with controls bolted on, or hard to use at all |

---

## The starter

[gui_starter.py](gui_starter.py) is a minimal window. Run it from the
`last-can` folder:

```bash
python last-can-gui/gui_starter.py
```

It already has one working example of each kind of thing you need:

| It does this | So you can see how to |
|---|---|
| Connects to rosbridge, shows a red/green status line | Talk to the robot (same idea as Lab 1) |
| Shows the camera | Read the MJPEG stream and put frames in a tkinter window |
| **Forward** button, held down | Make a hold-to-drive control |
| **W** key, **space** to stop | Bind keys |
| One slider for servo 1 | Send an arm servo a position |

It is a guideline. Extend it, restructure it, or start from your own Lab 1
GUI and borrow the parts you need.

If the status line stays red or the camera stays black, see the
troubleshooting table in `docs/robot_guide.md`.

---

## How it talks to the robot

```
   your computer                              the JetRover (Jetson Orin)
 ┌────────────────┐   JSON over websocket   ┌──────────────────────────┐
 │                │ ──────── :9090 ───────► │ rosbridge ─► ROS topics  │
 │   your GUI     │                         │   /cmd_vel, servos, ...  │
 │                │ ◄─────── :8080 ──────── │ web_video_server         │
 └────────────────┘   MJPEG over HTTP       │   ◄─ camera topic        │
                                            └──────────────────────────┘
```

- **Commands** go out as rosbridge `publish` messages, exactly as in Lab 1.
  The topics and message types are different on this robot. The starter has
  the two you need to begin; `docs/robot_guide.md` shows how to find and
  inspect the rest.
- **The camera** comes in as an MJPEG stream: an endless HTTP response made of
  JPEG images one after another. `read_mjpeg()` in the starter cuts it into
  frames.

---

## Things to think about

These are pointers, not instructions. How you solve them is your design.

**Boxes (requirement 1).** Your model gives you box coordinates in the pixels
of the frame it was given. The starter shrinks the frame before showing it.
Those are not the same pixels.

**Where the model runs.** tkinter does everything on one thread. If something
slow runs on it, the window freezes and so do your driving controls. A YOLO
model is slow compared with a 33 ms screen refresh. You don't have to run the
model on every frame, either. And check **what** it runs on: the lab PC has an
NVIDIA GPU, and a model quietly running on the CPU is several times slower
(see "Use the GPU" in the
[Part 2 instructions](https://github.com/ccorbett0116/last-can-eyes#9-use-the-gpu)).

**Driving (requirements 2 and 5).** The JetRover's mecanum wheels can strafe,
so all three parts of the `Twist` are useful: `linear.x`, `linear.y` and
`angular.z`. Find out for yourself which sign is which, with the wheels off
the ground. What should happen when two keys are held at once? What happens to
the robot if your program crashes while a key is down?

**Servos (requirement 3).** Find out how many servos the arm has, what their
ID numbers are, and what range each one can safely move through before you
give anybody a slider that goes from 0 to 1000. A servo driven into the
robot's own body, or into the floor, stalls and overheats.

**Grab and Drop (requirements 6 and 7).** These call code another group member
is writing. Agree on what that call looks like in the first session
(`docs/putting_it_together.md`). A grab takes several seconds: what should
the GUI do, and allow, while it's running?

**Pretty (requirement 9).** Someone who has never seen your GUI should be able
to tell what each control does and what state the robot is in (connected?
grabbing? can in view?) without asking. Layout, labels, grouping, feedback
and consistency are worth more than colours.

---

## What your teammates need from you

The other two parts are built and tested through your window, so what you
finish first decides how fast they can work.

| Who | What they need | When |
|---|---|---|
| Everyone | A window that connects and shows the camera, and to be shown how to start it on their own PC | End of week 1 |
| Arm wrangler | A slider for every servo, with the numbers visible. They find every pose by reading these | Week 1 |
| Vision trainer | A way to **save the current camera frame**. Frames from the robot's own camera are their best training and test pictures | Week 1 |
| Vision trainer | Boxes drawn on the live picture from a model file they give you | Week 2 |
| Arm wrangler | Grab and Drop controls that call their routines | Week 2 |

Until their real code exists, build against **stand-ins**: a detector that
always returns one made-up box, a grab that prints "grabbing…" and waits three
seconds. `docs/putting_it_together.md` describes them.

---

## Before you hand it in

- [ ] It starts with one command, written in your `HOW_TO_RUN.md`.
- [ ] It starts **without the robot** switched on, and says clearly that it
      isn't connected, rather than crashing.
- [ ] The robot's address is in **one obvious place**, not scattered through the code.
- [ ] The model file it loads is in your submission, and it's loaded by a
      relative path (not `C:\Users\you\...`).
- [ ] Closing the window stops the robot.
