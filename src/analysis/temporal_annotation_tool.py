"""FCAJ NITYMED Temporal Annotation Tool (Windows, offline).

Run from project root:
    python src/analysis/temporal_annotation_tool.py

Dependencies: opencv-python, numpy. Tkinter is included in normal Python Windows installs.
Keeps source MP4 / feature CSV immutable. Writes only verified annotations CSV.
Suggested candidate intervals and prior pilot labels are DRAFT review aids, never ground truth.
"""
from __future__ import annotations

import argparse
import base64
import csv
import math
import json
import os
import tempfile
import tkinter as tk
from bisect import bisect_left
from pathlib import Path, PureWindowsPath
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

import cv2

LABELS = ("NORMAL", "MICROSLEEP", "YAWNING", "EYE_CLOSURE", "HEAD_NOD", "HEAD_TURN", "UNCERTAIN")
FEATURES = (("ear", "EAR", "#0f766e"), ("mar", "MAR", "#b45309"),
            ("pitch_deg", "Pitch (relative °)", "#2563eb"),
            ("yaw_deg", "Yaw (relative °)", "#9333ea"))
OUTPUT_COLUMNS = ("video_id", "start_sec", "end_sec", "labels", "annotator",
                  "notes", "annotation_source", "review_status")


def csv_rows(path: Path):
    if not path.is_file():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def number(x, default=None):
    try:
        z = float(x)
        return z if math.isfinite(z) else default
    except (TypeError, ValueError):
        return default


def load_features(path: Path):
    rows = csv_rows(path)
    if not rows:
        raise ValueError(f"Empty or missing feature CSV: {path}")

    columns = set(rows[0])
    if "timestamp_ms" in columns:
        time_s = [number(r.get("timestamp_ms"), 0.0) / 1000.0 for r in rows]
    elif "timestamp_sec" in columns:
        time_s = [number(r.get("timestamp_sec"), 0.0) for r in rows]
    else:
        raise ValueError(f"No supported timestamp column in feature CSV: {path}")

    if any(y <= x for x, y in zip(time_s, time_s[1:])):
        raise ValueError(f"Non-monotonic timestamps in feature CSV: {path}")

    aliases = {
        "ear": ("ear", "EAR", "eye_aspect_ratio"),
        "mar": ("mar", "MAR", "mouth_aspect_ratio"),
        "pitch_deg": ("pitch_deg", "pitch_raw_deg", "pitch_relative_deg"),
        "yaw_deg": ("yaw_deg", "yaw_raw_deg", "yaw_relative_deg"),
    }
    values = {}
    for key, names in aliases.items():
        column = next((name for name in names if name in columns), None)
        values[key] = [number(row.get(column)) for row in rows] if column else [None] * len(rows)

    if not any(value is not None for value in values["ear"]):
        raise ValueError(f"EAR column not found in feature CSV: {path}")
    return time_s, values, rows


