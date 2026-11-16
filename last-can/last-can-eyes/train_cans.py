#!/usr/bin/env python3
"""
Sample: train a YOLO object detector (Ultralytics) on Redbull Cans.

A testing model needed for the cans, on
data set of Redbull Cans, find every
can in a picture, draw a box around it and say which can it is.



What it does, in order:
    1. Builds a small detection dataset from the Redbull Cans pictures and labels in data/redbull_v5.
    2. Fine-tunes a pretrained YOLO model (yolo11n.pt) on it.
    3. Scores the best weights on the validation pictures.
    4. Runs the trained model on a few validation pictures and saves them with
       the boxes drawn, so you can see what it learned.

Usage (from this folder, with your virtual environment active):
    python train_cans.py
    python train_cans.py --epochs 20 --name longer
    python train_cans.py --model yolo11s.pt --set degrees=10 scale=0.5

Everything it makes goes in this folder:
    data/redbull_v5_yolo/            the dataset it built (look inside!)
    runs/redbull_v5/<name>/          training curves, example batches, weights/best.pt
    runs/redbull_v5/<name>_predict/  validation pictures with predicted boxes

It will not find cans. FROM_DIGITS_TO_CANS.md lists what has to change, and why.
"""

import argparse
import glob
import json
import os
import random
import sys

import torch
from ultralytics import YOLO

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data", "data", "redbull_v5")   # the folder with the pictures and labels

NO_GPU = """
PyTorch cannot see an NVIDIA GPU, so this would train on the CPU.

  installed PyTorch build: {version}
  (a build that can use the GPU has "+cu" in its version, e.g. 2.11.0+cu128)

Fix it before you train:
  1. Is the virtual environment active? The prompt should start with (.venv).
  2. Reinstall PyTorch with CUDA support:
       pip uninstall -y torch torchvision
       pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cu128
  3. Check:  python -c "import torch; print(torch.cuda.is_available())"   -> True
  4. Still False? Run  nvidia-smi . If that fails too, tell your TA.

(--cpu runs on the CPU anyway. It is far slower; use it only if your TA says so.)
"""


def pick_device(allow_cpu=False):
    """Device 0 = the first NVIDIA GPU. Anything else is a broken install, so
    the script stops and says why instead of quietly training on the CPU at a
    fraction of the speed."""
    if torch.cuda.is_available():
        gpu = torch.cuda.get_device_properties(0)
        print(f"GPU: {gpu.name}, {gpu.total_memory / 1024 ** 3:.0f} GB   "
              f"(PyTorch {torch.__version__})")
        return 0
    if allow_cpu:
        print("WARNING: no GPU visible - training on the CPU because of --cpu.")
        return "cpu"
    sys.exit(NO_GPU.format(version=torch.__version__))



def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="yolo11n.pt",
                    help="pretrained weights to start from (yolo11n/s/m.pt, yolov8n.pt, ...)")
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--conf", type=float, default=0.25, help="confidence cut-off for the saved example pictures")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--name", default=None, help="run name (default: model stem)")
    ap.add_argument("--set", nargs="*", default=[], metavar="KEY=VALUE",
                    help="extra Ultralytics train args, e.g. scale=0.9 degrees=10")
    ap.add_argument("--cpu", action="store_true",
                    help="train on the CPU if no GPU is visible (slow; only if your TA says so)")
    args = ap.parse_args()
    DEVICE = pick_device(allow_cpu=args.cpu)

    extra = {}
    for kv in args.set:
        k, v = kv.split("=", 1)
        try:
            v = float(v) if "." in v else int(v)
        except ValueError:
            pass
        extra[k] = v
    # Ultralytics mirrors half the training pictures left-to-right by default.
    # A mirrored can is a can, so it is switched on here.
   # extra.setdefault("fliplr", 0.0)

    data_yaml = os.path.join(DATA_DIR, "data.yaml")
    if not os.path.isfile(data_yaml):
        sys.exit(f"Dataset configuration not found: {data_yaml}")
   
    # ── Step 2: train ──────────────────────────────────────────────────────
    name = args.name or os.path.splitext(os.path.basename(args.model))[0]
    project = os.path.join(HERE, "runs", "cans")
    model = YOLO(args.model)                 # downloaded the first time it is used
    model.train(data=data_yaml,
                epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
                device=DEVICE, workers=args.workers, project=project, name=name,
                exist_ok=True, patience=20, seed=0, plots=True, **extra)

    # ── Step 3: score the best weights on the validation pictures ─────────
    run_dir = os.path.join(project, name)
    best = YOLO(os.path.join(run_dir, "weights", "best.pt"))
    val = best.val(data=data_yaml,
                   imgsz=args.imgsz, device=DEVICE, project=project, name=name + "_val",
                   exist_ok=True)
    results = {"val": {"mAP50": float(val.box.map50), "mAP50-95": float(val.box.map),
                       "precision": float(val.box.mp), "recall": float(val.box.mr)}}
    print(f"\nbest val: {results['val']}")

    # ── Step 4: use the model on pictures, the way your GUI will ──────────
    imgs = sorted(glob.glob(os.path.join(DATA_DIR, "valid", "images", "*.jpg")))[:12]
    for r in best.predict(imgs, conf=args.conf, imgsz=args.imgsz, device=DEVICE,
                          stream=True, save=True, project=project,
                          name=name + "_predict", exist_ok=True, verbose=False):
        found = [f"{best.names[int(c)]} ({p:.2f})" for c, p in zip(r.boxes.cls, r.boxes.conf)]
        print(f"  {os.path.basename(r.path)}: {', '.join(found) or 'nothing'}")
    print(f"pictures with boxes drawn: {os.path.join(project, name + '_predict')}")

    with open(os.path.join(run_dir, "results.json"), "w") as f:
        json.dump(results, f, indent=2)
    print(f"results: {os.path.join(run_dir, 'results.json')}")
    print(f"trained weights: {os.path.join(run_dir, 'weights', 'best.pt')}")


if __name__ == "__main__":
    main()