def save_annotations(path: Path, annotations, fieldnames=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = fieldnames or OUTPUT_COLUMNS
    fd, temp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp", prefix=".annotations_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(annotations)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.remove(temp_name)


def normalize_labels(text):
    labels = [x.strip().upper() for x in text.split("|") if x.strip()]
    if not labels or any(x not in LABELS for x in labels):
        raise ValueError(f"Unknown labels: {text}")
    if "UNCERTAIN" in labels and len(labels) != 1:
        raise ValueError("UNCERTAIN must be used alone")
    if "NORMAL" in labels and len(labels) != 1:
        raise ValueError("NORMAL must be used alone")
    return "|".join(dict.fromkeys(labels))


class AnnotationTool:
    def __init__(self, root, project_root, initial_video=None):
        self.root = root
        self.project = project_root

        # Main downloaded dataset + legacy 4-video pilot folder.
        self.video_roots = [
            project_root / "data" / "raw" / "nitymed_full",
            project_root / "data" / "raw" / "nitymed",
        ]
        self.feature_root = project_root / "data" / "processed" / "features" / "nitymed_full"
        self.legacy_feature_dir = project_root / "data" / "features" / "nitymed_v2"
        self.label_dir = project_root / "data" / "labels" / "nitymed"
        self.output_dir = self.label_dir / "verified"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.progress_path = self.output_dir / "video_review_progress.csv"
        self.report_path = self.label_dir / "candidates_v2" / "candidate_report.json"

        self.candidate_report = {}
        if self.report_path.is_file():
            try:
                self.candidate_report = json.loads(self.report_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self.candidate_report = {}

        self.video_paths = {}
        self.video_meta = {}
        for video_root in self.video_roots:
            if not video_root.exists():
                continue
            for path in video_root.rglob("*"):
                if not path.is_file() or path.suffix.lower() != ".mp4":
                    continue
                # Prefer nitymed_full over the old pilot if names overlap.
                if path.name not in self.video_paths or "nitymed_full" in str(video_root).lower():
                    self.video_paths[path.name] = path
                    try:
                        relative = path.relative_to(video_root)
                    except ValueError:
                        relative = Path(path.name)
                    parts = relative.parts
                    source_class = parts[0].upper() if len(parts) > 1 else "LEGACY"
                    self.video_meta[path.name] = {
                        "relative_path": str(relative).replace("\\", "/"),
                        "source_class": source_class,
                        "root": video_root,
                    }

        self.video_names = sorted(self.video_paths)
        self.video_index = {name: i for i, name in enumerate(self.video_names)}
        self.progress_rows = {
            row.get("video_id"): row
            for row in csv_rows(self.progress_path)
            if row.get("video_id")
        }

        self.cap = None
        self.video_id = None
        self.fps = 25.0
        self.frame_count = 0
        self.duration = 0.0
        self.position = 0.0
        self.playing = False
        self.frame_image = None
        self.times = []
        self.values = {}
        self.annotations = []
        self.scrubbing = False
        self.selected_annotation = None

        self.video_var = tk.StringVar()
        self.time_var = tk.StringVar(value="00:00.00 / 00:00.00")
        self.status_var = tk.StringVar(value="Manual mode: review the original video; no candidate labels are preloaded.")
        self.progress_var = tk.StringVar(value=self.progress_summary())
        self.start_var = tk.StringVar()
        self.end_var = tk.StringVar()
        self.annotator_var = tk.StringVar(value="researcher")
        self.notes_var = tk.StringVar()
        self.label_vars = {name: tk.BooleanVar(value=False) for name in LABELS}
        self.plot_window = tk.DoubleVar(value=20.0)

        self._build_ui()
        self.video_select["values"] = self.video_names

        if not self.video_names:
            roots = "\\n".join(str(root) for root in self.video_roots)
            messagebox.showerror("No videos", f"No MP4 videos found under:\\n{roots}")
        else:
            preferred = initial_video if initial_video in self.video_names else self.first_unreviewed_video()
            self.video_var.set(preferred or self.video_names[0])
            self.open_video()

        self.refresh_video_list()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def resolve_feature_path(self, video_id):
        video_path = self.video_paths[video_id]
        meta = self.video_meta.get(video_id, {})
        source_root = meta.get("root")

        # Preferred: mirror the video's relative path under processed/features/nitymed_full.
        if source_root and "nitymed_full" in str(source_root).lower():
            try:
                relative = video_path.relative_to(source_root).with_suffix(".csv")
                mirrored = self.feature_root / relative
                if mirrored.is_file():
                    return mirrored
            except ValueError:
                pass

        # Fallback: use the recorded feature path from the candidate report, if present.
        for item in self.candidate_report.get("video_reports", []):
            if item.get("video_id") != video_id:
                continue
            raw = str(item.get("feature_csv", "")).strip()
            if raw:
                parts = list(PureWindowsPath(raw).parts)
                lowered = [part.lower() for part in parts]
                if "nitymed_full" in lowered:
                    relative_parts = parts[lowered.index("nitymed_full") + 1:]
                    candidate = self.feature_root.joinpath(*relative_parts)
                    if candidate.is_file():
                        return candidate

        # Fallback: recursive basename search, then legacy pilot feature folder.
        if self.feature_root.exists():
            matches = list(self.feature_root.rglob(f"{Path(video_id).stem}.csv"))
            if matches:
                # Prefer a matching class/relative directory if available.
                source_class = str(meta.get("source_class", "")).lower()
                class_matches = [p for p in matches if source_class and source_class in str(p).lower()]
                return class_matches[0] if class_matches else matches[0]

        legacy = self.legacy_feature_dir / f"{Path(video_id).stem}.csv"
        if legacy.is_file():
            return legacy
        return None

    def progress_summary(self):
        total = len(getattr(self, "video_names", []))
        reviewed = sum(
            1 for name in getattr(self, "video_names", [])
            if self.progress_rows.get(name, {}).get("status") == "REVIEWED"
        )
        return f"Dataset review: {reviewed}/{total} videos completed"

    def first_unreviewed_video(self):
        for name in self.video_names:
            if self.progress_rows.get(name, {}).get("status") != "REVIEWED":
                return name
        return self.video_names[0] if self.video_names else None

    def save_video_progress(self, status="REVIEWED"):
        if not self.video_id:
            return
        meta = self.video_meta.get(self.video_id, {})
        self.progress_rows[self.video_id] = {
            "video_id": self.video_id,
            "video_relpath": meta.get("relative_path", ""),
            "source_class": meta.get("source_class", ""),
            "status": status,
            "reviewer": self.annotator_var.get().strip(),
            "reviewed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        fields = ["video_id", "video_relpath", "source_class", "status", "reviewer", "reviewed_at"]
        save_annotations(self.progress_path, list(self.progress_rows.values()), fields)
        self.progress_var.set(self.progress_summary())
        self.refresh_video_list()

    def refresh_video_list(self):
        if not hasattr(self, "video_tree"):
            return
        self.video_tree.delete(*self.video_tree.get_children())
        for name in self.video_names:
            meta = self.video_meta.get(name, {})
            status = self.progress_rows.get(name, {}).get("status", "NOT REVIEWED")
            self.video_tree.insert(
                "", "end", iid=name,
                values=(meta.get("source_class", ""), name, status)
            )
        if self.video_id and self.video_id in self.video_names:
            self.video_tree.selection_set(self.video_id)
            self.video_tree.see(self.video_id)

    def select_video_from_list(self, _=None):
        selected = self.video_tree.selection()
        if not selected:
            return
        name = selected[0]
        self.video_var.set(name)
        self.open_video()

    def navigate_video(self, step=1, unreviewed_only=False):
        if not self.video_names:
            return
        current = self.video_index.get(self.video_id, -1)
        for offset in range(1, len(self.video_names) + 1):
            idx = (current + step * offset) % len(self.video_names)
            name = self.video_names[idx]
            if not unreviewed_only or self.progress_rows.get(name, {}).get("status") != "REVIEWED":
                self.video_var.set(name)
                self.open_video()
                return
        messagebox.showinfo("Dataset review", "All videos have been marked as reviewed.")

    def mark_video_reviewed_and_next(self):
        if not self.video_id:
            return
        has_unsaved_input = bool(
            self.start_var.get().strip()
            or self.end_var.get().strip()
            or self.notes_var.get().strip()
            or any(var.get() for var in self.label_vars.values())
        )
        if has_unsaved_input:
            messagebox.showwarning(
                "Unsaved annotation",
                "Save or clear the current interval before marking this video as reviewed."
            )
            return
        self.save_video_progress("REVIEWED")
        self.navigate_video(step=1, unreviewed_only=True)

    def _build_ui(self):
        self.root.title("FCAJ — Manual Temporal Annotation | NITYMED Full Dataset")
        self.root.geometry("1340x920")
        self.root.minsize(1080, 760)
        wrap = ttk.Frame(self.root, padding=8)
        wrap.pack(fill="both", expand=True)

        top = ttk.Frame(wrap)
        top.pack(fill="x", pady=(0, 5))
        ttk.Label(top, text="Video").pack(side="left")
        self.video_select = ttk.Combobox(top, textvariable=self.video_var, state="readonly", width=27)
        self.video_select.pack(side="left", padx=6)
        self.video_select.bind("<<ComboboxSelected>>", lambda _: self.open_video())
        ttk.Button(top, text="◀ Previous", command=lambda: self.navigate_video(-1)).pack(side="left", padx=2)
        ttk.Button(top, text="Next ▶", command=lambda: self.navigate_video(1)).pack(side="left", padx=2)
        ttk.Label(top, text="Annotator").pack(side="left", padx=(10, 3))
        ttk.Entry(top, textvariable=self.annotator_var, width=13).pack(side="left")
        ttk.Button(top, text="Mark reviewed + next", command=self.mark_video_reviewed_and_next).pack(side="left", padx=6)
        ttk.Label(top, textvariable=self.status_var, foreground="#475569").pack(side="right")

        main = ttk.Panedwindow(wrap, orient="horizontal")
        main.pack(fill="both", expand=True)
        left = ttk.Frame(main)
        right = ttk.Frame(main)
        main.add(left, weight=3)
        main.add(right, weight=2)

        self.video_canvas = tk.Canvas(left, bg="#0f172a", height=415, highlightthickness=0)
        self.video_canvas.pack(fill="x", padx=(0, 8))
        self.video_canvas.bind("<Configure>", lambda _: self.show_frame())
        controls = ttk.Frame(left)
        controls.pack(fill="x", pady=6)
        self.play_btn = ttk.Button(controls, text="▶ Play / Pause (Space)", command=self.toggle_play)
        self.play_btn.pack(side="left")
        ttk.Button(controls, text="◀ 1s", command=lambda: self.seek(self.position - 1)).pack(side="left", padx=4)
        ttk.Button(controls, text="1s ▶", command=lambda: self.seek(self.position + 1)).pack(side="left")
        ttk.Label(controls, textvariable=self.time_var).pack(side="right")
        self.seek_scale = ttk.Scale(left, from_=0, to=100, orient="horizontal")
        self.seek_scale.pack(fill="x", padx=(0, 8))
        self.seek_scale.bind("<ButtonPress-1>", lambda _: self._set_scrubbing(True))
        self.seek_scale.bind("<ButtonRelease-1>", self._on_scrub_release)
        self.seek_scale.bind("<B1-Motion>", self._on_scrub_motion)

        plot_header = ttk.Frame(left)
        plot_header.pack(fill="x", pady=(8, 2))
        ttk.Label(plot_header, text="Signals — feature CSV aligned to video time", font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Label(plot_header, text="View ± seconds:").pack(side="right")
        ttk.Combobox(plot_header, textvariable=self.plot_window, values=[5, 10, 20, 40], width=5,
                     state="readonly").pack(side="right", padx=4)
        self.signal_canvas = tk.Canvas(left, bg="#ffffff", height=296, highlightthickness=1,
                                       highlightbackground="#cbd5e1")
        self.signal_canvas.pack(fill="both", expand=True, padx=(0, 8))
        self.signal_canvas.bind("<Configure>", lambda _: self.draw_signals())
        self.signal_canvas.bind("<Button-1>", self._plot_seek)
        ttk.Label(left, text="Signals are measurements; candidate suggestions are not ground truth. "
                        "Relative Pitch/Yaw depend on camera reference.", foreground="#64748b").pack(anchor="w", pady=4)

        review_box = ttk.LabelFrame(right, text="Dataset videos — double-click to open", padding=5)
        review_box.pack(fill="both", expand=True)
        self.video_tree = ttk.Treeview(
            review_box, columns=("class", "video", "status"),
            show="headings", height=10, selectmode="browse"
        )
        for key, width in (("class", 92), ("video", 190), ("status", 105)):
            self.video_tree.heading(key, text=key.title())
            self.video_tree.column(key, width=width, anchor="center")
        video_sb = ttk.Scrollbar(review_box, orient="vertical", command=self.video_tree.yview)
        self.video_tree.configure(yscrollcommand=video_sb.set)
        self.video_tree.pack(side="left", fill="both", expand=True)
        video_sb.pack(side="left", fill="y")
        self.video_tree.bind("<Double-1>", self.select_video_from_list)
        ttk.Label(right, textvariable=self.progress_var, foreground="#0f766e").pack(anchor="w", pady=5)

        edit_box = ttk.LabelFrame(right, text="Confirmed interval (seconds)", padding=8)
        edit_box.pack(fill="x", pady=5)
        bounds = ttk.Frame(edit_box)
        bounds.pack(fill="x")
        for title, var, setfunc in (("Start", self.start_var, self.mark_start),
                                    ("End", self.end_var, self.mark_end)):
            ttk.Label(bounds, text=title).pack(side="left", padx=(0, 3))
            ttk.Entry(bounds, textvariable=var, width=9).pack(side="left", padx=(0, 4))
            ttk.Button(bounds, text="Use current", command=setfunc).pack(side="left", padx=(0, 12))
        ttk.Label(edit_box, text="Labels (NORMAL / UNCERTAIN must be selected alone):").pack(anchor="w", pady=(7, 2))
        label_grid = ttk.Frame(edit_box)
        label_grid.pack(fill="x")
        for i, (name, var) in enumerate(self.label_vars.items()):
            ttk.Checkbutton(label_grid, text=name, variable=var).grid(row=i // 3, column=i % 3,
                                                                     sticky="w", padx=(0, 8), pady=2)
        ttk.Label(edit_box, text="Notes").pack(anchor="w", pady=(7, 0))
        ttk.Entry(edit_box, textvariable=self.notes_var).pack(fill="x")
        buttons = ttk.Frame(edit_box)
        buttons.pack(fill="x", pady=7)
        ttk.Button(buttons, text="Save VERIFIED", command=self.save_current).pack(side="left")
        ttk.Button(buttons, text="Clear input", command=self.clear_editor).pack(side="left", padx=7)
        ttk.Button(buttons, text="Delete selected", command=self.delete_selected).pack(side="right")

        saved_box = ttk.LabelFrame(right, text="Verified annotations — double click to edit", padding=5)
        saved_box.pack(fill="both", expand=True)
        self.saved_tree = ttk.Treeview(saved_box, columns=("start", "end", "labels"), show="headings", height=7)
        for key, w in (("start", 80), ("end", 80), ("labels", 260)):
            self.saved_tree.heading(key, text=key.title())
            self.saved_tree.column(key, width=w, anchor="w")
        self.saved_tree.pack(fill="both", expand=True)
        self.saved_tree.bind("<Double-1>", self.edit_saved)
        ttk.Label(right, text="Output: data/labels/nitymed/verified/<video>_verified.csv",
                  foreground="#64748b").pack(anchor="w")
        self.root.bind("<space>", self.space_key)
        self.root.after(40, self.tick)

    def output_path(self):
        return self.output_dir / f"{Path(self.video_id).stem}_verified.csv"

    def open_video(self):
        name = self.video_var.get()
        if name not in self.video_paths:
            messagebox.showerror("Missing video", f"Video is not in the indexed dataset: {name}")
            return
        path = self.video_paths[name]
        csv_path = self.resolve_feature_path(name)
        if csv_path is None or not csv_path.is_file():
            messagebox.showerror(
                "Missing features",
                f"Feature CSV not found for {name}.\\nExpected under:\\n{self.feature_root}"
            )
            return
        try:
            times, values, _ = load_features(csv_path)
        except Exception as exc:
            messagebox.showerror("Feature CSV error", str(exc))
            return
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            messagebox.showerror("Video error", f"Cannot open {path}")
            return

        self.playing = False
        if self.cap is not None:
            self.cap.release()
        self.cap = cap
        self.video_id = name
        self.fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.duration = max(0, (self.frame_count - 1) / self.fps)
        self.times, self.values = times, values
        self.annotations = []

        for row in csv_rows(self.output_path()):
            try:
                row["labels"] = normalize_labels(row["labels"])
                if number(row["start_sec"]) is None or number(row["end_sec"]) is None:
                    continue
                self.annotations.append(row)
            except (KeyError, ValueError):
                continue

        self.annotations.sort(key=lambda row: float(row["start_sec"]))
        self.position = 0.0
        self.seek_scale.configure(to=self.duration)
        self.clear_editor()
        self.refresh_saved()
        self.show_frame()
        self.draw_signals()

        meta = self.video_meta.get(name, {})
        source_class = meta.get("source_class", "DATASET")
        progress_status = self.progress_rows.get(name, {}).get("status", "NOT REVIEWED")
        self.status_var.set(
            f"{source_class} | {name} | {len(self.annotations)} saved intervals | {progress_status}"
        )
        self.refresh_video_list()

    def refresh_saved(self):
        self.saved_tree.delete(*self.saved_tree.get_children())
        for i, r in enumerate(self.annotations):
            self.saved_tree.insert("", "end", iid=str(i), values=(r["start_sec"], r["end_sec"], r["labels"]))

    def edit_saved(self, _=None):
        selected = self.saved_tree.selection()
        if not selected:
            return
        i = int(selected[0])
        row = self.annotations[i]
        self.selected_annotation = row
        self.start_var.set(row["start_sec"])
        self.end_var.set(row["end_sec"])
        self.annotator_var.set(row.get("annotator", "researcher"))
        self.notes_var.set(row.get("notes", ""))
        for name, var in self.label_vars.items():
            var.set(name in row["labels"].split("|"))
        self.seek(max(0, float(row["start_sec"]) - 0.5))

    def save_current(self):
        try:
            start = float(self.start_var.get())
            end = float(self.end_var.get())
            if not math.isfinite(start) or not math.isfinite(end) or not (0 <= start < end <= self.duration + 1 / self.fps):
                raise ValueError(f"Use 0 ≤ start < end ≤ {self.duration:.2f}s")
            labs = normalize_labels("|".join(name for name, var in self.label_vars.items() if var.get()))
            annotator = self.annotator_var.get().strip()
            if not annotator:
                raise ValueError("Enter an annotator identifier")
            meta = self.video_meta.get(self.video_id, {})
            row = dict(video_id=self.video_id, start_sec=f"{start:.2f}", end_sec=f"{end:.2f}",
                       labels=labs, annotator=annotator, notes=self.notes_var.get().strip(),
                       annotation_source="HUMAN_VIDEO_REVIEW", review_status="VERIFIED_BY_ANNOTATOR",
                       source_class=meta.get("source_class", ""),
                       video_relpath=meta.get("relative_path", ""))
            updated = [x for x in self.annotations if x is not self.selected_annotation]
            updated.append(row)
            updated.sort(key=lambda x: float(x["start_sec"]))
            save_annotations(self.output_path(), updated)
        except (ValueError, OSError) as exc:
            messagebox.showerror("Cannot save", str(exc)); return
        self.annotations = updated
        self.clear_editor()
        self.refresh_saved()
        self.draw_signals()
        self.status_var.set(f"Saved {len(updated)} manual annotations → {self.output_path().name}")

    def delete_selected(self):
        if self.selected_annotation is None:
            messagebox.showinfo("Select an annotation", "Double-click a verified annotation first.")
            return
        if not messagebox.askyesno("Delete", "Delete this verified annotation?"):
            return
        remaining = [a for a in self.annotations if a is not self.selected_annotation]
        try:
            save_annotations(self.output_path(), remaining)
        except OSError as exc:
            messagebox.showerror("Cannot delete", str(exc)); return
        self.annotations = remaining
        self.clear_editor(); self.refresh_saved(); self.draw_signals()

    def clear_editor(self):
        self.selected_annotation = None
        self.start_var.set("")
        self.end_var.set("")
        self.notes_var.set("")
        for var in self.label_vars.values():
            var.set(False)

    def mark_start(self):
        self.start_var.set(f"{self.position:.2f}")

    def mark_end(self):
        self.end_var.set(f"{self.position:.2f}")

    def _set_scrubbing(self, value):
        self.scrubbing = value
        if value:
            self.playing = False

    def _on_scrub_motion(self, _):
        if self.scrubbing:
            self.position = float(self.seek_scale.get())
            self.time_var.set(f"{self.format_time(self.position)} / {self.format_time(self.duration)}")

    def _on_scrub_release(self, _):
        self.scrubbing = False
        self.seek(float(self.seek_scale.get()))

    def seek(self, t):
        if self.cap is None: return
        self.position = max(0.0, min(self.duration, t))
        self.show_frame()
        self.draw_signals()

    def toggle_play(self):
        if self.cap is not None:
            self.playing = not self.playing

    def space_key(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Combobox)):
            return
        self.toggle_play()
        return "break"

    @staticmethod
    def format_time(sec):
        return f"{int(sec)//60:02d}:{int(sec)%60:02d}.{int((sec%1)*100):02d}"

    def tick(self):
        if self.playing and self.cap is not None and not self.scrubbing:
            if self.position >= self.duration:
                self.playing = False
            else:
                self.position = min(self.duration, self.position + 0.04)
                self.show_frame()
                self.draw_signals()
        self.root.after(40, self.tick)

    def show_frame(self):
        if self.cap is None: return
        index = min(self.frame_count - 1, max(0, round(self.position * self.fps)))
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, frame = self.cap.read()
        if not ok: return
        cw = max(300, self.video_canvas.winfo_width())
        ch = max(200, self.video_canvas.winfo_height())
        h, w = frame.shape[:2]
        scale = min(cw / w, ch / h)
        target = (max(1, round(w * scale)), max(1, round(h * scale)))
        frame = cv2.resize(frame, target, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        # OpenCV PNG encoder expects BGR; converting to RGB here would swap red and blue.
        ok, png = cv2.imencode(".png", frame)
        if not ok: return
        self.frame_image = tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode("ascii"))
        self.video_canvas.delete("all")
        self.video_canvas.create_image(cw // 2, ch // 2, image=self.frame_image)
        if not self.scrubbing:
            self.seek_scale.set(self.position)
        self.time_var.set(f"{self.format_time(self.position)} / {self.format_time(self.duration)}")

    def draw_signals(self):
        if not self.times: return
        c = self.signal_canvas
        c.delete("all")
        w = max(260, c.winfo_width()); h = max(200, c.winfo_height())
        x0, x1 = 83, w - 16
        half = float(self.plot_window.get()) / 2
        lo, hi = max(0, self.position - half), min(self.duration, self.position + half)
        if hi - lo < 0.1: hi = lo + 0.1
        start_idx = max(0, bisect_left(self.times, lo) - 1)
        end_idx = min(len(self.times), bisect_left(self.times, hi) + 1)
        def xloc(t): return x0 + (x1 - x0) * (t - lo) / (hi - lo)
        band_h = (h - 28) / len(FEATURES)
        for j, (key, label, color) in enumerate(FEATURES):
            y0, y1 = 12 + j * band_h, 12 + (j + 1) * band_h - 13
            c.create_rectangle(x0, y0, x1, y1, fill="#f8fafc", outline="#e2e8f0")
            samples = self.values.get(key, [])[start_idx:end_idx]
            finite = [v for v in samples if v is not None]
            c.create_text(7, y0 + 9, anchor="w", text=label, fill=color, font=("Segoe UI", 9, "bold"))
            if not finite:
                c.create_text(x0 + 5, y0 + 8, anchor="nw", text="No valid signal", fill="#94a3b8")
                continue
            bottom, top = min(finite), max(finite)
            margin = max(0.02 if key in ("ear", "mar") else 2, (top - bottom) * .13)
            bottom -= margin; top += margin
            c.create_text(x0 - 4, y0, anchor="ne", text=f"{top:.2f}", fill="#64748b", font=("Segoe UI", 8))
            c.create_text(x0 - 4, y1, anchor="se", text=f"{bottom:.2f}", fill="#64748b", font=("Segoe UI", 8))
            for row in self.annotations:
                a, b = float(row["start_sec"]), float(row["end_sec"])
                if a <= hi and b >= lo:
                    c.create_rectangle(max(x0, xloc(max(lo,a))), y0,
                                       min(x1, xloc(min(hi,b))), y1,
                                       fill="#dcfce7", outline="")
            stride = max(1, (end_idx - start_idx) // 900)
            segment = []
            for i in range(start_idx, end_idx, stride):
                v = self.values[key][i]
                if v is None:
                    if len(segment) >= 4: c.create_line(*segment, fill=color, width=1.6)
                    segment = []
                    continue
                segment.extend((xloc(self.times[i]), y1 - (y1 - y0) * (v - bottom) / (top - bottom)))
            if len(segment) >= 4: c.create_line(*segment, fill=color, width=1.6)
            c.create_line(xloc(self.position), y0, xloc(self.position), y1, fill="#dc2626", width=2)
        c.create_text(x0, h - 5, text=f"{lo:.1f}s", anchor="sw", fill="#475569")
        c.create_text(x1, h - 5, text=f"{hi:.1f}s", anchor="se", fill="#475569")

    def _plot_seek(self, event):
        w = max(260, self.signal_canvas.winfo_width())
        half = float(self.plot_window.get()) / 2
        lo, hi = max(0, self.position - half), min(self.duration, self.position + half)
        t = lo + max(0, min(1, (event.x - 83) / max(1, w - 99))) * (hi - lo)
        self.playing = False
        self.seek(t)

    def close(self):
        self.playing = False
        if self.cap is not None: self.cap.release()
        self.root.destroy()


def self_test(project_root):
    video_roots = [
        project_root / "data" / "raw" / "nitymed_full",
        project_root / "data" / "raw" / "nitymed",
    ]
    feature_root = project_root / "data" / "processed" / "features" / "nitymed_full"
    legacy_feature_dir = project_root / "data" / "features" / "nitymed_v2"
    report_path = project_root / "data" / "labels" / "nitymed" / "candidates_v2" / "candidate_report.json"

    report = {}
    if report_path.is_file():
        report = json.loads(report_path.read_text(encoding="utf-8"))

    videos = []
    video_meta = {}
    for video_root in video_roots:
        if not video_root.exists():
            continue
        for path in video_root.rglob("*.mp4"):
            if path.name not in video_meta or "nitymed_full" in str(video_root).lower():
                try:
                    rel = path.relative_to(video_root)
                except ValueError:
                    rel = Path(path.name)
                video_meta[path.name] = (path, video_root, rel)

    videos = sorted(video_meta.values(), key=lambda item: item[0].name)
    assert videos, "No MP4 videos found under data/raw/nitymed_full or data/raw/nitymed"

    def resolve_feature(video_id, video_path, video_root, relative):
        if "nitymed_full" in str(video_root).lower():
            mirrored = feature_root / relative.with_suffix(".csv")
            if mirrored.is_file():
                return mirrored
        for item in report.get("video_reports", []):
            if item.get("video_id") == video_id:
                raw = str(item.get("feature_csv", "")).strip()
                if raw:
                    parts = list(PureWindowsPath(raw).parts)
                    lowered = [part.lower() for part in parts]
                    if "nitymed_full" in lowered:
                        candidate = feature_root.joinpath(*parts[lowered.index("nitymed_full") + 1:])
                        if candidate.is_file():
                            return candidate
        matches = list(feature_root.rglob(f"{Path(video_id).stem}.csv")) if feature_root.exists() else []
        if matches:
            return matches[0]
        legacy = legacy_feature_dir / f"{Path(video_id).stem}.csv"
        return legacy if legacy.is_file() else None

    checked = 0
    missing_features = []
    failures = []
    class_counts = {}
    for video_id, (video_path, video_root, relative) in (
        (p[0].name, p) for p in videos
    ):
        class_name = relative.parts[0].upper() if len(relative.parts) > 1 else "LEGACY"
        class_counts[class_name] = class_counts.get(class_name, 0) + 1
        feature_path = resolve_feature(video_id, video_path, video_root, relative)
        if feature_path is None:
            missing_features.append(video_id)
            continue
        try:
            times, values, rows = load_features(feature_path)
            cap = cv2.VideoCapture(str(video_path))
            if not cap.isOpened():
                raise RuntimeError("OpenCV cannot open video")
            ok, frame = cap.read()
            cap.release()
            if not ok or frame is None:
                raise RuntimeError("Cannot read first video frame")
            if not rows or len(times) != len(values["ear"]):
                raise RuntimeError("Feature rows/timestamps invalid")
            checked += 1
            if checked <= 5:
                print(f"PASS {video_id}: {len(rows)} feature rows, {frame.shape[1]}x{frame.shape[0]}")
        except Exception as exc:
            failures.append((video_id, str(exc)))

    print(f"Videos discovered: {len(videos)}")
    print(f"Feature CSVs validated: {checked}")
    print("Folder classes:", class_counts)
    if missing_features:
        print(f"Missing feature CSVs: {len(missing_features)}")
        print("First missing:", ", ".join(missing_features[:12]))
    if failures:
        print(f"Video/feature errors: {len(failures)}")
        for video_id, error in failures[:12]:
            print(f"  {video_id}: {error}")

    sample = [dict(video_id=videos[0][0].name, start_sec="1.00", end_sec="2.00",
                   labels=normalize_labels("MICROSLEEP"), annotator="test",
                   notes="", annotation_source="HUMAN_VIDEO_REVIEW", review_status="VERIFIED_BY_ANNOTATOR",
                   source_class="MICROSLEEP", video_relpath="microsleep/female/HDTV720/sample.mp4")]
    with tempfile.TemporaryDirectory() as td:
        output = Path(td) / "test.csv"
        save_annotations(output, sample)
        assert csv_rows(output)[0]["labels"] == "MICROSLEEP"
    print("PASS: manual annotation CSV round-trip")
    if missing_features or failures:
        raise RuntimeError("Dataset self-test found missing features or unreadable files.")
    print("Self-test passed. GUI rendering still requires testing on your Windows machine.")



def main():
    parser = argparse.ArgumentParser(description="Video annotation tool for NITYMED / FCAJ")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--video", help="Initial video filename")
    parser.add_argument("--self-test", action="store_true", help="Check data, codecs, CSV without GUI")
    args = parser.parse_args()
    if args.self_test:
        self_test(args.project_root); return
    root = tk.Tk()
    AnnotationTool(root, args.project_root, args.video)
    root.mainloop()


if __name__ == "__main__":
    main()
