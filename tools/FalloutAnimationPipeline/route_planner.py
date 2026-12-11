"""Visual train route planner.

Draw a route, choose cars and trains, mark stations, level crossings, signals, speed zones and a
depot siding, then press the one big button at the bottom. Run:  python route_planner.py [PLAN]

The window only talks to two modules, through their documented functions (route-plan contract v1 + v2):
  route_plan   (new_plan, load, save, polyline, length, nearest, point_at, insert_index, rescale_marks,
                to_project, summary; v2: templates, from_template, import_project, signal_positions,
                auto_stations, suggest_fix, grades, depot_polyline, scan_blend, placement_conflicts,
                free_center)
  train_setup  (setup, playtest, uninstall, SetupError; v2: status, setup(..., playtest=True))
Every v2 function is optional: when the model lacks one, the matching control is disabled and its
tooltip says why. Both modules can be injected (Planner(root, model=..., setup=...)) for tests.
Window settings (size, last folder, recent files) live in <pipeline>/cache/route_planner_settings.json.
"""
from __future__ import annotations

import bisect
import copy
import inspect
import json
import math
import os
import queue
import re
import sys
import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

ROOT = Path(__file__).resolve().parent
TITLE = "Train Route Planner"
SNAP_M = 8.0            # clicks further than this from the track are rejected
HANDLE_PX = 9           # pick radius for control points, in screen pixels
MARK_PX = 13            # pick radius for stations / crossings / signals
UNDO_LIMIT = 200
DEFAULT_CAR_M = 12.0    # used for drawing only, when the summary has no consist length yet
GRID_SNAP_M = 5.0       # grid snapping step
HEIGHT_STEP_M = 0.5     # Alt+wheel / +/- height step
FIX_ALL_LIMIT = 25      # Fix all never applies more fixes than this
RECENT_LIMIT = 8
SETTINGS_PATH = ROOT / "cache" / "route_planner_settings.json"
GEOMETRY_KEYS = {"points", "closed", "corner_radius_m"}
MARK_KINDS = ("station", "crossing", "signal")
DOOR_SIDES = ("left", "right", "both", "none")
DEFAULT_SCHEDULE = {"first_departure": "06:00", "every_minutes": 60, "last_departure": "23:00"}
NEEDS_NEWER = "Not available: this needs the newer route_plan.py (it has no %s yet)."

TOOLS = [
    # key, label, shortcut, status-bar hint, model function it needs (None = always available)
    ("select", "Select", "v", "Select: click a point or mark to edit it; drag points to reshape and marks to slide them along the track. "
                              "Delete removes it, right-click shows more.", None),
    ("add", "Add point", "a", "Add point: click to add a track point. Near the track it is inserted into that stretch; "
                              "on a shuttle line away from the track it extends the end.", None),
    ("delete", "Delete", "x", "Delete: click a track point, station, crossing, signal, speed zone or depot point to remove it.", None),
    ("station", "Station", "t", "Station: click on the track to place a station (within %g m)." % SNAP_M, None),
    ("crossing", "Crossing", "c", "Crossing: click on the track where a road crosses it (within %g m)." % SNAP_M, None),
    ("signal", "Signal", "g", "Signal: click on the track to place a signal by hand (switches signals to manual).", None),
    ("zone", "Speed zone", "s", "Speed zone: click on the track where the slow stretch starts, then where it ends. "
                                "Set its speed under Selected item.", "grades"),
    ("depot", "Depot", "d", "Depot: click beside a station to start a siding, then keep clicking to add its corners (loops only).",
     "depot_polyline"),
]
TOOL_HINTS = {key: hint for key, _label, _short, hint, _need in TOOLS}
TOOL_TIPS = {
    "select": "Pick and move points and marks (V)",
    "add": "Add a corner to the track (A)",
    "delete": "Click something to remove it (X)",
    "station": "Place a station on the track (T)",
    "crossing": "Place a road crossing with barriers (C)",
    "signal": "Place a signal by hand (G)",
    "zone": "Mark a slow stretch: click its start, then its end (S)",
    "depot": "Draw a siding where trains park, starting near a station (D)",
}

STEPS = [
    (1, "Shape", "Drag the square handles to shape the line; Add point (A) adds corners. Loop or shuttle is under Line."),
    (2, "Train", "Choose cars and trains, and the .blend file the train comes from. Scan .blend fills in its parts."),
    (3, "Stations", "Click on the track with the Station tool (T), or press Auto-place stations."),
    (4, "Crossings", "Optional: click where a road crosses the track with the Crossing tool (C)."),
    (5, "Check", "Read the Summary. Click a problem to find it on the plan, or press its Fix button."),
    (6, "Set up", "Press the big button at the bottom: it saves, builds, and next time installs and starts a game test."),
]
STEP_HINTS = {number: hint for number, _name, hint in STEPS}

SHORTCUTS = [
    ("V", "Select / move"), ("A", "Add track point"), ("X", "Delete tool"), ("T", "Station tool"),
    ("C", "Crossing tool"), ("G", "Signal tool"), ("S", "Speed zone tool"), ("D", "Depot tool"),
    ("Delete / Backspace", "Remove the selected item"), ("Escape", "Clear the selection, back to Select"),
    ("Ctrl+Z / Ctrl+Y", "Undo / redo"), ("Ctrl+N / Ctrl+O / Ctrl+S", "New / open / save"),
    ("Ctrl+Shift+S", "Save as"), ("F", "Fit the whole line in view"),
    ("Mouse wheel", "Zoom"), ("Middle-drag or Space+drag", "Pan"),
    ("Alt+wheel, + / -", "Raise / lower the selected point by 0.5 m"),
    ("Shift while dragging", "Keep the point at 45-degree steps from its neighbour"),
    ("Right-click", "Menu for the item under the mouse"), ("F1", "This list"),
]

PRIMARY_LABELS = {"setup": "Set everything up", "install_test": "Install and test in game", "playtest": "Test in game again"}
PRIMARY_TIPS = {
    "setup": "Save the plan, build the train and track in Blender, check it and get the plugin ready.",
    "install_test": "Build again if needed, install the plugin into the game and start a test session.",
    "playtest": "Start Fallout 4 with only this line's plugin and watch the trains.",
}


# ---------------------------------------------------------------------------
# Pure helpers (no display needed; unit tested)
# ---------------------------------------------------------------------------

def clamp(value, low, high):
    return max(low, min(high, value))


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class View:
    """Maps world metres (x east, y north) to canvas pixels (y down). scale = pixels per metre."""

    MIN_SCALE = 0.05
    MAX_SCALE = 200.0

    def __init__(self, scale=3.0, ox=0.0, oy=0.0):
        self.scale = float(scale)
        self.ox = float(ox)   # canvas x of world x=0
        self.oy = float(oy)   # canvas y of world y=0

    def to_canvas(self, x, y):
        return self.ox + x * self.scale, self.oy - y * self.scale

    def to_world(self, cx, cy):
        return (cx - self.ox) / self.scale, (self.oy - cy) / self.scale

    def zoom_at(self, cx, cy, factor):
        """Zoom by factor keeping the world point under (cx, cy) fixed on screen."""
        wx, wy = self.to_world(cx, cy)
        self.scale = clamp(self.scale * factor, self.MIN_SCALE, self.MAX_SCALE)
        self.ox = cx - wx * self.scale
        self.oy = cy + wy * self.scale

    def pan(self, dx, dy):
        self.ox += dx
        self.oy += dy

    def fit(self, bounds, width, height, margin=40):
        """Centre the world rectangle (minx, miny, maxx, maxy) in a width x height canvas."""
        if not bounds:
            bounds = (-50.0, -50.0, 50.0, 50.0)
        minx, miny, maxx, maxy = bounds
        span_x = max(maxx - minx, 1.0)
        span_y = max(maxy - miny, 1.0)
        usable_w = max(width - 2 * margin, 20)
        usable_h = max(height - 2 * margin, 20)
        self.scale = clamp(min(usable_w / span_x, usable_h / span_y), self.MIN_SCALE, self.MAX_SCALE)
        cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
        self.ox = width / 2 - cx * self.scale
        self.oy = height / 2 + cy * self.scale

    def visible_world(self, width, height):
        x0, y1 = self.to_world(0, 0)
        x1, y0 = self.to_world(width, height)
        return x0, y0, x1, y1


def bounds_of(points):
    points = [p for p in points if p is not None]
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def nice_length(target):
    """Largest 1/2/5 x 10^k not above target (minimum 0.1)."""
    if target <= 0.1:
        return 0.1
    power = 10 ** math.floor(math.log10(target))
    for step in (5, 2, 1):
        if step * power <= target:
            return step * power
    return power


def grid_lines(view, width, height, step=10.0, major=50.0, min_px=6.0):
    """[(axis, value, is_major)]: axis 'x' = vertical line at world x, 'y' = horizontal line at world y.
    When zoomed far out the step grows (10, 50, 100, 500...) so lines never get denser than min_px."""
    while step * view.scale < min_px:
        step *= 5 if str(int(step))[0] == "1" else 2
        major = max(major, step * 5)
    x0, y0, x1, y1 = view.visible_world(width, height)
    lines = []
    for axis, low, high in (("x", x0, x1), ("y", y0, y1)):
        for k in range(math.floor(low / step), math.ceil(high / step) + 1):
            value = round(k * step, 6)
            is_major = abs(value / major - round(value / major)) < 1e-6
            lines.append((axis, value, is_major))
    return lines


def segment_distance(px, py, ax, ay, bx, by):
    """(distance from p to segment ab, parameter t in [0,1])."""
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else clamp(((px - ax) * dx + (py - ay) * dy) / length2, 0.0, 1.0)
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)), t


def polygon_distance(points, x, y, closed):
    """Distance from (x, y) to the control polygon (inf with fewer than two points)."""
    if len(points) < 2:
        return math.inf
    pairs = list(zip(points, points[1:]))
    if closed and len(points) > 2:
        pairs.append((points[-1], points[0]))
    return min(segment_distance(x, y, a[0], a[1], b[0], b[1])[0] for a, b in pairs)


def left_of(dx, dy):
    """Unit vector to the left of travel direction (dx, dy)."""
    length = math.hypot(dx, dy) or 1.0
    return -dy / length, dx / length


def yaw_direction(yaw):
    """Travel direction for a route yaw (CCW, travel = local +Y)."""
    return -math.sin(yaw), math.cos(yaw)


def sanitize_identifier(name):
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", name or "")
    if not cleaned:
        return "MyLine"
    if cleaned[0].isdigit():
        cleaned = "Line" + cleaned
    return cleaned


def parse_names(text):
    return [part.strip() for part in str(text).split(",") if part.strip()]


def parse_value(text, kind, low=None, high=None):
    """Convert entry text to a plan value; raises ValueError with a short reason."""
    text = str(text).strip()
    if kind == "str":
        return text
    if kind == "text":
        if not text:
            raise ValueError("cannot be empty")
        return text
    if kind == "names":
        return parse_names(text)
    if kind == "time":
        match = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
        if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
            raise ValueError("use HH:MM, for example 06:30")
        return "%02d:%02d" % (int(match.group(1)), int(match.group(2)))
    if kind in ("float", "int"):
        try:
            value = float(text.replace(",", "."))
        except ValueError:
            raise ValueError("not a number") from None
        if not math.isfinite(value):
            raise ValueError("not a number")
        if kind == "int":
            if value != int(value):
                raise ValueError("must be a whole number")
            value = int(value)
        if low is not None and value < low:
            raise ValueError("must be at least %g" % low)
        if high is not None and value > high:
            raise ValueError("must be at most %g" % high)
        return value
    raise ValueError("unknown field kind %r" % kind)


def format_value(value, kind="float"):
    if value is None:
        return ""
    if kind == "names":
        return ", ".join(str(v) for v in value) if isinstance(value, (list, tuple)) else str(value)
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        text = ("%.3f" % value).rstrip("0").rstrip(".")
        return "0" if text in ("-0", "") else text
    return str(value)


def get_path(data, path, default=None):
    current = data
    for key in path:
        try:
            current = current[key]
        except (KeyError, IndexError, TypeError):
            return default
    return default if current is None else current


def set_path(data, path, value):
    current = data
    for key, nxt in zip(path, path[1:]):
        if isinstance(current, list):
            while len(current) <= key:
                current.append(0.0)
            if not isinstance(current[key], (dict, list)):
                current[key] = [] if isinstance(nxt, int) else {}
        elif not isinstance(current.get(key), (dict, list)):
            current[key] = [] if isinstance(nxt, int) else {}
        current = current[key]
    last = path[-1]
    if isinstance(current, list):
        while len(current) <= last:
            current.append(0.0)
    current[last] = value


def summary_signal_positions(summary):
    """Signal distances if the summary lists them, else None (a plain count is not drawable)."""
    value = (summary or {}).get("signals")
    if not isinstance(value, (list, tuple)):
        return None
    positions = []
    for item in value:
        if is_number(item):
            positions.append(float(item))
        elif isinstance(item, dict) and is_number(item.get("at_m")):
            positions.append(float(item["at_m"]))
    return positions


def count_of(value):
    if isinstance(value, bool) or value is None:
        return "?"
    if isinstance(value, (list, tuple, dict)):
        return str(len(value))
    return str(value)


def format_duration(seconds):
    if not is_number(seconds):
        return "?"
    seconds = int(round(seconds))
    return "%d:%02d (%d s)" % (seconds // 60, seconds % 60, seconds)


def format_minutes(seconds):
    if not is_number(seconds):
        return "an unknown time"
    seconds = int(round(seconds))
    if seconds < 60:
        return "%d s" % seconds
    return "%d min %02d s" % (seconds // 60, seconds % 60)


def pick_path(paths, words, extensions=()):
    """From a {name: path} dict choose the path whose key or file name contains one of words,
    preferring the given extensions in order. None if nothing matches."""
    if not isinstance(paths, dict):
        return None
    candidates = []
    for key, value in paths.items():
        if not isinstance(value, (str, os.PathLike)):
            continue
        text = (str(key) + " " + Path(value).name).lower()
        if any(word in text for word in words):
            suffix = Path(value).suffix.lower()
            rank = extensions.index(suffix) if suffix in extensions else len(extensions)
            candidates.append((rank, str(value)))
    return min(candidates)[1] if candidates else None


def snap_point(x, y, step):
    """(x, y) rounded to the nearest multiple of step (unchanged when step is 0/None)."""
    if not step or step <= 0:
        return x, y
    return round(round(x / step) * step, 6), round(round(y / step) * step, 6)


def constrain_angle(ax, ay, x, y, step_deg=45.0):
    """(x, y) moved onto the nearest step_deg direction from the anchor (ax, ay), keeping the
    distance along that direction (Shift-drag)."""
    dx, dy = x - ax, y - ay
    if math.hypot(dx, dy) < 1e-9:
        return x, y
    step = math.radians(step_deg)
    angle = round(math.atan2(dy, dx) / step) * step
    along = dx * math.cos(angle) + dy * math.sin(angle)
    return ax + along * math.cos(angle), ay + along * math.sin(angle)


def guide_step(plan, summary, status=None):
    """The guided step (1 Shape, 2 Train, 3 Stations, 4 Crossings, 5 Check, 6 Set up) the plan is at.
    Crossings are optional, so step 4 is never chosen automatically."""
    plan = plan if isinstance(plan, dict) else {}
    summary = summary if isinstance(summary, dict) else {}
    points = plan.get("points") if isinstance(plan.get("points"), list) else []
    need = 3 if plan.get("closed", True) else 2
    length = summary.get("length_m")
    if len(points) < need or not is_number(length) or length <= 0:
        return 1
    train = plan.get("train") if isinstance(plan.get("train"), dict) else {}
    if not train.get("source") or not train.get("body"):
        return 2
    if not plan.get("stations"):
        return 3
    problems = summary.get("problems") or []
    if any(isinstance(p, dict) and p.get("severity") == "error" for p in problems):
        return 5
    return 6


def primary_action(status, dirty=False):
    """(action key, button label) for the one main button, from train_setup.status(...)."""
    status = status if isinstance(status, dict) else {}
    installed = bool(status.get("installed"))
    fresh = bool(status.get("built")) and not status.get("stale") and not dirty
    if installed and fresh:
        key = "playtest"
    elif installed or fresh:
        key = "install_test"
    else:
        key = "setup"
    return key, PRIMARY_LABELS[key]


def status_badges(status, dirty=False):
    """[(label, on)] for the Saved / Built / Staged / Installed badges."""
    status = status if isinstance(status, dict) else {}
    return [("Saved", bool(status.get("saved")) and not dirty), ("Built", bool(status.get("built"))),
            ("Staged", bool(status.get("staged"))), ("Installed", bool(status.get("installed")))]


WHERE_KINDS = {"points": "point", "stations": "station", "crossings": "crossing", "signals": "signal",
               "speed_zones": "zone", "depot.points": "depot", "depot": "depot"}


def parse_where(where):
    """A problem's `where` ("stations[1]", "train.source", ...) as ("select", (kind, index)),
    ("field", path tuple) or None."""
    if not isinstance(where, str) or not where.strip():
        return None
    where = where.strip()
    match = re.match(r"^([A-Za-z_.]+)\[(\d+)\]", where)
    if match and match.group(1) in WHERE_KINDS:
        return "select", (WHERE_KINDS[match.group(1)], int(match.group(2)))
    parts = [p for p in re.split(r"[.\[\]]+", where) if p]
    if not parts:
        return None
    return "field", tuple(int(p) if p.isdigit() else p for p in parts)


def grade_colour(grade_percent):
    """Track colour for a slope: None = flat (normal grey), green tints climbing, blue tints
    descending, red when steeper than 6 %."""
    if not is_number(grade_percent) or abs(grade_percent) < 0.3:
        return None
    if abs(grade_percent) >= 6.0:
        return "#d0021b"
    if grade_percent > 0:
        return "#5aa872" if grade_percent < 3.0 else "#23743f"
    return "#6f9bd6" if grade_percent > -3.0 else "#2c5c9c"


SLOPE_LEGEND = [("#3d3d3d", "Flat"), ("#5aa872", "Climbing"), ("#6f9bd6", "Going down"), ("#d0021b", "Steep (over 6 %)")]


def playtest_summary(report):
    """Plain-language lines for a playtest report (train_setup v2)."""
    if not isinstance(report, dict):
        return ["The game test finished, but no train report was found in the game log."]
    lines = ["The game ran for %s." % format_minutes(report.get("seconds"))]
    departures, arrivals = report.get("departures"), report.get("arrivals")
    if is_number(departures) and is_number(arrivals):
        lines.append("Trains left a station %d time%s and arrived %d time%s." % (
            departures, "" if departures == 1 else "s", arrivals, "" if arrivals == 1 else "s"))
        if departures == 0:
            lines.append("No train left a station: check that you were in the right cell and that the plugin loaded.")
    if is_number(report.get("parked")) and report.get("parked"):
        lines.append("%d train%s parked in the depot." % (report["parked"], "" if report["parked"] == 1 else "s"))
    errors = [str(e) for e in (report.get("errors") or [])]
    if errors:
        lines.append("%d problem%s reported by the train scripts:" % (len(errors), "" if len(errors) == 1 else "s"))
        lines += ["  - %s" % e for e in errors[:10]]
        if len(errors) > 10:
            lines.append("  ... and %d more (see the game log)." % (len(errors) - 10))
    else:
        lines.append("The train scripts reported no errors.")
    lines.append("The game crashed." if report.get("crashed") else "The game did not crash.")
    return lines


def conflicts_text(conflicts):
    if conflicts is None:
        return ""
    if not conflicts:
        return "Nothing else is placed here; this spot is free."
    lines = ["This spot overlaps:"]
    for item in conflicts[:6]:
        if isinstance(item, dict):
            lines.append("- %s: %s" % (item.get("plugin", "another plugin"), item.get("reason", "it is in the way")))
        else:
            lines.append("- %s" % item)
    lines.append("Press Find a free spot to move the line.")
    return "\n".join(lines)


def template_preview(model, template_id):
    """Polyline of a template's plan for the quick-start preview ([] when it cannot be drawn)."""
    try:
        plan = model.from_template(template_id)
        return [tuple(p[:2]) for p in model.polyline(plan, 2.0)]
    except Exception:
        return []


def quick_start_plan(model, choice):
    """The plan for a quick-start choice {"template", "name", "cars", "stations", "trains"}."""
    name = str(choice.get("name") or "MyLine").strip() or "MyLine"
    return model.from_template(choice["template"], name=name, cars=int(choice.get("cars", 2)),
                               stations=int(choice.get("stations", 2)), trains=int(choice.get("trains", 1)))


def help_document():
    """The tutorial beside the pipeline if there is one, else the pipeline README."""
    tutorial = ROOT.parent / "TUTORIALS.md"
    return tutorial if tutorial.is_file() else ROOT / "README.md"


class PathSampler:
    """Arc-length lookup over the drawn polyline, normalised to the model's route length so mark
    distances (at_m) land where the model puts them."""

    def __init__(self, polyline, length, closed):
        pts = [(float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0) for p in polyline]
        if closed and len(pts) > 2 and math.dist(pts[0][:2], pts[-1][:2]) > 1e-6:
            pts.append(pts[0])
        self.points = pts
        self.closed = closed
        self.cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.dist(a, b))
        drawn = self.cum[-1]
        self.length = float(length) if length and length > 0 else drawn
        self.factor = drawn / self.length if self.length > 0 else 1.0

    @property
    def valid(self):
        return len(self.points) >= 2 and self.cum[-1] > 0

    def pose(self, at_m):
        """(x, y, dx, dy): position and unit travel direction at arc distance at_m."""
        if self.closed and self.length > 0:
            at_m %= self.length
        else:
            at_m = clamp(at_m, 0.0, self.length)
        s = at_m * self.factor
        i = clamp(bisect.bisect_right(self.cum, s) - 1, 0, len(self.points) - 2)
        a, b = self.points[i], self.points[i + 1]
        seg = self.cum[i + 1] - self.cum[i]
        t = 0.0 if seg <= 0 else clamp((s - self.cum[i]) / seg, 0.0, 1.0)
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy) or 1.0
        return a[0] + t * dx, a[1] + t * dy, dx / length, dy / length

    def offset(self, at_m, side_m):
        """World point side_m to the left of the track (negative = right)."""
        x, y, dx, dy = self.pose(at_m)
        lx, ly = left_of(dx, dy)
        return x + lx * side_m, y + ly * side_m

    def band(self, start_m, end_m, inner_m, outer_m, steps=10):
        """Polygon of a strip beside the track between two distances (inner/outer: left offsets)."""
        inner, outer = [], []
        for k in range(steps + 1):
            d = start_m + (end_m - start_m) * k / steps
            inner.append(self.offset(d, inner_m))
            outer.append(self.offset(d, outer_m))
        return inner + outer[::-1]

    def path(self, start_m, end_m, step_m=2.0):
        """World points along the track between two distances."""
        count = max(2, int(abs(end_m - start_m) / max(step_m, 0.1)) + 1)
        return [self.pose(start_m + (end_m - start_m) * k / (count - 1))[:2] for k in range(count)]

    def nearest(self, x, y):
        """(at_m, distance_m) of the closest drawn track point (local, cheap enough for mouse motion)."""
        best_d, best_s = math.inf, 0.0
        for i in range(len(self.points) - 1):
            a, b = self.points[i], self.points[i + 1]
            d, t = segment_distance(x, y, a[0], a[1], b[0], b[1])
            if d < best_d:
                best_d, best_s = d, self.cum[i] + t * (self.cum[i + 1] - self.cum[i])
        return (best_s / self.factor if self.factor else best_s), best_d


# ---------------------------------------------------------------------------
# Window settings (a small JSON in the pipeline cache folder, never in the game folder)
# ---------------------------------------------------------------------------

class Settings:
    DEFAULTS = {"geometry": "1360x900", "zoomed": False, "last_folder": "", "recent": [], "snap": False, "slopes": True}

    def __init__(self, path=None):
        self.path = Path(path) if path else SETTINGS_PATH
        self.data = self.load()

    def load(self):
        data = copy.deepcopy(self.DEFAULTS)
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                for key, default in self.DEFAULTS.items():
                    if key in stored and isinstance(stored[key], type(default)):
                        data[key] = stored[key]
        except (OSError, ValueError):
            pass
        data["recent"] = [str(p) for p in data["recent"] if isinstance(p, str)][:RECENT_LIMIT]
        return data

    def save(self):
        try:
            if Path(self.path).resolve().is_relative_to(game_data_folder().resolve()):
                return False
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            os.replace(temp, self.path)
            return True
        except (OSError, ValueError):
            return False

    def get(self, key):
        return self.data.get(key, self.DEFAULTS.get(key))

    def set(self, key, value, save=True):
        self.data[key] = value
        if save:
            self.save()

    def add_recent(self, path):
        path = str(Path(path).resolve())
        recent = [p for p in self.data.get("recent", []) if os.path.normcase(p) != os.path.normcase(path)]
        self.data["recent"] = ([path] + recent)[:RECENT_LIMIT]
        self.data["last_folder"] = str(Path(path).parent)
        self.save()

    def remove_recent(self, path):
        self.data["recent"] = [p for p in self.data.get("recent", []) if os.path.normcase(p) != os.path.normcase(str(path))]
        self.save()


# ---------------------------------------------------------------------------
# Plan editing (no display; unit tested against a fake and the real model)
# ---------------------------------------------------------------------------

class EditRejected(Exception):
    """A user edit that cannot be applied; the message is shown in the status bar."""


class PlanEditor:
    """Holds the plan dict, applies edits through the route_plan contract, keeps undo/redo."""

    def __init__(self, model, plan=None):
        self.model = model
        self.plan = copy.deepcopy(plan) if plan is not None else model.new_plan()
        self.undo_stack = []
        self.redo_stack = []
        self.dirty = False
        self.version = 0

    def has(self, name):
        return callable(getattr(self.model, name, None))

    def need(self, name):
        if not self.has(name):
            raise EditRejected(NEEDS_NEWER % name)

    # -- history ----------------------------------------------------------
    def replace(self, plan):
        self.plan = copy.deepcopy(plan)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self.version += 1

    def record(self):
        self.undo_stack.append(copy.deepcopy(self.plan))
        del self.undo_stack[:-UNDO_LIMIT]
        self.redo_stack.clear()

    def changed(self):
        self.dirty = True
        self.version += 1

    def undo(self):
        if not self.undo_stack:
            return False
        self.redo_stack.append(copy.deepcopy(self.plan))
        self.plan = self.undo_stack.pop()
        self.changed()
        return True

    def redo(self):
        if not self.redo_stack:
            return False
        self.undo_stack.append(copy.deepcopy(self.plan))
        self.plan = self.redo_stack.pop()
        self.changed()
        return True

    def apply_plan(self, new_plan, record=True):
        """Replace the whole plan as one undoable step (fixes, auto-placed stations, scans)."""
        if not isinstance(new_plan, dict):
            raise EditRejected("That change did not produce a usable plan.")
        if new_plan == self.plan:
            return False
        if record:
            self.record()
        self.plan = copy.deepcopy(new_plan)
        self.changed()
        return True

    # -- queries ----------------------------------------------------------
    @property
    def closed(self):
        return bool(self.plan.get("closed"))

    def points(self):
        return self.plan.setdefault("points", [])

    def mark_list(self, kind, plan=None, create=False):
        plan = self.plan if plan is None else plan
        if kind == "station":
            return plan.setdefault("stations", [])
        if kind == "crossing":
            return plan.setdefault("crossings", [])
        if kind in ("signal", "zone"):
            key = "signals" if kind == "signal" else "speed_zones"
            if not isinstance(plan.get(key), list):
                if not create:
                    return []
                plan[key] = []
            return plan[key]
        raise ValueError(kind)

    def mark_at(self, kind, index, plan=None):
        item = self.mark_list(kind, plan)[index]
        if kind == "signal":
            return float(item)
        if kind == "zone":
            return float(item.get("from_m", 0.0))
        return float(item.get("at_m", 0.0))

    def marks(self, kind):
        return [self.mark_at(kind, i) for i in range(len(self.mark_list(kind)))]

    def zones(self):
        return [z for z in self.mark_list("zone") if isinstance(z, dict)]

    def depot(self):
        depot = self.plan.get("depot")
        return depot if isinstance(depot, dict) else None

    def depot_points(self):
        depot = self.depot()
        points = depot.get("points") if depot else None
        return points if isinstance(points, list) else []

    def snap(self, x, y):
        at_m, offset_m = self.model.nearest(self.plan, x, y)
        return float(at_m), float(offset_m)

    def summary(self):
        try:
            result = self.model.summary(self.plan)
            return result if isinstance(result, dict) else {}
        except Exception as error:  # summary is meant to be tolerant; never let it kill the window
            return {"problems": [{"severity": "error", "message": "Could not check the plan: %s" % error}]}

    def selection_valid(self, selection):
        if not selection:
            return False
        kind, index = selection
        if kind == "point":
            items = self.points()
        elif kind == "depot":
            items = self.depot_points()
        elif kind in MARK_KINDS or kind == "zone":
            items = self.mark_list(kind)
        else:
            return False
        return isinstance(index, int) and 0 <= index < len(items)

    # -- geometry ---------------------------------------------------------
    def geometry_edit(self, mutate, record=True):
        old = self.plan
        new = copy.deepcopy(old)
        mutate(new)
        if record:
            self.record()
        try:
            result = self.model.rescale_marks(copy.deepcopy(old), new)
            if isinstance(result, dict):
                new = result
        except Exception:
            pass  # invalid geometry mid-edit: marks keep their distances
        self.plan = new
        self.changed()

    def add_point(self, x, y, z=None):
        pts = self.points()
        if z is None:
            z = 0.0
            if pts:
                nearest = min(pts, key=lambda p: math.hypot(p[0] - x, p[1] - y))
                z = float(nearest[2]) if len(nearest) > 2 else 0.0
        point = [round(float(x), 2), round(float(y), 2), z]
        index = len(pts)
        if len(pts) >= 2 and (self.closed or polygon_distance(pts, x, y, self.closed) <= SNAP_M):
            try:
                index = int(clamp(int(self.model.insert_index(self.plan, x, y)), 0, len(pts)))
            except Exception:
                index = len(pts)
        self.geometry_edit(lambda plan: plan.setdefault("points", []).insert(index, point))
        return index

    def move_point(self, index, x, y, record=True):
        def mutate(plan):
            point = list(plan["points"][index])
            point[0], point[1] = round(float(x), 2), round(float(y), 2)
            plan["points"][index] = point
        self.geometry_edit(mutate, record)

    def delete_point(self, index):
        minimum = 3 if self.closed else 2
        if len(self.points()) <= minimum:
            raise EditRejected("A %s needs at least %d track points." % ("loop" if self.closed else "line", minimum))
        self.geometry_edit(lambda plan: plan["points"].pop(index))

    def split_segment(self, index):
        """Insert a point halfway between point index and the next one; returns the new index."""
        pts = self.points()
        count = len(pts)
        if not 0 <= index < count or count < 2:
            raise EditRejected("Pick a track point first.")
        if index == count - 1 and not self.closed:
            raise EditRejected("That is the end of the line; there is no stretch after it to split.")
        a, b = pts[index], pts[(index + 1) % count]
        za = float(a[2]) if len(a) > 2 else 0.0
        zb = float(b[2]) if len(b) > 2 else 0.0
        middle = [round((a[0] + b[0]) / 2, 2), round((a[1] + b[1]) / 2, 2), round((za + zb) / 2, 2)]
        self.geometry_edit(lambda plan: plan["points"].insert(index + 1, middle))
        return index + 1

    def change_height(self, index, delta):
        """Raise (or lower, negative delta) a point; returns the new height."""
        pts = self.points()
        if not 0 <= index < len(pts):
            raise EditRejected("Pick a track point first.")
        z = float(pts[index][2]) if len(pts[index]) > 2 and is_number(pts[index][2]) else 0.0
        new = round(clamp(z + delta, -500.0, 500.0), 2)
        self.set_value(("points", index, 2), new)
        return new

    def set_closed(self, closed):
        closed = bool(closed)
        if closed == self.closed:
            return False
        if closed and len(self.points()) < 3:
            raise EditRejected("A loop needs at least 3 track points.")

        def mutate(plan):
            plan["closed"] = closed
            if not closed:
                set_path(plan, ("train", "trains"), 1)  # shuttles run a single train
        self.geometry_edit(mutate)
        return True

    # -- marks ------------------------------------------------------------
    def add_mark(self, kind, x, y):
        at_m, offset_m = self.snap(x, y)
        if offset_m > SNAP_M:
            raise EditRejected("Click within %g m of the track (that click was %.0f m away)." % (SNAP_M, offset_m))
        self.record()
        items = self.mark_list(kind, create=True)
        at_m = round(at_m, 2)
        if kind == "station":
            names = {s.get("name") for s in items}
            number = len(items) + 1
            while "Station %d" % number in names:
                number += 1
            items.append({"at_m": at_m, "name": "Station %d" % number, "doors": "left", "dwell_s": 20})
        elif kind == "crossing":
            items.append({"at_m": at_m, "warning_s": 15, "road_width_m": 6})
        else:
            items.append(at_m)
        new_index = len(items) - 1
        order = sorted(range(len(items)), key=lambda k: self.mark_at(kind, k))
        items[:] = [items[k] for k in order]
        self.changed()
        return order.index(new_index)

    def slide_mark(self, kind, index, x, y, record=True):
        at_m, _offset = self.snap(x, y)
        at_m = round(at_m, 2)
        if abs(self.mark_at(kind, index) - at_m) < 1e-9:
            return False
        if record:
            self.record()
        items = self.mark_list(kind)
        if kind == "signal":
            items[index] = at_m
        else:
            items[index]["at_m"] = at_m
        self.changed()
        return True

    def delete_mark(self, kind, index):
        items = self.mark_list(kind)
        if not 0 <= index < len(items):
            return False
        self.record()
        items = self.mark_list(kind)
        items.pop(index)
        self.changed()
        return True

    def delete(self, selection):
        kind, index = selection
        if kind == "point":
            self.delete_point(index)
        elif kind == "depot":
            self.delete_depot_point(index)
        else:
            self.delete_mark(kind, index)

    # -- speed zones ----------------------------------------------------------
    def add_zone(self, start_m, end_m, speed=None):
        low, high = sorted((round(float(start_m), 2), round(float(end_m), 2)))
        if high - low < 1.0:
            raise EditRejected("Click a second spot further along the track to end the speed zone.")
        if speed is None:
            cruise = self.plan.get("speed_m_s")
            speed = round(max(2.0, float(cruise) / 2), 1) if is_number(cruise) else 6.0
        self.record()
        zones = self.mark_list("zone", create=True)
        zones.append({"from_m": low, "to_m": high, "speed_m_s": speed})
        new = zones[-1]
        zones.sort(key=lambda z: float(z.get("from_m", 0.0)) if isinstance(z, dict) else 0.0)
        self.changed()
        return zones.index(new)

    # -- depot ------------------------------------------------------------
    def nearest_station(self, x, y):
        best = None
        for i, station in enumerate(self.mark_list("station")):
            try:
                sx, sy = self.model.point_at(self.plan, float(station.get("at_m", 0.0)))[:2]
            except Exception:
                continue
            d = math.hypot(sx - x, sy - y)
            if best is None or d < best[0]:
                best = (d, i)
        return None if best is None else best[1]

    def add_depot_point(self, x, y):
        """Add a corner to the depot siding (starting one beside the nearest station); returns its index."""
        if not self.closed:
            raise EditRejected("A depot siding can only branch off a loop. Switch the route to Loop first.")
        depot = self.depot()
        station = None
        if depot is None:
            station = self.nearest_station(x, y)
            if station is None:
                raise EditRejected("Place a station first: the depot siding starts beside a station.")
        self.record()
        if depot is None:
            self.plan["depot"] = depot = {"points": [], "from_station": station}
        if not isinstance(depot.get("points"), list):
            depot["points"] = []
        depot["points"].append([round(float(x), 2), round(float(y), 2), 0.0])
        self.changed()
        return len(depot["points"]) - 1

    def move_depot_point(self, index, x, y, record=True):
        points = self.depot_points()
        if not 0 <= index < len(points):
            return False
        if record:
            self.record()
        point = list(self.depot_points()[index])
        point[0], point[1] = round(float(x), 2), round(float(y), 2)
        self.depot_points()[index] = point
        self.changed()
        return True

    def delete_depot_point(self, index):
        if not 0 <= index < len(self.depot_points()):
            return False
        self.record()
        self.depot_points().pop(index)
        if not self.depot_points():
            self.plan["depot"] = None
        self.changed()
        return True

    def remove_depot(self):
        if self.plan.get("depot") is None:
            return False
        return self.set_value(("depot",), None)

    # -- model helpers (contract v2) --------------------------------------------
    def auto_stations(self, count):
        self.need("auto_stations")
        try:
            plan = self.model.auto_stations(copy.deepcopy(self.plan), int(count))
        except ValueError as error:
            raise EditRejected(str(error)) from None
        self.apply_plan(plan)
        return len(plan.get("stations") or [])

    def fix_for(self, problem, plan=None):
        """(label, new_plan) when the model can repair this problem, else None."""
        if not self.has("suggest_fix") or not isinstance(problem, dict):
            return None
        try:
            fix = self.model.suggest_fix(copy.deepcopy(self.plan if plan is None else plan), problem)
        except Exception:
            return None
        if isinstance(fix, (tuple, list)) and len(fix) == 2 and isinstance(fix[1], dict):
            return str(fix[0]), fix[1]
        return None

    def apply_fix(self, problem):
        fix = self.fix_for(problem)
        if not fix:
            raise EditRejected("There is no automatic fix for this problem; change the plan by hand.")
        if not self.apply_plan(fix[1]):
            raise EditRejected("The suggested fix did not change anything.")
        return fix[0]

    def fix_all(self, limit=FIX_ALL_LIMIT):
        """Apply fixes until none remain (at most `limit`), as one undoable step; returns the labels."""
        applied = []
        recorded = False
        for _ in range(max(0, int(limit))):
            progress = False
            for problem in self.summary().get("problems") or []:
                fix = self.fix_for(problem)
                if not fix or fix[1] == self.plan:
                    continue
                if not recorded:
                    self.record()
                    recorded = True
                self.plan = copy.deepcopy(fix[1])
                applied.append(fix[0])
                progress = True
                break
            if not progress:
                break
        if applied:
            self.changed()
        return applied

    def apply_scan(self, result, roles=None, car_length=None):
        """Fill in body/door/wheel names and car length from a scan_blend result (one undoable step)."""
        result = result if isinstance(result, dict) else {}
        roles = roles if isinstance(roles, dict) else (result.get("roles") or {})
        plan = copy.deepcopy(self.plan)
        train = plan.setdefault("train", {})
        for role in ("body", "doors", "wheels"):
            names = [str(n) for n in roles.get(role) or [] if str(n).strip()]
            train[role] = names
        length = car_length if car_length is not None else result.get("car_length_m")
        if is_number(length) and length > 0:
            train["car_length_m"] = round(float(length), 2)
        return self.apply_plan(plan)

    def free_spot(self):
        self.need("free_center")
        result = self.model.free_center(copy.deepcopy(self.plan))
        if not isinstance(result, dict):
            raise EditRejected("Could not look for a free spot.")
        center = result.get("center")
        moved = False
        if isinstance(center, (list, tuple)) and len(center) == 3 and all(is_number(v) for v in center):
            center = [float(v) for v in center]
            current = get_path(self.plan, ("placement", "center"))
            if result.get("moved") and center != current:
                moved = self.set_value(("placement", "center"), center)
        return moved, result

    # -- values -----------------------------------------------------------
    def set_value(self, path, value, record=True):
        path = tuple(path)
        if get_path(self.plan, path) == value:
            return False
        old_name = self.plan.get("name")

        def mutate(plan):
            set_path(plan, path, value)
            if path == ("name",):
                identifier = get_path(plan, ("placement", "identifier"))
                if not identifier or identifier == sanitize_identifier(old_name):
                    set_path(plan, ("placement", "identifier"), sanitize_identifier(value))

        if path[0] in GEOMETRY_KEYS:
            self.geometry_edit(mutate, record)
        else:
            if record:
                self.record()
            mutate(self.plan)
            self.changed()
        return True

    def set_cars(self, cars):
        return self.set_value(("train", "cars"), int(clamp(int(cars), 1, 12)))

    def set_trains(self, trains):
        if not self.closed:
            raise EditRejected("A shuttle line runs one train; switch to a loop for more.")
        return self.set_value(("train", "trains"), int(clamp(int(trains), 1, 8)))


# ---------------------------------------------------------------------------
# Small widgets and dialogs (replaceable in tests)
# ---------------------------------------------------------------------------

class Tooltip:
    """A short plain-language hint shown when the mouse rests on a widget."""

    def __init__(self, widget, text, delay=550):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tip = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        if self.text:
            try:
                self.job = self.widget.after(self.delay, self._show)
            except tk.TclError:
                self.job = None

    def _cancel(self):
        if self.job is not None:
            try:
                self.widget.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None

    def _show(self):
        self.job = None
        if self.tip is not None or not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
            self.tip = tk.Toplevel(self.widget)
            self.tip.wm_overrideredirect(True)
            self.tip.wm_geometry("+%d+%d" % (x, y))
            tk.Label(self.tip, text=self.text, background="#ffffe6", relief="solid", borderwidth=1, wraplength=340,
                     justify="left", font=("Segoe UI", 9), padx=5, pady=2).pack()
        except tk.TclError:
            self.tip = None

    def _hide(self, _event=None):
        self._cancel()
        if self.tip is not None:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


def _centre_on(top, root):
    try:
        top.update_idletasks()
        if root.winfo_viewable():
            x = root.winfo_rootx() + (root.winfo_width() - top.winfo_reqwidth()) // 2
            y = root.winfo_rooty() + (root.winfo_height() - top.winfo_reqheight()) // 3
        else:
            x = (top.winfo_screenwidth() - top.winfo_reqwidth()) // 2
            y = (top.winfo_screenheight() - top.winfo_reqheight()) // 3
        top.geometry("+%d+%d" % (max(0, x), max(0, y)))
    except tk.TclError:
        pass


class QuickStartDialog:
    """Pick a shape (model.templates) with a preview, cars, stations and trains; or open/import."""

    def __init__(self, root, model):
        self.result = None
        self.model = model
        self.previews = {}
        try:
            templates = list(model.templates())
        except Exception:
            templates = []
        self.templates = [t for t in templates if isinstance(t, dict) and t.get("id")]
        top = self.top = tk.Toplevel(root)
        top.title("Start a new line")
        top.transient(root)
        top.resizable(False, False)
        frame = ttk.Frame(top, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Pick a shape to start from", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(frame, text="You can reshape everything afterwards.", foreground="#555").grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.listbox = tk.Listbox(frame, height=9, width=24, exportselection=False, activestyle="none", font=("Segoe UI", 10))
        for template in self.templates:
            self.listbox.insert("end", template.get("name") or template["id"])
        self.listbox.grid(row=2, column=0, rowspan=2, sticky="ns", padx=(0, 10))
        self.preview = tk.Canvas(frame, width=240, height=150, background="#f5f4ef", highlightthickness=1, highlightbackground="#c9c6bb")
        self.preview.grid(row=2, column=1, sticky="n")
        self.description = ttk.Label(frame, wraplength=240, justify="left", foreground="#333")
        self.description.grid(row=3, column=1, sticky="nw", pady=(6, 0))

        options = ttk.Frame(frame)
        options.grid(row=2, column=2, rowspan=2, sticky="n", padx=(12, 0))
        self.name_var = tk.StringVar(value="MyLine")
        self.cars_var = tk.StringVar(value="2")
        self.stations_var = tk.StringVar(value="2")
        self.trains_var = tk.StringVar(value="1")
        ttk.Label(options, text="Line name").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(options, textvariable=self.name_var, width=16).grid(row=0, column=1, sticky="w", pady=2)
        rows = (("Cars per train", self.cars_var, 1, 12), ("Stations", self.stations_var, 1, 12), ("Trains", self.trains_var, 1, 8))
        self.spins = {}
        for row, (label, var, low, high) in enumerate(rows, start=1):
            ttk.Label(options, text=label).grid(row=row, column=0, sticky="w", pady=2)
            spin = ttk.Spinbox(options, from_=low, to=high, textvariable=var, width=5)
            spin.grid(row=row, column=1, sticky="w", pady=2)
            self.spins[label] = spin
        self.trains_note = ttk.Label(options, text="", foreground="#777", wraplength=150)
        self.trains_note.grid(row=4, column=0, columnspan=2, sticky="w")

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        start = ttk.Button(buttons, text="Start with this shape", command=self._start, default="active")
        start.pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self._cancel).pack(side="right", padx=6)
        ttk.Button(buttons, text="Open an existing plan...", command=lambda: self._finish({"action": "open"})).pack(side="left")
        if callable(getattr(model, "import_project", None)):
            ttk.Button(buttons, text="Import an existing project JSON...",
                       command=lambda: self._finish({"action": "import"})).pack(side="left", padx=6)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._show())
        self.listbox.bind("<Double-Button-1>", lambda e: self._start())
        top.bind("<Return>", lambda e: self._start())
        top.bind("<Escape>", lambda e: self._cancel())
        top.protocol("WM_DELETE_WINDOW", self._cancel)
        if self.templates:
            self.listbox.selection_set(0)
            self._show()
        _centre_on(top, root)
        try:
            top.grab_set()
        except tk.TclError:
            pass
        start.focus_set()
        top.wait_window()

    def _selected(self):
        chosen = self.listbox.curselection()
        return self.templates[chosen[0]] if chosen else None

    def _show(self):
        template = self._selected()
        canvas = self.preview
        canvas.delete("all")
        if template is None:
            return
        self.description.configure(text=template.get("description", ""))
        tid = template["id"]
        if tid not in self.previews:
            closed = True
            try:
                closed = bool(self.model.from_template(tid).get("closed", True))
            except Exception:
                pass
            self.previews[tid] = (template_preview(self.model, tid), closed)
        points, closed = self.previews[tid]
        state = "normal" if closed else "disabled"
        self.spins["Trains"].configure(state=state)
        self.trains_note.configure(text="" if closed else "A shuttle line runs one train.")
        if not closed:
            self.trains_var.set("1")
        if len(points) < 2:
            canvas.create_text(120, 75, text="(no preview)", fill="#888")
            return
        view = View()
        view.fit(bounds_of(points), 240, 150, margin=16)
        flat = []
        for x, y in points:
            flat.extend(view.to_canvas(x, y))
        canvas.create_line(*flat, fill="#3d3d3d", width=3, capstyle="round", joinstyle="round")
        sx, sy = view.to_canvas(*points[0])
        canvas.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill="#2f6db3", outline="")

    def _number(self, var, default, low, high):
        try:
            return int(clamp(int(float(var.get())), low, high))
        except ValueError:
            return default

    def _start(self):
        template = self._selected()
        if template is None:
            return
        self._finish({"action": "template", "template": template["id"], "name": self.name_var.get().strip() or "MyLine",
                      "cars": self._number(self.cars_var, 2, 1, 12), "stations": self._number(self.stations_var, 2, 1, 12),
                      "trains": self._number(self.trains_var, 1, 1, 8)})

    def _finish(self, result):
        self.result = result
        self.top.destroy()

    def _cancel(self):
        self.result = None
        self.top.destroy()


class MeshPickerDialog:
    """Tick which meshes found in the .blend are the body, the doors and the wheels."""

    ROLES = (("body", "Body"), ("doors", "Doors"), ("wheels", "Wheels"))

    def __init__(self, root, result):
        self.result = None
        meshes = [m for m in (result.get("meshes") or []) if isinstance(m, dict) and m.get("name")]
        roles = result.get("roles") or {}
        top = self.top = tk.Toplevel(root)
        top.title("Train parts found in the .blend")
        top.transient(root)
        frame = ttk.Frame(top, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Tick what each part is. Untick parts that are not part of the train.",
                  wraplength=460).pack(anchor="w", pady=(0, 6))
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True)
        canvas = tk.Canvas(holder, highlightthickness=0, height=min(360, 28 * (len(meshes) + 1)), width=470)
        bar = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        grid = ttk.Frame(canvas)
        canvas.create_window((0, 0), window=grid, anchor="nw")
        grid.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.pack(side="left", fill="both", expand=True)
        if len(meshes) > 12:
            bar.pack(side="right", fill="y")
        ttk.Label(grid, text="Part", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", padx=4)
        ttk.Label(grid, text="Size (m)", font=("Segoe UI", 9, "bold")).grid(row=0, column=1, sticky="w", padx=4)
        for column, (_role, label) in enumerate(self.ROLES, start=2):
            ttk.Label(grid, text=label, font=("Segoe UI", 9, "bold")).grid(row=0, column=column, padx=4)
        self.vars = []
        for row, mesh in enumerate(meshes, start=1):
            name = str(mesh["name"])
            size = mesh.get("size_m") or []
            size_text = " x ".join("%.1f" % v for v in size if is_number(v)) if isinstance(size, (list, tuple)) else ""
            ttk.Label(grid, text=name).grid(row=row, column=0, sticky="w", padx=4)
            ttk.Label(grid, text=size_text, foreground="#555").grid(row=row, column=1, sticky="w", padx=4)
            for column, (role, _label) in enumerate(self.ROLES, start=2):
                var = tk.BooleanVar(value=name in (roles.get(role) or []))
                ttk.Checkbutton(grid, variable=var).grid(row=row, column=column)
                self.vars.append((role, name, var))
        length_row = ttk.Frame(frame)
        length_row.pack(fill="x", pady=(8, 0))
        ttk.Label(length_row, text="Car length (m)").pack(side="left")
        length = result.get("car_length_m")
        self.length_var = tk.StringVar(value=format_value(float(length)) if is_number(length) else "")
        ttk.Entry(length_row, textvariable=self.length_var, width=8).pack(side="left", padx=6)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Use these parts", command=self._ok, default="active").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self._cancel).pack(side="right", padx=6)
        top.bind("<Escape>", lambda e: self._cancel())
        top.protocol("WM_DELETE_WINDOW", self._cancel)
        _centre_on(top, root)
        try:
            top.grab_set()
        except tk.TclError:
            pass
        top.wait_window()

    def _ok(self):
        roles = {role: [] for role, _label in self.ROLES}
        for role, name, var in self.vars:
            if var.get():
                roles[role].append(name)
        try:
            length = parse_value(self.length_var.get(), "float", 2, 60) if self.length_var.get().strip() else None
        except ValueError:
            length = None
        self.result = {"roles": roles, "car_length_m": length}
        self.top.destroy()

    def _cancel(self):
        self.result = None
        self.top.destroy()


class Dialogs:
    def __init__(self, root):
        self.root = root

    def error(self, title, message):
        messagebox.showerror(title, message, parent=self.root)

    def info(self, title, message):
        messagebox.showinfo(title, message, parent=self.root)

    def confirm(self, title, message):
        return messagebox.askyesno(title, message, parent=self.root)

    def ask_save_changes(self):
        return messagebox.askyesnocancel(TITLE, "Save changes to this route plan first?", parent=self.root)

    def ask_integer(self, title, prompt, initial=2, low=1, high=20):
        return simpledialog.askinteger(title, prompt, parent=self.root, initialvalue=initial, minvalue=low, maxvalue=high)

    def open_path(self, initial):
        return filedialog.askopenfilename(parent=self.root, title="Open route plan", initialdir=initial,
                                          filetypes=[("Route plans", "*.routeplan.json"), ("JSON", "*.json")])

    def project_path(self, initial):
        return filedialog.askopenfilename(parent=self.root, title="Import an object project", initialdir=initial,
                                          filetypes=[("Object projects", "*.json")])

    def save_path(self, initial, name):
        return filedialog.asksaveasfilename(parent=self.root, title="Save route plan", initialdir=initial,
                                            initialfile=name, defaultextension=".routeplan.json",
                                            filetypes=[("Route plans", "*.routeplan.json")])

    def blend_path(self, initial):
        return filedialog.askopenfilename(parent=self.root, title="Source Blender file", initialdir=initial,
                                          filetypes=[("Blender", "*.blend")])

    def plugin_path(self, initial):
        return filedialog.askopenfilename(parent=self.root, title="Source plugin (game Data folder)", initialdir=initial,
                                          filetypes=[("Plugins", "*.esp *.esm *.esl")])

    def quick_start(self, model):
        return QuickStartDialog(self.root, model).result

    def pick_meshes(self, result):
        return MeshPickerDialog(self.root, result).result

    def show_text(self, title, text):
        top = tk.Toplevel(self.root)
        top.title(title)
        top.transient(self.root)
        lines = text.splitlines() or [""]
        box = tk.Text(top, width=max(40, min(90, max(len(line) for line in lines) + 2)), height=min(30, len(lines) + 1),
                      font=("Consolas", 10), relief="flat", padx=10, pady=8, background="#fbfbf8")
        box.insert("1.0", text)
        box.configure(state="disabled")
        box.pack(fill="both", expand=True)
        ttk.Button(top, text="Close", command=top.destroy).pack(pady=6)
        top.bind("<Escape>", lambda e: top.destroy())
        _centre_on(top, self.root)


def game_data_folder():
    try:
        from pipeline import game_directory
        return game_directory() / "Data"
    except Exception:
        return ROOT.parents[1] / "Data"


def open_with_system(path):
    if hasattr(os, "startfile"):
        os.startfile(str(path))


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------

class Field:
    def __init__(self, path, kind, var, label, low=None, high=None, default=None):
        self.path = tuple(path)
        self.kind = kind
        self.var = var
        self.label = label
        self.low = low
        self.high = high
        self.default = default
        self.widgets = []


def _setup_takes_playtest(setup):
    try:
        return "playtest" in inspect.signature(setup.setup).parameters
    except (TypeError, ValueError, AttributeError):
        return False


class Planner:
    def __init__(self, root, model=None, setup=None, plan_path=None, dialogs=None, settings=None, quick_start=False):
        self.root = root
        if model is None:
            import route_plan as model
        self.model = model
        self._setup = setup
        self.dialogs = dialogs or Dialogs(root)
        if settings is None or isinstance(settings, (str, os.PathLike)):
            settings = Settings(settings)
        self.settings = settings
        self.editor = PlanEditor(model)
        self.plan_path = None
        self.view = View()
        self.events = queue.Queue()
        self.worker = None
        self.stop_event = None
        self.last_result = None
        self.summary_data = {}
        self.status_data = {}
        self.summary_job = None
        self.status_job = None
        self.step_job = None
        self.start_job = None
        self.poll_job = None
        self.poll_ticks = 0
        self.selection = None
        self.drag = None
        self.pan_anchor = None
        self.space_down = False
        self.sampler = None
        self.polyline = []
        self.geometry_error = None
        self.fitted = False
        self.fields = []
        self.item_fields = []
        self.closing = False
        self.tooltips = {}
        self.sections = {}
        self.problem_list = []
        self.fix_buttons = []
        self.grade_list = []
        self.signal_list = None
        self.depot_cache = (None, [])
        self.zone_start = None
        self.conflicts = None
        self.conflict_key = None
        self.monitor = None
        self.monitor_plan = None
        self.current_step = 1
        self.step_clicked = None
        self.primary_key = "setup"

        self.tool = tk.StringVar(value="select")
        self.status = tk.StringVar(value=TOOL_HINTS["select"])
        self.coords = tk.StringVar(value="")
        self.closed_var = tk.StringVar(value="loop")
        self.signals_var = tk.StringVar(value="auto")
        self.schedule_var = tk.BooleanVar(value=False)
        self.snap_var = tk.BooleanVar(value=bool(self.settings.get("snap")))
        self.slope_var = tk.BooleanVar(value=bool(self.settings.get("slopes")))
        self.conflict_var = tk.StringVar(value="")
        self.step_hint = tk.StringVar(value="")

        root.title(TITLE)
        self._restore_geometry()
        root.minsize(1100, 680)
        self._build_ui()
        self._bind_keys()
        root.protocol("WM_DELETE_WINDOW", self.close)
        if plan_path:
            self.open_path(plan_path)
        self.after_plan_change(rebuild_item=True)
        self.poll_job = root.after(100, self._poll)
        if quick_start and not plan_path:
            self.start_job = root.after(200, self._launch_quick_start)

    # -- setup module (lazy) -------------------------------------------------
    @property
    def setup(self):
        if self._setup is None:
            import train_setup
            self._setup = train_setup
        return self._setup

    def feature(self, name):
        return callable(getattr(self.model, name, None))

    def tip(self, widget, text):
        existing = self.tooltips.get(str(widget))
        if existing is not None:
            existing.text = text
            return existing
        tooltip = Tooltip(widget, text)
        self.tooltips[str(widget)] = tooltip
        return tooltip

    def tip_text(self, widget):
        tooltip = self.tooltips.get(str(widget))
        return tooltip.text if tooltip else None

    def _restore_geometry(self):
        geometry = str(self.settings.get("geometry") or "")
        match = re.fullmatch(r"(\d+)x(\d+)(?:([+-]-?\d+)([+-]-?\d+))?", geometry)
        if not match:
            self.root.geometry("1360x900")
            return
        width = clamp(int(match.group(1)), 1100, 4000)
        height = clamp(int(match.group(2)), 680, 3000)
        text = "%dx%d" % (width, height)
        if match.group(3):
            x, y = int(match.group(3)), int(match.group(4))
            try:
                screen_w, screen_h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            except tk.TclError:
                screen_w, screen_h = 1920, 1080
            if -50 <= x <= screen_w - 200 and 0 <= y <= screen_h - 200:
                text += "+%d+%d" % (x, y)
        self.root.geometry(text)
        if self.settings.get("zoomed"):
            try:
                self.root.state("zoomed")
            except tk.TclError:
                pass

    # -- layout -----------------------------------------------------------
    def _build_ui(self):
        root = self.root
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Primary.TButton", font=("Segoe UI", 10, "bold"), padding=(10, 3))
        style.configure("Small.TButton", font=("Segoe UI", 8), padding=(4, 0))

        self._build_menu(root)
        status_bar = ttk.Frame(root, relief="sunken")
        status_bar.pack(side="bottom", fill="x")
        ttk.Label(status_bar, textvariable=self.coords, anchor="e", foreground="#444", padding=(6, 2)).pack(side="right")
        ttk.Label(status_bar, textvariable=self.status, anchor="w", padding=(6, 2)).pack(side="left", fill="x", expand=True)

        log_frame = ttk.Frame(root)
        log_frame.pack(side="bottom", fill="x")
        self.log = tk.Text(log_frame, height=6, wrap="word", state="disabled", font=("Consolas", 9))
        log_bar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=log_bar.set)
        log_bar.pack(side="right", fill="y")
        self.log.pack(side="left", fill="x", expand=True)
        self.log.tag_configure("error", foreground="#b00020")
        self.log.tag_configure("ok", foreground="#1b6e20")
        self.log.tag_configure("report", foreground="#1d4f91")

        self.monitor_table = ttk.Treeview(log_frame, columns=('event','station','due','lag'), show='headings', height=3)
        for column,title in (('event','Train event'),('station','Station'),('due','Planned phase (s)'),('lag','Dispatch lag (game s)')):
            self.monitor_table.heading(column,text=title)
            self.monitor_table.column(column,width=130,stretch=True)
        self.monitor_table.pack(side='bottom',fill='x')
        self._build_actions(root)
        self._build_toolbar(root)
        self._build_steps(root)

        panes = ttk.PanedWindow(root, orient="horizontal")
        panes.pack(side="top", fill="both", expand=True)
        canvas_frame = ttk.Frame(panes)
        self.canvas = tk.Canvas(canvas_frame, background="#f5f4ef", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        panes.add(canvas_frame, weight=4)
        side = ttk.Frame(panes, width=440)
        panes.add(side, weight=0)
        self._build_side(side)
        self._bind_canvas()

    def _build_menu(self, root):
        menubar = tk.Menu(root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="New...", accelerator="Ctrl+N", command=self.new)
        file_menu.add_command(label="Open...", accelerator="Ctrl+O", command=self.open)
        file_menu.add_command(label="Import project JSON...", command=self.import_project,
                              state="normal" if self.feature("import_project") else "disabled")
        self.recent_menu = tk.Menu(file_menu, tearoff=0)
        file_menu.add_cascade(label="Recent plans", menu=self.recent_menu)
        file_menu.add_separator()
        file_menu.add_command(label="Save", accelerator="Ctrl+S", command=self.save)
        file_menu.add_command(label="Save as...", accelerator="Ctrl+Shift+S", command=self.save_as)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.close)
        menubar.add_cascade(label="File", menu=file_menu)
        self.file_menu = file_menu

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        edit_menu.add_command(label="Redo", accelerator="Ctrl+Y", command=self.redo)
        edit_menu.add_command(label="Delete selected", accelerator="Del", command=self.delete_selection)
        edit_menu.add_separator()
        edit_menu.add_command(label="Auto-place stations...", command=self.auto_place_stations,
                              state="normal" if self.feature("auto_stations") else "disabled")
        edit_menu.add_command(label="Fix all problems", command=self.fix_all,
                              state="normal" if self.feature("suggest_fix") else "disabled")
        edit_menu.add_separator()
        edit_menu.add_command(label="Export route points for CK...", command=self.export_ck_points)
        edit_menu.add_command(label="Read route points from CK...", command=self.read_ck_points)
        menubar.add_cascade(label="Edit", menu=edit_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="Fit the line in view", accelerator="F", command=self.fit)
        view_menu.add_checkbutton(label="Snap points to a 5 m grid", variable=self.snap_var, command=self._snap_changed)
        view_menu.add_checkbutton(label="Colour slopes (with legend)", variable=self.slope_var, command=self._slopes_changed,
                                  state="normal" if self.feature("grades") else "disabled")
        menubar.add_cascade(label="View", menu=view_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="How to use the planner", command=self.open_help)
        help_menu.add_command(label="Keyboard shortcuts", accelerator="F1", command=self.show_shortcuts)
        menubar.add_cascade(label="Help", menu=help_menu)
        root.configure(menu=menubar)
        self.menubar = menubar
        self.rebuild_recent_menu()

    def _build_toolbar(self, root):
        bar = ttk.Frame(root, padding=(6, 4))
        bar.pack(side="top", fill="x")
        self.tool_buttons = {}
        for key, label, shortcut, _hint, need in TOOLS:
            button = ttk.Radiobutton(bar, text="%s (%s)" % (label, shortcut.upper()), value=key, variable=self.tool,
                                     style="Toolbutton", command=self._tool_changed)
            button.pack(side="left", padx=1)
            self.tool_buttons[key] = button
            if need and not self.feature(need):
                button.configure(state="disabled")
                self.tip(button, NEEDS_NEWER % need)
            else:
                self.tip(button, TOOL_TIPS[key])
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        self.undo_button = ttk.Button(bar, text="Undo", command=self.undo, width=6)
        self.undo_button.pack(side="left")
        self.tip(self.undo_button, "Take back the last change (Ctrl+Z)")
        self.redo_button = ttk.Button(bar, text="Redo", command=self.redo, width=6)
        self.redo_button.pack(side="left", padx=2)
        self.tip(self.redo_button, "Put back what Undo took away (Ctrl+Y)")
        fit = ttk.Button(bar, text="Fit (F)", command=self.fit, width=7)
        fit.pack(side="left", padx=6)
        self.tip(fit, "Zoom so the whole line fits in the view")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=4)
        snap = ttk.Checkbutton(bar, text="Snap to 5 m", variable=self.snap_var, command=self._snap_changed)
        snap.pack(side="left", padx=4)
        self.tip(snap, "Points you add or drag land on a 5 m grid. Hold Shift while dragging for 45-degree corners.")
        slopes = ttk.Checkbutton(bar, text="Slopes", variable=self.slope_var, command=self._slopes_changed)
        slopes.pack(side="left", padx=4)
        if self.feature("grades"):
            self.tip(slopes, "Colour the track by how steep it is and show a legend")
        else:
            slopes.configure(state="disabled")
            self.tip(slopes, NEEDS_NEWER % "grades")
        self.slopes_check = slopes

    def _build_steps(self, root):
        bar = tk.Frame(root, background="#ecebe4")
        bar.pack(side="top", fill="x")
        self.step_labels = {}
        for number, name, hint in STEPS:
            if number > 1:
                tk.Label(bar, text="›", background="#ecebe4", foreground="#9a978c").pack(side="left")
            label = tk.Label(bar, text="%d %s" % (number, name), padx=8, pady=1, cursor="hand2",
                             font=("Segoe UI", 9), background="#ecebe4", foreground="#555")
            label.pack(side="left", padx=1, pady=2)
            label.bind("<Button-1>", lambda e, n=number: self.goto_step(n))
            self.tip(label, hint)
            self.step_labels[number] = label
        tk.Label(bar, textvariable=self.step_hint, background="#ecebe4", foreground="#555", anchor="w",
                 font=("Segoe UI", 9, "italic")).pack(side="left", padx=12, fill="x", expand=True)

    def _build_actions(self, root):
        bar = ttk.Frame(root, padding=(6, 5))
        bar.pack(side="bottom", fill="x")
        self.file_buttons = []
        for text, command, hint in (("New", self.new, "Start a new line from a shape (Ctrl+N)"),
                                    ("Open...", self.open, "Open a saved route plan (Ctrl+O)"),
                                    ("Save", self.save, "Save the route plan (Ctrl+S)")):
            button = ttk.Button(bar, text=text, command=command, width=7)
            button.pack(side="left", padx=1)
            self.tip(button, hint)
            self.file_buttons.append(button)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        self.primary_button = ttk.Button(bar, text=PRIMARY_LABELS["setup"], style="Primary.TButton", width=24,
                                         command=self.primary)
        self.primary_button.pack(side="left")
        self.setup_button = self.primary_button  # v1 name
        self.tip(self.primary_button, PRIMARY_TIPS["setup"])
        self.more_button = ttk.Menubutton(bar, text="", width=0)
        self.more_button.pack(side="left", padx=(1, 4))
        self.tip(self.more_button, "The individual steps: set up only, install, test in game, remove from game")
        menu = tk.Menu(self.more_button, tearoff=0)
        self.action_items = {}
        for label, key in (("Set up only", "setup"), ("Set up and install", "install"),
                           ("Test in game", "playtest"), ("Remove from game", "uninstall")):
            menu.add_command(label=label, command=lambda k=key: self.run_action(k))
            self.action_items[label] = menu.index("end")
        self.more_button.configure(menu=menu)
        self.action_menu = menu
        self.cancel_button = ttk.Button(bar, text="Cancel", command=self.cancel, state="disabled", width=7)
        self.cancel_button.pack(side="left", padx=2)
        self.tip(self.cancel_button, "Stop the running job after its current step")
        badges = ttk.Frame(bar)
        badges.pack(side="left", padx=(12, 0))
        self.badge_labels = {}
        for name, hint in (("Saved", "The plan file on disk matches what you see"), ("Built", "The train and track were built"),
                           ("Staged", "The plugin is ready to install"), ("Installed", "The plugin is installed in the game")):
            label = ttk.Label(badges, text="○ " + name, foreground="#999")
            label.pack(side="left", padx=4)
            self.tip(label, hint)
            self.badge_labels[name] = label
        self.notice_label = ttk.Label(bar, text="", foreground="#b05a00")
        self.notice_label.pack(side="left", padx=(10, 0))
        self.tip(self.notice_label, "Press the main button again so the game gets your latest changes")
        self.link_buttons = {}
        for key, text, hint in (("build", "Build folder", "Open the folder with everything that was built"),
                                ("report", "Report", "Open the operations report (timings, checks)"),
                                ("track", "Track plan", "Open the drawn track plan")):
            button = ttk.Button(bar, text=text, command=lambda k=key: self.open_link(k), state="disabled")
            button.pack(side="right", padx=1)
            self.tip(button, hint)
            self.link_buttons[key] = button

    def _build_side(self, side):
        canvas = tk.Canvas(side, highlightthickness=0, width=430)
        bar = ttk.Scrollbar(side, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        panel = ttk.Frame(canvas, padding=8)
        window = canvas.create_window((0, 0), window=panel, anchor="nw")
        panel.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))

        def wheel(event):
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        side.bind("<Enter>", lambda e: side.bind_all("<MouseWheel>", wheel))
        side.bind("<Leave>", lambda e: side.unbind_all("<MouseWheel>"))
        self.side_canvas = canvas
        self.side_panel = panel

        # Line
        line = self._section(panel, "Line")
        self._entry(line, "Name", ("name",), "text", width=22, tip="The line's name; it also names the project files")
        row = ttk.Frame(line)
        row.pack(fill="x", pady=1)
        ttk.Label(row, text="Route", width=27).pack(side="left")
        for value, text, hint in (("loop", "Loop", "Trains go round and round"),
                                  ("shuttle", "Shuttle (out and back)", "One train runs to the end and comes back")):
            radio = ttk.Radiobutton(row, text=text, value=value, variable=self.closed_var, command=self._closed_changed)
            radio.pack(side="left")
            self.tip(radio, hint)
        self._entry(line, "Corner radius (m)", ("corner_radius_m",), "float", 0, 2000, tip="How round the corners are; bigger is smoother")
        self._entry(line, "Cruise speed (m/s)", ("speed_m_s",), "float", 0.5, 60, tip="Top speed between stations (12 m/s is about 43 km/h)")
        self._entry(line, "Acceleration (m/s²)", ("max_accel_m_s2",), "float", 0.05, 5, tip="How quickly trains speed up and slow down")
        self._entry(line, "Comfort limit sideways (m/s²)", ("max_lateral_m_s2",), "float", 0.05, 5,
                    tip="Trains slow down in curves so passengers are not thrown sideways")
        bank = self._entry(line, "Banking in curves (degrees)", ("bank_max_deg",), "float", 0, 8, default=0.0,
                           tip="How far the train leans into curves (0 = upright, at most 8)")
        if not self.feature("grades"):
            self._disable_field(bank, NEEDS_NEWER % "grades")

        # Train
        train = self._section(panel, "Train")
        self.cars_field = self._spin(train, "Number of cars", ("train", "cars"), 1, 12, tip="Cars in each train (1-12)")
        self.trains_field = self._spin(train, "Number of trains", ("train", "trains"), 1, 8,
                                       tip="Trains running at the same time (loops only, 1-8)")
        self._entry(train, "Car length (m)", ("train", "car_length_m"), "float", 2, 60, default=DEFAULT_CAR_M,
                    tip="Length of one car; Scan .blend measures it")
        self._entry(train, "Coupler gap (m)", ("train", "coupler_gap_m"), "float", 0, 10, tip="Space between two coupled cars")
        self.headway_field = self._entry(train, "Min. gap between trains (m)", ("train", "min_headway_m"), "float", 0, 2000,
                                         default=20.0, tip="Trains keep at least this far apart")
        source = self._entry(train, "Source .blend", ("train", "source"), "str", width=14,
                             tip="The Blender file the train is modelled in")
        browse = ttk.Button(source.widgets[0].master, text="...", width=3, command=self._browse_blend)
        browse.pack(side="left")
        self.tip(browse, "Choose the train's .blend file")
        self.scan_button = ttk.Button(source.widgets[0].master, text="Scan .blend", command=self.scan_blend)
        self.scan_button.pack(side="left", padx=(2, 0))
        if self.feature("scan_blend"):
            self.tip(self.scan_button, "Look inside the .blend and fill in the body, door and wheel parts and the car length")
        else:
            self.scan_button.configure(state="disabled")
            self.tip(self.scan_button, NEEDS_NEWER % "scan_blend")
        self._entry(train, "Body meshes", ("train", "body"), "names", width=22, tip="Names of the body parts, separated by commas")
        self._entry(train, "Door meshes", ("train", "doors"), "names", width=22, tip="Names of the door parts, separated by commas")
        self._entry(train, "Wheel meshes", ("train", "wheels"), "names", width=22, tip="Names of the wheel parts, separated by commas")

        # Stations
        stations = self._section(panel, "Stations")
        row = ttk.Frame(stations)
        row.pack(fill="x")
        self.auto_button = ttk.Button(row, text="Auto-place stations...", command=self.auto_place_stations)
        self.auto_button.pack(side="left")
        if self.feature("auto_stations"):
            self.tip(self.auto_button, "Spread a number of stations evenly over the straight parts of the line")
        else:
            self.auto_button.configure(state="disabled")
            self.tip(self.auto_button, NEEDS_NEWER % "auto_stations")
        self.station_count = ttk.Label(row, text="", foreground="#555")
        self.station_count.pack(side="left", padx=8)
        ttk.Label(stations, text="Or pick the Station tool (T) and click on the track.", foreground="#666").pack(anchor="w", pady=(2, 0))

        # Selected item
        self.item_frame = self._section(panel, "Selected item")

        # Features
        features = self._section(panel, "Features")
        for key, text, hint in (("track", "Track", "Build rails and sleepers along the line"),
                                ("platforms", "Platforms", "Build a platform at every station"),
                                ("lights", "Head and tail lights", "Lights on the front and back of each train"),
                                ("flashers", "Crossing flashers", "Flashing lights and barriers at road crossings"),
                                ("sounds", "Sounds", "Rolling, crossing whistle and alarm, and curve squeal sounds (station chimes always play)"),
                                ("ground", "Ground floor", "Lay a flat floor under the whole line"),
                                ("navmesh", "Generate navmesh (experimental)", "Stage platform islands; inspect/finalize in CK before isolated NPC testing"),
                                ("leg_sequences", "Hold/release train per leg", "One train; activate to hold/release at stations; save/load resets stop zero"),
                                ("scenery", "Vanilla station scenery", "Shelters, static benches, decorative lamp posts and signs"),
                                ("scenery_fences", "Platform fences", "Requires scenery; panels avoid props"),
                                ("scenery_supports", "Elevated track supports", "Requires scenery, built track and explicit ground floor"),
                                ("monitor", "Live route monitor", "Rebuild to add qualified events; map position is predicted from buffered logs"),
                                ("moving_collision", "Moving collision (experimental)",
                                 "Let the player stand in a moving train (may be unstable)")):
            self._check(features, text, ("options", key), tip=hint)
        self._spin(features, "Commuters per platform", ("options", "commuters"), 0, 8, tip="People waiting on each platform")
        row = ttk.Frame(features)
        row.pack(fill="x", pady=1)
        ttk.Label(row, text="Signals", width=27).pack(side="left")
        box = ttk.Combobox(row, textvariable=self.signals_var, values=("auto", "none", "manual"), state="readonly", width=10)
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda e: self._signals_changed())
        self.tip(box, "auto: placed for you (hollow on the plan); manual: you place them with the Signal tool (solid); none: no signals")

        # Timetable
        timetable = self._section(panel, "Timetable")
        check = ttk.Checkbutton(timetable, text="Run to a timetable", variable=self.schedule_var, command=self._schedule_changed)
        check.pack(anchor="w")
        self.tip(check, "Trains leave the first station at set game-clock times instead of running all the time")
        self.schedule_fields = [
            self._entry(timetable, "First departure", ("schedule", "first_departure"), "time", tip="First train of the day, HH:MM"),
            self._entry(timetable, "Every (minutes)", ("schedule", "every_minutes"), "int", 1, 1440, tip="Minutes between departures"),
            self._entry(timetable, "Last departure", ("schedule", "last_departure"), "time", tip="Last train of the day, HH:MM"),
        ]

        # Placement
        placement = self._section(panel, "Placement")
        row = ttk.Frame(placement)
        row.pack(fill="x", pady=1)
        ttk.Label(row, text="Source plugin", width=27).pack(side="left")
        plugin_var = tk.StringVar()
        self.plugin_box = ttk.Combobox(row, textvariable=plugin_var, width=18, state="readonly", values=self._plugins())
        self.plugin_box.pack(side="left")
        self.tip(self.plugin_box, "The plugin whose cell the line is placed in")
        field = Field(("placement", "source_plugin"), "text", plugin_var, "Source plugin")
        field.widgets.append(self.plugin_box)
        self.fields.append(field)
        self.plugin_box.bind("<<ComboboxSelected>>", lambda e, f=field: self.commit_field(f))
        browse = ttk.Button(row, text="...", width=3, command=self._browse_plugin)
        browse.pack(side="left")
        self.tip(browse, "Choose a plugin from the game Data folder")
        row = ttk.Frame(placement)
        row.pack(fill="x", pady=1)
        ttk.Label(row, text="Cell editor ID", width=27).pack(side="left")
        cell_var = tk.StringVar()
        self.cell_box = ttk.Combobox(row, textvariable=cell_var, width=18, values=("FAPtraintest",))
        self.cell_box.pack(side="left")
        self.tip(self.cell_box, "The interior cell the line is built in (type a name or pick one)")
        field = Field(("placement", "cell"), "text", cell_var, "Cell editor ID")
        field.widgets.append(self.cell_box)
        self.fields.append(field)
        for sequence in ("<<ComboboxSelected>>", "<FocusOut>", "<Return>"):
            self.cell_box.bind(sequence, lambda e, f=field: self.commit_field(f))
        self._entry(placement, "Identifier", ("placement", "identifier"), "text",
                    tip="Short name used for the plugin and console commands (letters, numbers, _)")
        for axis, index in (("X", 0), ("Y", 1), ("Z", 2)):
            self._entry(placement, "Centre %s (game units)" % axis, ("placement", "center", index), "float", default=0.0,
                        tip="Where the middle of the line sits in the cell, in Creation Kit coordinates")
        ttk.Label(placement, text="Centre values are Creation Kit coordinates (game units, about 70 per metre).",
                  foreground="#666", wraplength=380).pack(anchor="w", pady=(2, 0))
        ttk.Label(placement, textvariable=self.conflict_var, wraplength=380, justify="left").pack(anchor="w", pady=(2, 0))
        self.free_button = ttk.Button(placement, text="Find a free spot", command=self.find_free_spot)
        self.free_button.pack(anchor="w", pady=(2, 0))
        if self.feature("free_center"):
            self.tip(self.free_button, "Move the line's centre to the nearest place where nothing else is built")
        else:
            self.free_button.configure(state="disabled")
            self.tip(self.free_button, NEEDS_NEWER % "free_center")

        self._check(placement, "Stable record IDs", ("placement", "stable_ids"), tip="Keep the .formids.json beside this plan; IDs survive added records")
        self._check(placement, "Light plugin (new lines)", ("placement", "light"), tip="At most 2048 IDs including retired ones. Use a new identifier when changing plugin type")

        # Summary
        summary = self._section(panel, "Summary")
        self.summary_text = tk.Text(summary, height=12, width=46, wrap="word", state="disabled", font=("Segoe UI", 9),
                                    background="#fbfbf8", relief="flat", cursor="arrow")
        self.summary_text.pack(fill="x")
        self.summary_text.tag_configure("error", foreground="#b00020")
        self.summary_text.tag_configure("warning", foreground="#a86400")
        self.summary_text.tag_configure("head", font=("Segoe UI", 9, "bold"))
        self.summary_text.tag_configure("problem", lmargin2=14)
        self.summary_text.tag_configure("hover", underline=True)

    def _section(self, parent, title):
        frame = ttk.LabelFrame(parent, text=title, padding=6)
        frame.pack(fill="x", pady=4)
        self.sections[title] = frame
        return frame

    def _entry(self, parent, label, path, kind, low=None, high=None, width=10, default=None, registry=None, tip=None):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=1)
        ttk.Label(row, text=label, width=27).pack(side="left")
        var = tk.StringVar()
        entry = ttk.Entry(row, textvariable=var, width=width)
        entry.pack(side="left", fill="x", expand=True)
        field = Field(path, kind, var, label, low, high, default)
        field.widgets.append(entry)
        entry.bind("<FocusOut>", lambda e: self.commit_field(field))
        entry.bind("<Return>", lambda e: self.commit_field(field))
        self.tip(entry, tip or label)
        (self.fields if registry is None else registry).append(field)
        return field

    def _spin(self, parent, label, path, low, high, registry=None, tip=None):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=1)
        ttk.Label(row, text=label, width=27).pack(side="left")
        var = tk.StringVar()
        field = Field(path, "int", var, label, low, high)
        spin = ttk.Spinbox(row, from_=low, to=high, increment=1, textvariable=var, width=6,
                           command=lambda: self.commit_field(field))
        spin.pack(side="left")
        field.widgets.append(spin)
        spin.bind("<FocusOut>", lambda e: self.commit_field(field))
        spin.bind("<Return>", lambda e: self.commit_field(field))
        self.tip(spin, tip or label)
        (self.fields if registry is None else registry).append(field)
        return field

    def _check(self, parent, label, path, tip=None):
        var = tk.BooleanVar()
        field = Field(path, "bool", var, label)
        button = ttk.Checkbutton(parent, text=label, variable=var, command=lambda: self.commit_field(field))
        button.pack(anchor="w")
        field.widgets.append(button)
        self.tip(button, tip or label)
        self.fields.append(field)
        return field

    def _disable_field(self, field, reason):
        field.disabled = True
        for widget in field.widgets:
            widget.configure(state="disabled")
            self.tip(widget, reason)

    def _plugins(self):
        try:
            return sorted(p.name for p in game_data_folder().glob("FAP*.esp"))
        except OSError:
            return []

    def field_for(self, path):
        path = tuple(path)
        for field in self.fields + self.item_fields:
            if field.path == path:
                return field
        return None

    # -- fields -------------------------------------------------------------
    def commit_field(self, field):
        if getattr(field, "disabled", False):
            return
        plan = self.editor.plan
        current = get_path(plan, field.path, field.default)
        if field.kind == "bool":
            value = bool(field.var.get())
        else:
            if field.path[0] == "schedule" and not isinstance(plan.get("schedule"), dict):
                return
            try:
                value = parse_value(field.var.get(), field.kind, field.low, field.high)
            except ValueError as error:
                field.var.set(format_value(current, field.kind))
                self.set_status("%s: %s. Restored the previous value." % (field.label, error))
                return
        if value == current:
            if field.kind != "bool":
                field.var.set(format_value(current, field.kind))
            return
        try:
            if field.path == ("train", "trains"):
                self.editor.set_trains(value)
            else:
                self.editor.set_value(field.path, value)
        except EditRejected as error:
            self.set_status(str(error))
        except Exception as error:
            self.set_status("Could not apply %s: %s" % (field.label, error))
        self.after_plan_change()

    def sync_fields(self):
        plan = self.editor.plan
        focus = self._focus_widget()
        for field in self.fields + self.item_fields:
            if focus in field.widgets and field.kind != "bool":
                continue  # do not overwrite what the user is typing
            value = get_path(plan, field.path, field.default)
            if field.kind == "bool":
                field.var.set(bool(value))
            else:
                field.var.set(format_value(value, field.kind))
        self.closed_var.set("loop" if self.editor.closed else "shuttle")
        signals = plan.get("signals", "auto")
        self.signals_var.set("manual" if isinstance(signals, list) else (signals or "auto"))
        has_schedule = isinstance(plan.get("schedule"), dict)
        self.schedule_var.set(has_schedule)
        for field in self.schedule_fields:
            if not has_schedule:
                field.var.set(format_value(DEFAULT_SCHEDULE[field.path[1]], field.kind))
            for widget in field.widgets:
                widget.configure(state="normal" if has_schedule else "disabled")
        for widget in self.trains_field.widgets + self.headway_field.widgets:
            widget.configure(state="normal" if self.editor.closed else "disabled")
        plugins = list(self.plugin_box.cget("values") or ())
        current_plugin = get_path(plan, ("placement", "source_plugin"))
        if current_plugin and current_plugin not in plugins:
            self.plugin_box.configure(values=sorted(plugins + [current_plugin]))
        cells = list(self.cell_box.cget("values") or ())
        current_cell = get_path(plan, ("placement", "cell"))
        if current_cell and current_cell not in cells:
            self.cell_box.configure(values=sorted(cells + [current_cell]))
        stations = len(self.editor.mark_list("station")) if isinstance(plan.get("stations"), list) else 0
        self.station_count.configure(text="%d station%s on the line" % (stations, "" if stations == 1 else "s"))

    def _closed_changed(self):
        try:
            self.editor.set_closed(self.closed_var.get() == "loop")
        except EditRejected as error:
            self.set_status(str(error))
        self.after_plan_change()

    def set_closed(self, closed):
        """Command used by the loop/shuttle toggle (and tests)."""
        self.closed_var.set("loop" if closed else "shuttle")
        self._closed_changed()

    def _signals_changed(self):
        mode = self.signals_var.get()
        current = self.editor.plan.get("signals", "auto")
        if mode == "manual":
            if isinstance(current, list):
                return
            if self.signal_list is not None:
                value = [s["at_m"] for s in self.signal_list]
            else:
                value = summary_signal_positions(self.summary_data) or []
        else:
            value = mode
        self.editor.set_value(("signals",), value)
        if mode == "manual" and not value:
            self.set_status("Manual signals: choose the Signal tool (G) and click on the track to place them.")
        self.after_plan_change()

    def _schedule_changed(self):
        if self.schedule_var.get():
            schedule = dict(DEFAULT_SCHEDULE)
            for field in self.schedule_fields:
                try:
                    schedule[field.path[1]] = parse_value(field.var.get(), field.kind, field.low, field.high)
                except ValueError:
                    pass
            self.editor.set_value(("schedule",), schedule)
        else:
            self.editor.set_value(("schedule",), None)
        self.after_plan_change()

    def _snap_changed(self):
        on = bool(self.snap_var.get())
        self.settings.set("snap", on)
        self.set_status("Points now snap to a %g m grid." % GRID_SNAP_M if on else "Grid snapping is off.")

    def _slopes_changed(self):
        self.settings.set("slopes", bool(self.slope_var.get()))
        self.redraw()

    def grid_step(self):
        return GRID_SNAP_M if self.snap_var.get() else 0.0

    def set_cars(self, cars):
        self.editor.set_cars(cars)
        self.after_plan_change()

    def _browse_blend(self):
        current = get_path(self.editor.plan, ("train", "source")) or ""
        path = self.dialogs.blend_path(str(Path(current).parent) if current else str(ROOT))
        if path:
            self.editor.set_value(("train", "source"), str(Path(path).resolve()))
            self.after_plan_change()

    def _browse_plugin(self):
        data = game_data_folder()
        path = self.dialogs.plugin_path(str(data))
        if not path:
            return
        chosen = Path(path).resolve()
        if chosen.parent != data.resolve():
            self.dialogs.error(TITLE, "Choose a plugin directly inside the game Data folder:\n%s" % data)
            return
        self.editor.set_value(("placement", "source_plugin"), chosen.name)
        self.after_plan_change()

    # -- selected item panel ---------------------------------------------
    def rebuild_item_panel(self):
        for child in self.item_frame.winfo_children():
            child.destroy()
        self.item_fields = []
        selection = self.selection
        if not selection or not self.editor.selection_valid(selection):
            ttk.Label(self.item_frame, text="Nothing selected. Use Select (V) and click a point or mark.", foreground="#666",
                      wraplength=360).pack(anchor="w")
            return
        kind, index = selection
        frame = self.item_frame
        reg = self.item_fields
        remove_text = "Remove"
        if kind == "point":
            ttk.Label(frame, text="Track point %d" % (index + 1)).pack(anchor="w")
            self._entry(frame, "X (m, east)", ("points", index, 0), "float", registry=reg, tip="Distance east of the centre")
            self._entry(frame, "Y (m, north)", ("points", index, 1), "float", registry=reg, tip="Distance north of the centre")
            self._entry(frame, "Height (m)", ("points", index, 2), "float", -500, 500, default=0.0, registry=reg,
                        tip="Height of the track here; the line climbs or descends between points")
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=1)
            for text, delta, hint in (("Raise 0.5 m", HEIGHT_STEP_M, "Raise this point (Alt+wheel up or +)"),
                                      ("Lower 0.5 m", -HEIGHT_STEP_M, "Lower this point (Alt+wheel down or -)")):
                button = ttk.Button(row, text=text, command=lambda d=delta: self.nudge_height(d))
                button.pack(side="left", padx=(0, 4))
                self.tip(button, hint)
            remove_text = "Remove this point"
        elif kind == "station":
            ttk.Label(frame, text="Station").pack(anchor="w")
            self._entry(frame, "Name", ("stations", index, "name"), "text", width=20, registry=reg, tip="Shown on the platform sign")
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=1)
            ttk.Label(row, text="Door side", width=27).pack(side="left")
            var = tk.StringVar()
            field = Field(("stations", index, "doors"), "text", var, "Door side", default="left")
            box = ttk.Combobox(row, textvariable=var, values=DOOR_SIDES, state="readonly", width=8)
            box.pack(side="left")
            box.bind("<<ComboboxSelected>>", lambda e: self.commit_field(field))
            self.tip(box, "Which side the doors open, looking in the direction of travel")
            field.widgets.append(box)
            reg.append(field)
            self._entry(frame, "Dwell (s)", ("stations", index, "dwell_s"), "float", 0, 600, registry=reg,
                        tip="How long trains wait at this station")
            self._entry(frame, "Distance along line (m)", ("stations", index, "at_m"), "float", 0, registry=reg,
                        tip="Where the station is, measured along the track from the start")
        elif kind == "crossing":
            ttk.Label(frame, text="Level crossing").pack(anchor="w")
            self._entry(frame, "Warning (s)", ("crossings", index, "warning_s"), "float", 1, 120, registry=reg,
                        tip="How long the lights flash before a train arrives")
            self._entry(frame, "Road width (m)", ("crossings", index, "road_width_m"), "float", 2, 40, registry=reg,
                        tip="Width of the road that crosses the track")
            self._entry(frame, "Distance along line (m)", ("crossings", index, "at_m"), "float", 0, registry=reg,
                        tip="Where the crossing is, measured along the track from the start")
        elif kind == "signal":
            ttk.Label(frame, text="Signal").pack(anchor="w")
            self._entry(frame, "Distance along line (m)", ("signals", index), "float", 0, registry=reg,
                        tip="Where the signal stands, measured along the track from the start")
        elif kind == "zone":
            ttk.Label(frame, text="Speed zone (slow stretch)").pack(anchor="w")
            self._entry(frame, "Starts at (m along line)", ("speed_zones", index, "from_m"), "float", 0, registry=reg,
                        tip="Where trains start going slower")
            self._entry(frame, "Ends at (m along line)", ("speed_zones", index, "to_m"), "float", 0, registry=reg,
                        tip="Where trains may speed up again")
            self._entry(frame, "Speed limit (m/s)", ("speed_zones", index, "speed_m_s"), "float", 0.5, 60, registry=reg,
                        tip="Top speed inside the zone (5 m/s is 18 km/h)")
            remove_text = "Remove this speed zone"
        elif kind == "depot":
            points = self.editor.depot_points()
            ttk.Label(frame, text="Depot siding, corner %d of %d" % (index + 1, len(points))).pack(anchor="w")
            self._entry(frame, "X (m, east)", ("depot", "points", index, 0), "float", registry=reg, tip="Distance east of the centre")
            self._entry(frame, "Y (m, north)", ("depot", "points", index, 1), "float", registry=reg, tip="Distance north of the centre")
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=1)
            ttk.Label(row, text="Branches off at", width=27).pack(side="left")
            names = ["%d: %s" % (i + 1, s.get("name", "Station")) for i, s in enumerate(self.editor.mark_list("station"))]
            var = tk.StringVar()
            current = get_path(self.editor.plan, ("depot", "from_station"), 0)
            if isinstance(current, int) and 0 <= current < len(names):
                var.set(names[current])
            box = ttk.Combobox(row, textvariable=var, values=names, state="readonly", width=18)
            box.pack(side="left")
            box.bind("<<ComboboxSelected>>", lambda e: self.set_depot_station(box.current()))
            self.tip(box, "The station the siding starts beside")
            remove_text = "Remove this corner"
            depot_remove = ttk.Button(frame, text="Remove depot", command=self.remove_depot)
            depot_remove.pack(side="bottom", anchor="w", pady=(4, 0))
            self.tip(depot_remove, "Delete the whole depot siding")
        remove = ttk.Button(frame, text=remove_text, command=self.delete_selection)
        remove.pack(anchor="w", pady=(4, 0))
        self.tip(remove, "Delete the selected item (Delete key)")

    # -- plan change pipeline ----------------------------------------------
    def after_plan_change(self, fit=False, rebuild_item=False):
        if self.selection and not self.editor.selection_valid(self.selection):
            self.selection = None
            rebuild_item = True
        self.update_geometry()
        if rebuild_item:
            self.rebuild_item_panel()
        self.sync_fields()
        if fit:
            self.fit()
        self.redraw()
        self.schedule_summary(0 if fit else 300)
        self.update_title()
        self.undo_button.configure(state="normal" if self.editor.undo_stack else "disabled")
        self.redo_button.configure(state="normal" if self.editor.redo_stack else "disabled")
        if not self.drag:  # skip file-system checks while dragging
            self.update_action_states()
            self.schedule_status()

    def update_geometry(self):
        plan = self.editor.plan
        self.geometry_error = None
        try:
            self.polyline = [tuple(p) for p in self.model.polyline(plan, 1.0)]
            length = float(self.model.length(plan))
            self.sampler = PathSampler(self.polyline, length, self.editor.closed)
            if not self.sampler.valid:
                self.sampler = None
                self.geometry_error = "The track needs at least two separate points."
        except Exception as error:
            self.polyline = []
            self.sampler = None
            self.geometry_error = "Track problem: %s" % error
        if self.geometry_error:
            self.set_status(self.geometry_error)

    def schedule_summary(self, delay=300):
        if self.summary_job is not None:
            try:
                self.root.after_cancel(self.summary_job)
            except tk.TclError:
                pass
        self.summary_job = self.root.after(delay, self.refresh_summary)

    def refresh_analysis(self):
        """Slopes and signal positions (model v2), cached for drawing."""
        plan = self.editor.plan
        self.grade_list = []
        self.signal_list = None
        if self.feature("grades"):
            try:
                self.grade_list = [(float(a), float(g)) for a, g in self.model.grades(plan, 5.0) if is_number(a) and is_number(g)]
            except Exception:
                self.grade_list = []
        if self.feature("signal_positions"):
            try:
                self.signal_list = [{"at_m": float(s["at_m"]), "auto": bool(s.get("auto"))}
                                    for s in self.model.signal_positions(plan) if isinstance(s, dict) and is_number(s.get("at_m"))]
            except Exception:
                self.signal_list = None

    def _cancel_job(self, name):
        job = getattr(self, name)
        setattr(self, name, None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except (tk.TclError, ValueError):
                pass

    def refresh_summary(self):
        self._cancel_job("summary_job")
        self.summary_data = self.editor.summary()
        self.refresh_analysis()
        data = self.summary_data
        text = self.summary_text
        for button in self.fix_buttons:
            try:
                button.destroy()
            except tk.TclError:
                pass
        self.fix_buttons = []
        text.configure(state="normal")
        text.delete("1.0", "end")

        def number(key, unit, digits=0):
            value = data.get(key)
            if not is_number(value):
                return "?"
            return "%.*f %s" % (digits, value, unit)
        text.insert("end", "Length: %s\n" % number("length_m", "m"))
        text.insert("end", "Round trip: %s\n" % format_duration(data.get("cycle_s")))
        text.insert("end", "Train length: %s\n" % number("consist_length_m", "m", 1))
        signals = self.editor.plan.get("signals", "auto")
        mode = "manual" if isinstance(signals, list) else signals
        text.insert("end", "Stations: %s   Crossings: %s   Signals: %s (%s)\n" % (
            count_of(data.get("stations")), count_of(data.get("crossings")), count_of(data.get("signals")), mode))
        zones = self.editor.zones()
        if zones or self.editor.depot():
            text.insert("end", "Speed zones: %d   Depot: %s\n" % (len(zones), "yes" if self.editor.depot() else "no"))
        problems = []
        for problem in data.get("problems") or []:
            problems.append(problem if isinstance(problem, dict) else {"severity": "warning", "message": str(problem)})
        self.problem_list = problems
        lines = 6
        if problems:
            fixes = [self.editor.fix_for(p) for p in problems]
            text.insert("end", "\nProblems (click one to find it)  ", "head")
            if any(fixes):
                button = ttk.Button(text, text="Fix all", style="Small.TButton", command=self.fix_all)
                self.tip(button, "Apply every automatic fix, one after another (one Undo takes them all back)")
                text.window_create("end", window=button)
                self.fix_buttons.append(button)
            text.insert("end", "\n")
            for i, (problem, fix) in enumerate(zip(problems, fixes)):
                severity = problem.get("severity", "warning")
                tag = "p%d" % i
                text.insert("end", "%s %s" % ("✖" if severity == "error" else "▲", problem.get("message", "")),
                            ("error" if severity == "error" else "warning", "problem", tag))
                text.tag_bind(tag, "<Button-1>", lambda e, k=i: self.problem_clicked(k))
                text.tag_bind(tag, "<Enter>", lambda e, t=tag: (text.configure(cursor="hand2"), text.tag_add("hover", t + ".first", t + ".last")))
                text.tag_bind(tag, "<Leave>", lambda e, t=tag: (text.configure(cursor="arrow"), text.tag_remove("hover", "1.0", "end")))
                if fix:
                    text.insert("end", "  ")
                    button = ttk.Button(text, text="Fix: %s" % fix[0], style="Small.TButton", command=lambda k=i: self.apply_fix(k))
                    self.tip(button, "Let the planner repair this (Ctrl+Z undoes it)")
                    text.window_create("end", window=button)
                    self.fix_buttons.append(button)
                text.insert("end", "\n")
                lines += 1 + len(problem.get("message", "")) // 52 + (1 if fix else 0)
        else:
            text.insert("end", "\nNo problems found.\n")
        text.configure(height=int(clamp(lines + 1, 8, 26)))
        text.configure(state="disabled")
        self.redraw()
        self.update_steps()

    def summary_contents(self):
        return self.summary_text.get("1.0", "end")

    def update_title(self):
        name = self.editor.plan.get("name") or "Untitled"
        where = " - %s" % Path(self.plan_path).name if self.plan_path else ""
        self.root.title("%s%s%s - %s" % ("*" if self.editor.dirty else "", name, where, TITLE))

    def set_status(self, message):
        self.status.set(message)

    # -- guided steps --------------------------------------------------------
    def update_steps(self):
        step = guide_step(self.editor.plan, self.summary_data, self.status_data)
        self.current_step = step
        status = self.status_data or {}
        all_done = bool(status.get("installed")) and not status.get("stale") and not self.editor.dirty and step == 6
        crossings = bool(self.editor.plan.get("crossings"))
        for number, label in self.step_labels.items():
            name = STEPS[number - 1][1]
            if all_done or number < step:
                optional_skipped = number == 4 and not crossings
                label.configure(text=("%d %s" if optional_skipped else "✓ %d %s") % (number, name),
                                background="#ecebe4" if optional_skipped else "#dcebd5",
                                foreground="#777" if optional_skipped else "#2d5a1f", font=("Segoe UI", 9))
            elif number == step:
                label.configure(text="%d %s" % (number, name), background="#2f6db3", foreground="#ffffff",
                                font=("Segoe UI", 9, "bold"))
            else:
                label.configure(text="%d %s" % (number, name), background="#ecebe4", foreground="#555", font=("Segoe UI", 9))
        if self.step_clicked is None:
            self.step_hint.set(("All done. Change the plan and press the main button again to update the game."
                                if all_done else "Next: " + STEP_HINTS[step]))

    def goto_step(self, number):
        self.step_clicked = number
        if number == 1:
            self.set_tool("add" if len(self.editor.points()) < 3 else "select")
            self.scroll_to(self.sections.get("Line"))
        elif number == 2:
            self.scroll_to(self.sections.get("Train"))
        elif number == 3:
            self.set_tool("station")
            self.scroll_to(self.sections.get("Stations"))
        elif number == 4:
            self.set_tool("crossing")
        elif number == 5:
            self.scroll_to(self.sections.get("Summary"))
        elif number == 6:
            try:
                self.primary_button.focus_set()
            except tk.TclError:
                pass
        hint = STEP_HINTS.get(number, "")
        self.step_hint.set(hint)
        self.set_status(hint)
        self._cancel_job("step_job")
        try:
            self.step_job = self.root.after(8000, self._clear_step_click, number)
        except tk.TclError:
            self.step_job = None

    def _clear_step_click(self, number):
        self.step_job = None
        if self.step_clicked == number and not self.closing:
            self.step_clicked = None
            self.update_steps()

    def scroll_to(self, widget):
        if widget is None:
            return
        try:
            self.root.update_idletasks()
            total = max(self.side_panel.winfo_height(), 1)
            y = widget.winfo_rooty() - self.side_panel.winfo_rooty()
            self.side_canvas.yview_moveto(clamp((y - 6) / total, 0.0, 1.0))
        except tk.TclError:
            pass

    # -- commands (bound to tools and keys; used by tests) ------------------
    def _guard(self, action, *args):
        try:
            return action(*args)
        except EditRejected as error:
            self.set_status(str(error))
        except Exception as error:
            self.set_status("Could not do that: %s" % error)
        return None

    def select(self, selection):
        self.selection = selection
        self.after_plan_change(rebuild_item=True)

    def add_point(self, x, y):
        x, y = snap_point(x, y, self.grid_step())
        index = self._guard(self.editor.add_point, x, y)
        if index is not None:
            self.selection = ("point", index)
        self.after_plan_change(rebuild_item=True)
        return index

    def move_point(self, index, x, y, record=True, constrain=False):
        x, y = self.constrained(index, x, y, constrain)
        self._guard(self.editor.move_point, index, x, y, record)
        self.after_plan_change()

    def constrained(self, index, x, y, constrain=False):
        """Apply Shift (45-degree steps from the previous neighbour) and grid snapping to a dragged point."""
        if constrain:
            pts = self.editor.points()
            if len(pts) >= 2 and 0 <= index < len(pts):
                if index > 0 or self.editor.closed:
                    anchor = pts[index - 1]
                else:
                    anchor = pts[1]
                x, y = constrain_angle(anchor[0], anchor[1], x, y)
        elif self.grid_step():
            x, y = snap_point(x, y, self.grid_step())
        return x, y

    def add_mark(self, kind, x, y):
        index = self._guard(self.editor.add_mark, kind, x, y)
        if index is not None:
            self.selection = (kind, index)
        self.after_plan_change(rebuild_item=True)
        return index

    def slide_mark(self, kind, index, x, y, record=True):
        self._guard(self.editor.slide_mark, kind, index, x, y, record)
        self.after_plan_change()

    def split_segment(self, index):
        new = self._guard(self.editor.split_segment, index)
        if new is not None:
            self.selection = ("point", new)
            self.set_status("Added point %d halfway along that stretch." % (new + 1))
        self.after_plan_change(rebuild_item=True)
        return new

    def nudge_height(self, delta):
        if not self.selection or self.selection[0] != "point" or not self.editor.selection_valid(self.selection):
            self.set_status("Select a track point first (Select tool, V), then raise or lower it.")
            return None
        index = self.selection[1]
        height = self._guard(self.editor.change_height, index, delta)
        if height is not None:
            self.set_status("Point %d is now %s m high. Slopes show after a moment." % (index + 1, format_value(height)))
        self.after_plan_change()
        return height

    def zone_click(self, x, y):
        """Speed zone tool: the first click sets the start, the second the end; returns the new zone index."""
        if not self.feature("grades"):
            self.set_status(NEEDS_NEWER % "grades")
            return None
        try:
            at_m, offset_m = self.editor.snap(x, y)
        except Exception as error:
            self.set_status("Could not find the track there: %s" % error)
            return None
        if offset_m > SNAP_M:
            self.set_status("Click within %g m of the track (that click was %.0f m away)." % (SNAP_M, offset_m))
            return None
        if self.zone_start is None:
            self.zone_start = at_m
            self.set_status("The speed zone starts %.0f m along the line. Now click where it should end (Escape cancels)." % at_m)
            self.redraw()
            return None
        start, self.zone_start = self.zone_start, None
        index = self._guard(self.editor.add_zone, start, at_m)
        if index is not None:
            self.selection = ("zone", index)
            self.set_status("Speed zone added. Set its speed limit under Selected item.")
        self.after_plan_change(rebuild_item=True)
        return index

    def depot_click(self, x, y):
        if not self.feature("depot_polyline"):
            self.set_status(NEEDS_NEWER % "depot_polyline")
            return None
        starting = self.editor.depot() is None
        index = self._guard(self.editor.add_depot_point, x, y)
        if index is not None:
            self.selection = ("depot", index)
            if starting:
                station = get_path(self.editor.plan, ("depot", "from_station"), 0)
                names = self.editor.mark_list("station")
                name = names[station].get("name", "the station") if isinstance(station, int) and station < len(names) else "a station"
                self.set_status("Depot siding starts at %s. Keep clicking to add corners; it ends at the last one." % name)
            else:
                self.set_status("Depot corner %d added." % (index + 1))
        self.after_plan_change(rebuild_item=True)
        return index

    def set_depot_station(self, index):
        if index is None or index < 0:
            return
        self._guard(self.editor.set_value, ("depot", "from_station"), int(index))
        self.after_plan_change()

    def remove_depot(self):
        if self._guard(self.editor.remove_depot):
            self.set_status("Depot removed.")
        self.selection = None
        self.after_plan_change(rebuild_item=True)

    def auto_place_stations(self, count=None):
        if not self.feature("auto_stations"):
            self.set_status(NEEDS_NEWER % "auto_stations")
            return None
        if count is None:
            current = len(self.editor.mark_list("station"))
            count = self.dialogs.ask_integer("Auto-place stations", "How many stations should the line have?",
                                             initial=max(2, current), low=1, high=20)
            if not count:
                return None
        placed = self._guard(self.editor.auto_stations, count)
        if placed is not None:
            self.selection = None
            self.set_status("Placed %d stations on straight track. Ctrl+Z undoes it." % placed)
        self.after_plan_change(rebuild_item=True)
        return placed

    def apply_fix(self, which):
        problem = self.problem_list[which] if isinstance(which, int) else which
        label = self._guard(self.editor.apply_fix, problem)
        if label:
            self.set_status("Fixed: %s. Ctrl+Z undoes it." % label)
        self.after_plan_change(rebuild_item=True)
        self.refresh_summary()
        return label

    def fix_all(self):
        applied = self._guard(self.editor.fix_all, FIX_ALL_LIMIT) or []
        if applied:
            self.set_status("Applied %d fix%s: %s. One Ctrl+Z undoes them all." % (
                len(applied), "" if len(applied) == 1 else "es", "; ".join(applied[:4]) + ("..." if len(applied) > 4 else "")))
        else:
            self.set_status("There was nothing the planner could fix automatically.")
        self.after_plan_change(rebuild_item=True)
        self.refresh_summary()
        return applied

    def problem_clicked(self, index):
        """Select and centre the item a problem is about (or show the field it concerns)."""
        if not 0 <= index < len(self.problem_list):
            return None
        problem = self.problem_list[index]
        self.set_status(problem.get("message", ""))
        target = parse_where(problem.get("where"))
        if target and target[0] == "select":
            selection = target[1]
            if selection[0] == "depot" and not self.editor.selection_valid(selection) and self.editor.depot_points():
                selection = ("depot", 0)
            if self.editor.selection_valid(selection):
                self.select(selection)
                self.scroll_to(self.item_frame)
                self.center_on(selection)
                return selection
            target = ("field", (problem.get("where") or "").split("[")[0].split("."))
        if target and target[0] == "field":
            path = tuple(target[1])
            if path and path[0] == "depot" and self.editor.depot_points():
                self.select(("depot", 0))
                self.center_on(("depot", 0))
                return ("depot", 0)
            field = self.field_for(path)
            if field is None:
                field = next((f for f in self.fields if f.path[:len(path)] == path), None)
            if field is not None and field.widgets:
                self.scroll_to(field.widgets[0])
                try:
                    field.widgets[0].focus_set()
                except tk.TclError:
                    pass
                return path
            section = {"train": "Train", "placement": "Placement", "options": "Features", "schedule": "Timetable",
                       "stations": "Stations", "signals": "Features"}.get(path[0] if path else "", "Line")
            self.scroll_to(self.sections.get(section))
            return path
        return None

    def item_position(self, selection):
        kind, index = selection
        try:
            if kind == "point":
                p = self.editor.points()[index]
                return float(p[0]), float(p[1])
            if kind == "depot":
                p = self.editor.depot_points()[index]
                return float(p[0]), float(p[1])
            if self.sampler is None:
                return None
            if kind in MARK_KINDS:
                return self.sampler.offset(self.editor.mark_at(kind, index), -3.0 if kind == "signal" else 0.0)
            if kind == "zone":
                zone = self.editor.mark_list("zone")[index]
                return self.sampler.offset((float(zone.get("from_m", 0)) + float(zone.get("to_m", 0))) / 2, 0.0)
        except (IndexError, TypeError, ValueError, KeyError, AttributeError):
            return None
        return None

    def center_on(self, selection):
        position = self.item_position(selection)
        if position is None:
            return False
        self.fitted = True  # an explicit jump must not be undone by the first automatic fit
        width = max(self.canvas.winfo_width(), 200)
        height = max(self.canvas.winfo_height(), 200)
        cx, cy = self.view.to_canvas(*position)
        self.view.pan(width / 2 - cx, height / 2 - cy)
        self.redraw()
        return True

    def delete_item(self, selection):
        self._guard(self.editor.delete, selection)
        if self.selection == selection:
            self.selection = None
        self.after_plan_change(rebuild_item=True)

    def delete_selection(self):
        if self.selection:
            self.delete_item(self.selection)

    def undo(self):
        if self.editor.undo():
            self.selection = None
            self.after_plan_change(rebuild_item=True)
            self.set_status("Undone.")

    def redo(self):
        if self.editor.redo():
            self.selection = None
            self.after_plan_change(rebuild_item=True)
            self.set_status("Redone.")

    def fit(self):
        width = max(self.canvas.winfo_width(), 200)
        height = max(self.canvas.winfo_height(), 200)
        points = list(self.polyline) + [tuple(p) for p in self.editor.points()] + [tuple(p) for p in self.editor.depot_points()]
        self.view.fit(bounds_of(points), width, height, margin=50)
        self.redraw()

    def set_tool(self, tool):
        need = next((n for key, _l, _s, _h, n in TOOLS if key == tool), None)
        if need and not self.feature(need):
            self.set_status(NEEDS_NEWER % need)
            return False
        self.tool.set(tool)
        self._tool_changed()
        return True

    def _tool_changed(self):
        if self.tool.get() != "zone" and self.zone_start is not None:
            self.zone_start = None
            self.redraw()
        self.set_status(TOOL_HINTS.get(self.tool.get(), ""))

    def escape(self):
        self.zone_start = None
        self.select(None)
        self.set_tool("select")

    # -- context menu ----------------------------------------------------
    def context_actions(self, cx, cy):
        """[(label, command)] for a right-click at canvas position (cx, cy)."""
        x, y = self.view.to_world(cx, cy)
        hit = self.hit_test(cx, cy)
        actions = []
        if hit:
            kind, index = hit
            if kind == "point":
                actions.append(("Delete this point", lambda: self.delete_item(hit)))
                actions.append(("Split the stretch after this point", lambda: self.split_segment(index)))
            elif kind == "depot":
                actions.append(("Delete this depot corner", lambda: self.delete_item(hit)))
                actions.append(("Remove the whole depot", self.remove_depot))
            else:
                names = {"station": "station", "crossing": "crossing", "signal": "signal", "zone": "speed zone"}
                actions.append(("Delete this %s" % names.get(kind, "item"), lambda: self.delete_item(hit)))
        near = False
        try:
            near = self.sampler is not None and self.editor.snap(x, y)[1] <= SNAP_M
        except Exception:
            near = False
        if near:
            actions.append(("Add station here", lambda: self.add_mark("station", x, y)))
            actions.append(("Add crossing here", lambda: self.add_mark("crossing", x, y)))
        if not hit or hit[0] != "point":
            actions.append(("Add track point here", lambda: self.add_point(x, y)))
        return actions

    def _on_context(self, event):
        actions = self.context_actions(event.x, event.y)
        hit = self.hit_test(event.x, event.y)
        if hit:
            self.select(hit)
        menu = tk.Menu(self.canvas, tearoff=0)
        for label, command in actions:
            menu.add_command(label=label, command=command)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # -- canvas interaction ------------------------------------------------
    def _bind_canvas(self):
        c = self.canvas
        c.bind("<Configure>", self._on_configure)
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_drag)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<ButtonPress-2>", self._pan_start)
        c.bind("<B2-Motion>", self._pan_move)
        c.bind("<ButtonRelease-2>", self._pan_end)
        c.bind("<ButtonPress-3>", self._on_context)
        c.bind("<MouseWheel>", self._on_wheel)
        c.bind("<Alt-MouseWheel>", self._on_alt_wheel)
        c.bind("<Button-4>", lambda e: self._zoom(e, 1.2))
        c.bind("<Button-5>", lambda e: self._zoom(e, 1 / 1.2))
        c.bind("<Motion>", self._on_motion)
        c.bind("<Leave>", lambda e: self.coords.set(""))

    def _on_configure(self, event):
        if not self.fitted and event.width > 50:
            self.fitted = True
            self.fit()
        else:
            self.redraw()

    def _on_wheel(self, event):
        self._zoom(event, 1.2 if event.delta > 0 else 1 / 1.2)

    def _on_alt_wheel(self, event):
        if self.selection and self.selection[0] == "point":
            self.nudge_height(HEIGHT_STEP_M if event.delta > 0 else -HEIGHT_STEP_M)
        else:
            self._zoom(event, 1.2 if event.delta > 0 else 1 / 1.2)
        return "break"

    def _zoom(self, event, factor):
        self.view.zoom_at(event.x, event.y, factor)
        self.redraw()

    def _pan_start(self, event):
        self.pan_anchor = (event.x, event.y)
        self.canvas.configure(cursor="fleur")

    def _pan_move(self, event):
        if self.pan_anchor:
            self.view.pan(event.x - self.pan_anchor[0], event.y - self.pan_anchor[1])
            self.pan_anchor = (event.x, event.y)
            self.redraw()

    def _pan_end(self, _event):
        self.pan_anchor = None
        self.canvas.configure(cursor="fleur" if self.space_down else "crosshair")

    def cursor_readout(self, x, y):
        """Status-bar text for the mouse at world (x, y): position, and the distance along the line near it."""
        text = "x %.1f m   y %.1f m" % (x, y)
        if self.sampler is not None:
            at_m, distance = self.sampler.nearest(x, y)
            if distance <= max(SNAP_M, 15.0 / max(self.view.scale, 1e-6)):
                text += "   |   %.0f m along the line" % at_m
        return text

    def _on_motion(self, event):
        x, y = self.view.to_world(event.x, event.y)
        self.coords.set(self.cursor_readout(x, y))

    def _on_press(self, event):
        self.canvas.focus_set()
        if self.space_down:
            self._pan_start(event)
            return
        x, y = self.view.to_world(event.x, event.y)
        tool = self.tool.get()
        if tool == "select":
            hit = self.hit_test(event.x, event.y)
            self.selection = hit
            self.drag = {"item": hit, "recorded": False} if hit and hit[0] != "zone" else None
            self.after_plan_change(rebuild_item=True)
        elif tool == "add":
            index = self.add_point(x, y)
            if index is not None:
                self.drag = {"item": ("point", index), "recorded": True}
        elif tool == "delete":
            hit = self.hit_test(event.x, event.y)
            if hit:
                self.delete_item(hit)
            else:
                self.set_status("Nothing to delete there.")
        elif tool in MARK_KINDS:
            self.add_mark(tool, x, y)
        elif tool == "zone":
            self.zone_click(x, y)
        elif tool == "depot":
            index = self.depot_click(x, y)
            if index is not None:
                self.drag = {"item": ("depot", index), "recorded": True}

    def _on_drag(self, event):
        if self.pan_anchor:
            self._pan_move(event)
            return
        if not self.drag:
            return
        x, y = self.view.to_world(event.x, event.y)
        kind, index = self.drag["item"]
        record = not self.drag["recorded"]
        self.drag["recorded"] = True
        if kind == "point":
            x, y = self.constrained(index, x, y, bool(event.state & 0x0001))
            self._guard(self.editor.move_point, index, x, y, record)
        elif kind == "depot":
            x, y = snap_point(x, y, self.grid_step())
            self._guard(self.editor.move_depot_point, index, x, y, record)
        else:
            self._guard(self.editor.slide_mark, kind, index, x, y, record)
        self.after_plan_change()

    def _on_release(self, event):
        if self.pan_anchor:
            self._pan_end(event)
            return
        if self.drag:
            self.drag = None
            self.update_action_states()
            self.schedule_status()

    def hit_test(self, cx, cy):
        """Nearest control point, depot corner, mark or speed zone under canvas position (cx, cy), or None."""
        best = None
        for kind, points in (("point", self.editor.points()), ("depot", self.editor.depot_points())):
            for i, p in enumerate(points):
                try:
                    px, py = self.view.to_canvas(float(p[0]), float(p[1]))
                except (TypeError, ValueError, IndexError):
                    continue
                d = math.hypot(px - cx, py - cy)
                if d <= HANDLE_PX and (best is None or d < best[0]):
                    best = (d, (kind, i))
        if best:
            return best[1]
        if self.sampler is None:
            return None
        for kind in MARK_KINDS:
            try:
                marks = self.editor.marks(kind)
            except (TypeError, ValueError, AttributeError):
                continue
            for i, at_m in enumerate(marks):
                side = -3.0 if kind == "signal" else 0.0
                px, py = self.view.to_canvas(*self.sampler.offset(at_m, side))
                d = math.hypot(px - cx, py - cy)
                if d <= MARK_PX and (best is None or d < best[0]):
                    best = (d, (kind, i))
        if best:
            return best[1]
        x, y = self.view.to_world(cx, cy)
        at_m, distance = self.sampler.nearest(x, y)
        if distance * self.view.scale <= MARK_PX:
            for i, zone in enumerate(self.editor.mark_list("zone")):
                try:
                    if float(zone["from_m"]) <= at_m <= float(zone["to_m"]):
                        return ("zone", i)
                except (KeyError, TypeError, ValueError):
                    continue
        return None

    # -- keyboard --------------------------------------------------------
    def _focus_widget(self):
        try:
            return self.root.focus_get()
        except (KeyError, tk.TclError):
            return None

    def _typing(self):
        widget = self._focus_widget()
        return isinstance(widget, (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox, ttk.Combobox, tk.Text))

    def _bind_keys(self):
        root = self.root

        def key(handler, allow_typing=False):
            def wrapped(_event):
                if not allow_typing and self._typing():
                    return None
                handler()
                return "break"
            return wrapped
        for tool, _label, shortcut, _hint, _need in TOOLS:
            root.bind("<KeyPress-%s>" % shortcut, key(lambda t=tool: self.set_tool(t)))
        root.bind("<KeyPress-f>", key(self.fit))
        root.bind("<Delete>", key(self.delete_selection))
        root.bind("<BackSpace>", key(self.delete_selection))
        root.bind("<Escape>", key(self.escape))
        root.bind("<Control-z>", key(self.undo))
        root.bind("<Control-y>", key(self.redo))
        root.bind("<Control-Z>", key(self.redo))
        root.bind("<Control-s>", key(self.save, True))
        root.bind("<Control-S>", key(self.save_as, True))
        root.bind("<Control-o>", key(self.open, True))
        root.bind("<Control-n>", key(self.new, True))
        root.bind("<F1>", key(self.show_shortcuts, True))
        for sequence in ("<KeyPress-plus>", "<KeyPress-equal>", "<KP_Add>"):
            root.bind(sequence, key(lambda: self._plus_minus(1)))
        for sequence in ("<KeyPress-minus>", "<KP_Subtract>"):
            root.bind(sequence, key(lambda: self._plus_minus(-1)))
        root.bind("<KeyPress-space>", self._space_press)
        root.bind("<KeyRelease-space>", self._space_release)

    def _plus_minus(self, sign):
        if self.selection and self.selection[0] == "point":
            self.nudge_height(sign * HEIGHT_STEP_M)
        else:
            width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
            self.view.zoom_at(width / 2, height / 2, 1.2 if sign > 0 else 1 / 1.2)
            self.redraw()

    def _space_press(self, _event):
        if not self._typing():
            self.space_down = True
            self.canvas.configure(cursor="fleur")

    def _space_release(self, _event):
        self.space_down = False
        if not self.pan_anchor:
            self.canvas.configure(cursor="crosshair")

    # -- drawing --------------------------------------------------------
    def redraw(self):
        c = self.canvas
        c.delete("all")
        width = max(c.winfo_width(), 1)
        height = max(c.winfo_height(), 1)
        self._draw_grid(width, height)
        self._draw_control_polygon()
        if self.sampler:
            for step in (self._draw_zones, self._draw_depot, self._draw_track, self._draw_platforms, self._draw_consist,
                         self._draw_crossings, self._draw_signals, self._draw_stations, self._draw_arrows,
                         self._draw_zone_start):
                try:
                    step()
                except (TypeError, ValueError, KeyError, IndexError, AttributeError, ZeroDivisionError) as error:
                    self.set_status("Cannot draw part of the plan: %s" % error)
        else:
            try:
                self._draw_depot()
            except (TypeError, ValueError, KeyError, IndexError, AttributeError):
                pass
        try:
            self._draw_handles()
            self._draw_segment_lengths()
        except (TypeError, ValueError, KeyError, IndexError) as error:
            self.set_status("Cannot draw part of the plan: %s" % error)
        self._draw_scale(width, height)
        self._draw_legend()
        self._draw_monitor()

    def _poly(self, world_points, **options):
        flat = []
        for x, y in world_points:
            flat.extend(self.view.to_canvas(x, y))
        return self.canvas.create_polygon(*flat, **options) if len(flat) >= 6 else None

    def _line(self, world_points, **options):
        flat = []
        for p in world_points:
            flat.extend(self.view.to_canvas(p[0], p[1]))
        return self.canvas.create_line(*flat, **options) if len(flat) >= 4 else None

    def _label(self, cx, cy, text, **options):
        item = self.canvas.create_text(cx, cy, text=text, font=("Segoe UI", 8), **options)
        box = self.canvas.bbox(item)
        if box:
            back = self.canvas.create_rectangle(box[0] - 2, box[1] - 1, box[2] + 2, box[3] + 1, fill="#ffffff", outline="#c9c6bb")
            self.canvas.tag_lower(back, item)
        return item

    def _draw_monitor(self):
        e=self.monitor
        if not e or not self.monitor_plan or self.monitor_plan!=self.editor.plan:return
        try:
            import time,route_plan
            r=route_plan.route(self.monitor_plan)
            if e['kind'] in ('park','sleep','depot'):return
            elapsed=max(0,time.monotonic()-e['seen_at']) if self.busy() else 0
            state=r.sample(((e['phase_s']+e.get('dispatch_lag_s',0)+elapsed)%e['cycle_s'])*r.fps)
            (x,y,_),_=r.point(state['distance']);cx,cy=self.view.to_canvas(x,y)
            self.canvas.create_oval(cx-7,cy-7,cx+7,cy+7,fill='#d947bc',outline='#602657',tags=('monitor',))
            self.canvas.create_text(12,12,anchor='nw',text='Predicted train 1 | buffered log | relative delay %+.1f s'%e['delay_s'],fill='#70205f',tags=('monitor',))
        except (ValueError,KeyError,TypeError):pass

    def export_ck_points(self):
        if self.busy():return
        import route_ck
        path=filedialog.asksaveasfilename(parent=self.root,title='Stage CK route markers outside Data',initialdir=self.initial_folder(),
            initialfile='FAPRoute_'+self.editor.plan['placement']['identifier']+'.esp',defaultextension='.esp',filetypes=[('Plugin','*.esp')])
        if not path:return
        try:
            result=route_ck.export(self.editor.plan,path)
            self.dialogs.info(TITLE,'Staged '+result['plugin']+'\nPackage: '+result['package']+'\nInstall this package with asset_package.py, load the marker plugin in CK, move FAPRoute_*_Point markers, and save. Then use Read route points from CK.\nKeep the .routepoints.json beside the staged copy.')
        except (ValueError,OSError) as error:self.dialogs.error(TITLE,str(error))

    def read_ck_points(self):
        if self.busy():return
        import route_ck
        plugin=filedialog.askopenfilename(parent=self.root,title='CK-saved route marker plugin',filetypes=[('Plugin','*.esp')])
        if not plugin:return
        meta=filedialog.askopenfilename(parent=self.root,title='Original route-point metadata',initialdir=self.initial_folder(),filetypes=[('Route point metadata','*.routepoints.json')])
        if not meta:return
        try:
            self.editor.apply_plan(route_ck.read(self.editor.plan,plugin,meta));self.after_plan_change(rebuild_item=True)
            self.set_status('CK points imported. Ctrl+Z undoes this change. Check stations and save before rebuilding.')
        except (ValueError,OSError) as error:self.dialogs.error(TITLE,str(error))

    def _draw_grid(self, width, height):
        c = self.canvas
        for axis, value, major in grid_lines(self.view, width, height):
            colour = "#cfccc0" if major else "#e6e4dc"
            if axis == "x":
                cx, _ = self.view.to_canvas(value, 0)
                c.create_line(cx, 0, cx, height, fill=colour)
                if major:
                    c.create_text(cx + 3, 4, text="%g" % value, anchor="nw", fill="#8a877c", font=("Segoe UI", 8))
            else:
                _, cy = self.view.to_canvas(0, value)
                c.create_line(0, cy, width, cy, fill=colour)
                if major:
                    c.create_text(4, cy - 2, text="%g" % value, anchor="sw", fill="#8a877c", font=("Segoe UI", 8))
        x, y = width - 30, 30
        c.create_polygon(x, y - 12, x - 7, y + 8, x, y + 3, x + 7, y + 8, fill="#333")
        c.create_text(x, y - 21, text="N", font=("Segoe UI", 9, "bold"), fill="#333")

    def _draw_control_polygon(self):
        pts = self.editor.points()
        if len(pts) < 2:
            return
        seq = list(pts) + ([pts[0]] if self.editor.closed and len(pts) > 2 else [])
        self._line(seq, fill="#a9b7c9", dash=(4, 3), width=1)

    def _draw_track(self):
        scale = self.view.scale
        sampler = self.sampler
        spacing = max(2.0, 5.0 / scale)        # sleepers never denser than ~5 px
        half = max(1.3, 3.0 / scale)
        count = int(sampler.length / spacing)
        if count <= 4000:
            for k in range(count + 1):
                d = k * spacing
                self._line([sampler.offset(d, half), sampler.offset(d, -half)], fill="#9c8466",
                           width=max(1, min(4, 0.25 * scale)))
        width = clamp(1.4 * scale, 2, 9)
        self._line([p[:2] for p in sampler.points], fill="#3d3d3d", width=width, capstyle="round", joinstyle="round")
        if self.slope_var.get() and self.grade_list:
            samples = sorted(self.grade_list)
            for k, (start, grade) in enumerate(samples):
                colour = grade_colour(grade)
                if colour is None:
                    continue
                end = samples[k + 1][0] if k + 1 < len(samples) else sampler.length
                if end > start:
                    self._line(sampler.path(start, end, max(1.0, 3.0 / scale)), fill=colour, width=width, capstyle="round")

    def _draw_arrows(self):
        sampler = self.sampler
        n = max(1, int(sampler.length / max(60.0, 140.0 / self.view.scale)))
        size = 9 / self.view.scale
        heads = [1] if self.editor.closed else [1, -1]
        for k in range(n):
            x, y, dx, dy = sampler.pose((k + 0.35) * sampler.length / n)
            lx, ly = left_of(dx, dy)
            for sign in heads:
                tip = (x + sign * dx * size * 1.4, y + sign * dy * size * 1.4)
                self._poly([tip, (x + lx * size * 0.7, y + ly * size * 0.7), (x - lx * size * 0.7, y - ly * size * 0.7)],
                           fill="#f0b429", outline="#5a4300")

    def consist_geometry(self):
        """(car_length_m, gap_m, cars, consist_length_m) for drawing."""
        train = self.editor.plan.get("train") or {}
        cars = int(train.get("cars") or 1)
        gap = float(train.get("coupler_gap_m") or 0.0)
        consist = self.summary_data.get("consist_length_m")
        if is_number(consist) and consist > 0:
            car = max((consist - gap * (cars - 1)) / cars, 1.0)
        else:
            car = float(train.get("car_length_m") or DEFAULT_CAR_M)
            consist = car * cars + gap * (cars - 1)
        return car, gap, cars, float(consist)

    @staticmethod
    def station_sides(station):
        """+1 = platform left of travel, -1 = right."""
        return {"left": [1], "right": [-1], "both": [1, -1], "none": []}.get(station.get("doors", "left"), [1])

    def _draw_platforms(self):
        car, _gap, _cars, consist = self.consist_geometry()
        for station in self.editor.mark_list("station"):
            at = float(station.get("at_m", 0.0))
            front, rear = at + car / 2 + 2, at + car / 2 - consist - 2
            for sign in self.station_sides(station):
                self._poly(self.sampler.band(rear, front, sign * 1.9, sign * 4.9), fill="#cbc6b8", outline="#8a867a")

    def _draw_consist(self):
        stations = self.editor.mark_list("station")
        at = float(stations[0].get("at_m", 0.0)) if stations else 0.0
        car, gap, cars, _consist = self.consist_geometry()
        for i in range(cars):
            centre = at - i * (car + gap)
            self._poly(self.sampler.band(centre - car / 2, centre + car / 2, 1.4, -1.4, steps=4),
                       fill="#2f6db3" if i == 0 else "#5b8fd0", outline="#183a63", tags=("car",))

    def _draw_stations(self):
        for i, station in enumerate(self.editor.mark_list("station")):
            at = float(station.get("at_m", 0.0))
            cx, cy = self.view.to_canvas(*self.sampler.offset(at, 0))
            selected = self.selection == ("station", i)
            self.canvas.create_oval(cx - 6, cy - 6, cx + 6, cy + 6, fill="#ffffff",
                                    outline="#ff7a00" if selected else "#000", width=3 if selected else 2)
            sides = self.station_sides(station) or [1]
            tx, ty = self.view.to_canvas(*self.sampler.offset(at, sides[0] * 9))
            self.canvas.create_text(tx, ty, text=station.get("name", "Station"), font=("Segoe UI", 9, "bold"), fill="#222")

    def _draw_crossings(self):
        for i, crossing in enumerate(self.editor.mark_list("crossing")):
            at = float(crossing.get("at_m", 0.0))
            half = float(crossing.get("road_width_m", 6) or 6) / 2
            self._poly(self.sampler.band(at - half, at + half, 11, -11, steps=2), fill="#9a9a9a", outline="#666")
            selected = self.selection == ("crossing", i)
            for sign, end in ((1, at - half - 1), (-1, at + half + 1)):
                post = self.sampler.offset(end, sign * 4.5)
                self._line([post, self.sampler.offset(end, sign * 0.8)], fill="#d0021b", width=3)
                px, py = self.view.to_canvas(*post)
                self.canvas.create_oval(px - 4, py - 4, px + 4, py + 4, fill="#d0021b",
                                        outline="#ff7a00" if selected else "#fff", width=2 if selected else 1)
            if selected:
                cx, cy = self.view.to_canvas(*self.sampler.offset(at, 0))
                self.canvas.create_oval(cx - MARK_PX, cy - MARK_PX, cx + MARK_PX, cy + MARK_PX, outline="#ff7a00", width=2)

    def _draw_signal(self, at, hollow, selected):
        base = self.sampler.offset(at, -1.6)
        head = self.sampler.offset(at, -3.0)
        self._line([base, head], fill="#222", width=2)
        hx, hy = self.view.to_canvas(*head)
        self.canvas.create_oval(hx - 4, hy - 4, hx + 4, hy + 4, fill="#ffffff" if hollow else "#222",
                                outline="#ff7a00" if selected else "#222", width=2 if selected or hollow else 1,
                                tags=("signal_auto" if hollow else "signal_manual",))

    def _draw_signals(self):
        signals = self.editor.plan.get("signals", "auto")
        if isinstance(signals, list):
            for i, at in enumerate(signals):
                self._draw_signal(float(at), False, self.selection == ("signal", i))
        if signals == "none":
            return
        if self.signal_list is not None:
            for signal in self.signal_list:
                if signal["auto"]:
                    self._draw_signal(signal["at_m"], True, False)
        elif signals == "auto":
            for at in summary_signal_positions(self.summary_data) or []:
                self._draw_signal(at, True, False)

    def _draw_zones(self):
        cruise = self.editor.plan.get("speed_m_s")
        for i, zone in enumerate(self.editor.mark_list("zone")):
            if not isinstance(zone, dict):
                continue
            start, end = float(zone.get("from_m", 0.0)), float(zone.get("to_m", 0.0))
            if end <= start:
                continue
            selected = self.selection == ("zone", i)
            steps = int(clamp((end - start) / 3, 4, 200))
            self._poly(self.sampler.band(start, end, 5.2, -5.2, steps=steps), fill="#fde2b8",
                       outline="#ff7a00" if selected else "#f0a040", width=2 if selected else 1, tags=("zone",))
            speed = zone.get("speed_m_s")
            if is_number(speed):
                cx, cy = self.view.to_canvas(*self.sampler.offset((start + end) / 2, -12))
                slower = is_number(cruise) and speed < cruise
                self._label(cx, cy, "%s m/s" % format_value(float(speed)), fill="#a04a00" if slower else "#444")

    def _draw_zone_start(self):
        if self.zone_start is None:
            return
        cx, cy = self.view.to_canvas(*self.sampler.offset(self.zone_start, 0))
        self.canvas.create_oval(cx - 7, cy - 7, cx + 7, cy + 7, outline="#ff7a00", width=3)
        self._label(cx, cy - 16, "zone starts here")

    def depot_line(self):
        version, line = self.depot_cache
        if version == self.editor.version:
            return line
        line = []
        if self.editor.depot() is not None and self.feature("depot_polyline"):
            try:
                line = [tuple(p[:2]) for p in self.model.depot_polyline(self.editor.plan)]
            except Exception:
                line = []
        self.depot_cache = (self.editor.version, line)
        return line

    def _draw_depot(self):
        points = self.editor.depot_points()
        if self.editor.depot() is None:
            return
        line = self.depot_line()
        width = clamp(1.2 * self.view.scale, 2, 8)
        if len(line) >= 2:
            self._line(line, fill="#7a5c33", width=width, capstyle="round", joinstyle="round")
        elif points:
            # The model could not round the spur (too short / invalid): show the raw corners dashed.
            start = []
            station = get_path(self.editor.plan, ("depot", "from_station"), 0)
            try:
                at = self.editor.mark_at("station", int(station))
                start = [self.sampler.offset(at, 0)] if self.sampler else []
            except (IndexError, TypeError, ValueError):
                start = []
            self._line(start + [p[:2] for p in points], fill="#7a5c33", width=2, dash=(6, 4))
        for i, p in enumerate(points):
            cx, cy = self.view.to_canvas(float(p[0]), float(p[1]))
            selected = self.selection == ("depot", i)
            r = 6 if selected else 5
            self.canvas.create_polygon(cx, cy - r, cx + r, cy, cx, cy + r, cx - r, cy, fill="#ff7a00" if selected else "#f3e7d3",
                                       outline="#7a5c33", width=2, tags=("depot",))
        if points:
            cx, cy = self.view.to_canvas(float(points[-1][0]), float(points[-1][1]))
            self.canvas.create_text(cx + 9, cy - 9, text="Depot", anchor="sw", fill="#7a5c33", font=("Segoe UI", 8, "bold"))

    def _draw_handles(self):
        for i, p in enumerate(self.editor.points()):
            cx, cy = self.view.to_canvas(p[0], p[1])
            selected = self.selection == ("point", i)
            r = 6 if selected else 5
            self.canvas.create_rectangle(cx - r, cy - r, cx + r, cy + r, fill="#ff7a00" if selected else "#ffffff",
                                         outline="#1d4f91", width=2)
            if i == 0:
                self.canvas.create_text(cx + 9, cy + 9, text="start", anchor="nw", fill="#1d4f91", font=("Segoe UI", 8))
            z = p[2] if len(p) > 2 else 0
            if is_number(z) and abs(z) > 1e-9:
                self.canvas.create_text(cx + 9, cy - 8, text="%+.1f m" % z, anchor="sw", fill="#1d4f91",
                                        font=("Segoe UI", 8, "bold"), tags=("height",))

    def _draw_segment_lengths(self):
        """Length labels on the two stretches next to the selected point."""
        if not self.selection or self.selection[0] != "point":
            return
        pts = self.editor.points()
        index = self.selection[1]
        count = len(pts)
        if not 0 <= index < count or count < 2:
            return
        neighbours = []
        if index > 0 or (self.editor.closed and count > 2):
            neighbours.append((index - 1) % count)
        if index < count - 1 or (self.editor.closed and count > 2):
            neighbours.append((index + 1) % count)
        a = pts[index]
        for k in neighbours:
            b = pts[k]
            length = math.dist(a[:2], b[:2])
            cx, cy = self.view.to_canvas((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            self._label(cx, cy, "%.1f m" % length, fill="#1d4f91", tags=("seglen",))

    def _draw_legend(self):
        if not (self.slope_var.get() and self.feature("grades")):
            return
        c = self.canvas
        rows = SLOPE_LEGEND if self.grade_list else [("#3d3d3d", "The line is flat")]
        width, height = max(c.winfo_width(), 1), max(c.winfo_height(), 1)
        x, y = width - 142, height - 16 * len(rows) - 14   # bottom-right: clear of grid labels, north arrow and scale
        c.create_rectangle(x - 6, y - 6, x + 130, y + 16 * len(rows) + 2, fill="#ffffff", outline="#c9c6bb", tags=("legend",))
        for k, (colour, text) in enumerate(rows):
            c.create_line(x, y + 7 + 16 * k, x + 24, y + 7 + 16 * k, fill=colour, width=5, tags=("legend",))
            c.create_text(x + 32, y + 7 + 16 * k, text=text, anchor="w", font=("Segoe UI", 8), fill="#333", tags=("legend",))

    def _draw_scale(self, width, height):
        length = nice_length(120 / self.view.scale)
        px = length * self.view.scale
        x0, y0 = 16, height - 18
        self.canvas.create_rectangle(x0 - 6, y0 - 22, x0 + px + 6, y0 + 8, fill="#f5f4ef", outline="")
        self.canvas.create_line(x0, y0, x0 + px, y0, width=3, fill="#222")
        self.canvas.create_line(x0, y0 - 5, x0, y0 + 5, fill="#222")
        self.canvas.create_line(x0 + px, y0 - 5, x0 + px, y0 + 5, fill="#222")
        self.canvas.create_text(x0 + px / 2, y0 - 12, text="%g m" % length, fill="#222", font=("Segoe UI", 8))

    # -- files --------------------------------------------------------
    def confirm_discard(self):
        if not self.editor.dirty:
            return True
        answer = self.dialogs.ask_save_changes()
        if answer is None:
            return False
        if answer:
            return self.save()
        return True

    def initial_folder(self):
        if self.plan_path:
            return str(Path(self.plan_path).parent)
        last = self.settings.get("last_folder")
        if last and Path(last).is_dir():
            return last
        plans = ROOT / "route-plans"
        return str(plans if plans.is_dir() else ROOT)

    def _start_plan(self, plan, status, dirty=False):
        self.monitor = None
        self.monitor_plan = None
        self.editor.replace(plan)
        self.editor.dirty = dirty
        self.plan_path = None
        self.last_result = None
        self.selection = None
        self.zone_start = None
        self.status_data = {}
        self.after_plan_change(fit=True, rebuild_item=True)
        self.set_status(status)

    def new(self):
        """File > New: the quick-start dialog when the model has templates, else the default plan."""
        if self.busy() or not self.confirm_discard():
            return False
        if self.feature("templates") and self.feature("from_template"):
            return self.apply_quick_start(self.dialogs.quick_start(self.model))
        try:
            plan = self.model.new_plan()
        except Exception as error:
            self.dialogs.error(TITLE, "Could not create a new plan: %s" % error)
            return False
        self._start_plan(plan, "New plan. Drag the points to shape your line, or use Add point (A).")
        return True

    def _launch_quick_start(self):
        self.start_job = None
        self.quick_start()

    def quick_start(self):
        """The start-up dialog (also File > New)."""
        return self.new()

    def apply_quick_start(self, choice):
        if not choice:
            return False
        action = choice.get("action")
        if action == "open":
            return self._open_dialog()
        if action == "import":
            return self.import_project()
        if action == "template":
            try:
                plan = quick_start_plan(self.model, choice)
                if not isinstance(plan, dict):
                    raise ValueError("the shape did not produce a plan")
            except Exception as error:
                self.dialogs.error(TITLE, "Could not start from that shape: %s" % error)
                return False
            self._start_plan(plan, "New line ready. Next: choose the train, then press the big button. Save with Ctrl+S.", dirty=True)
            return True
        return False

    def open(self):
        if self.busy() or not self.confirm_discard():
            return False
        return self._open_dialog()

    def _open_dialog(self):
        path = self.dialogs.open_path(self.initial_folder())
        if path and self.open_path(path):
            self.after_plan_change(fit=True, rebuild_item=True)
            return True
        return False

    def open_path(self, path):
        try:
            plan = self.model.load(str(path))
            if not isinstance(plan, dict):
                raise ValueError("not a route plan")
        except Exception as error:
            self.dialogs.error(TITLE, "Could not open %s:\n%s" % (path, error))
            return False
        self.editor.replace(plan)
        self.plan_path = Path(path).resolve()
        self.last_result = None
        self.selection = None
        self.zone_start = None
        self.status_data = {}
        snap = get_path(plan, ("options", "snap_grid_m"), 0)
        if is_number(snap) and snap > 0:
            self.snap_var.set(True)
        self.settings.add_recent(self.plan_path)
        self.rebuild_recent_menu()
        self.set_status("Opened %s" % self.plan_path.name)
        return True

    def open_recent(self, path):
        if self.busy() or not self.confirm_discard():
            return False
        if not Path(path).is_file():
            self.settings.remove_recent(path)
            self.rebuild_recent_menu()
            self.dialogs.error(TITLE, "That plan is no longer there:\n%s" % path)
            return False
        if self.open_path(path):
            self.after_plan_change(fit=True, rebuild_item=True)
            return True
        return False

    def rebuild_recent_menu(self):
        menu = self.recent_menu
        menu.delete(0, "end")
        recent = self.settings.get("recent") or []
        if not recent:
            menu.add_command(label="(none yet)", state="disabled")
        for path in recent:
            menu.add_command(label=path, command=lambda p=path: self.open_recent(p))

    def import_project(self, path=None):
        if not self.feature("import_project"):
            self.dialogs.error(TITLE, NEEDS_NEWER % "import_project")
            return False
        if path is None:
            if self.busy() or (self.editor.dirty and not self.confirm_discard()):
                return False
            path = self.dialogs.project_path(str(ROOT / "examples") if (ROOT / "examples").is_dir() else self.initial_folder())
            if not path:
                return False
        try:
            plan = self.model.import_project(str(path))
            if not isinstance(plan, dict):
                raise ValueError("it did not produce a route plan")
        except (ValueError, OSError, TypeError, KeyError) as error:
            self.dialogs.error(TITLE, "Could not import %s:\n%s" % (Path(path).name, error))
            return False
        self._start_plan(plan, "Imported %s. Save it (Ctrl+S) to keep it as a route plan." % Path(path).name, dirty=True)
        return True

    @staticmethod
    def inside_data_folder(path):
        try:
            return Path(path).resolve().is_relative_to(game_data_folder().resolve())
        except (OSError, ValueError):
            return False

    def save(self):
        if self.plan_path is None:
            return self.save_as()
        return self._write(self.plan_path)

    def save_as(self):
        initial = str(Path(self.plan_path).parent) if self.plan_path else self.initial_folder()
        name = sanitize_identifier(self.editor.plan.get("name")) + ".routeplan.json"
        path = self.dialogs.save_path(initial, name)
        if not path:
            return False
        path = Path(path)
        if not path.name.endswith(".routeplan.json"):
            stem = path.name[:-5] if path.name.endswith(".json") else path.name
            path = path.with_name(stem + ".routeplan.json")
        return self._write(path)

    def _write(self, path):
        if self.inside_data_folder(path):
            self.dialogs.error(TITLE, "Route plans cannot be saved inside the game Data folder. Choose another folder.")
            return False
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.model.save(self.editor.plan, str(path))
        except Exception as error:
            self.dialogs.error(TITLE, "Could not save:\n%s" % error)
            return False
        self.plan_path = Path(path).resolve()
        self.editor.dirty = False
        self.settings.add_recent(self.plan_path)
        self.rebuild_recent_menu()
        self.update_title()
        self.refresh_status()
        self.set_status("Saved %s" % self.plan_path)
        return True

    def close(self):
        if self.busy():
            if not self.dialogs.confirm(TITLE, "A job is still running. Cancel it and close?"):
                return
            self.cancel()
        if not self.confirm_discard():
            return
        self.destroy()

    def remember_window(self):
        try:
            state = self.root.state()
            if state == "normal":
                self.settings.data["geometry"] = self.root.geometry()
                self.settings.data["zoomed"] = False
            elif state == "zoomed":
                self.settings.data["zoomed"] = True
            self.settings.data["snap"] = bool(self.snap_var.get())
            self.settings.data["slopes"] = bool(self.slope_var.get())
            self.settings.save()
        except tk.TclError:
            pass

    def destroy(self):
        self.closing = True
        self.remember_window()
        for name in ("poll_job", "summary_job", "status_job", "step_job", "start_job"):
            self._cancel_job(name)
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def open_help(self):
        path = help_document()
        if not path.is_file():
            self.dialogs.error(TITLE, "The help file was not found:\n%s" % path)
            return None
        open_with_system(path)
        return path

    def show_shortcuts(self):
        width = max(len(k) for k, _ in SHORTCUTS) + 3
        text = "\n".join("%s%s" % (k.ljust(width), v) for k, v in SHORTCUTS)
        self.dialogs.show_text("Keyboard shortcuts", text)
        return text

    # -- status, setup / playtest / uninstall ---------------------------------
    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def log_line(self, text, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", str(text) + "\n", tag or ())
        self.log.see("end")
        self.log.configure(state="disabled")

    def log_contents(self):
        return self.log.get("1.0", "end")

    def fallback_status(self):
        """What the window can tell on its own when train_setup has no status()."""
        result = self.last_result or {}
        built = bool(self.last_result) or self.build_folder() is not None
        return {"saved": self.plan_path is not None, "built": built, "staged": built,
                "installed": bool(result.get("installed")), "stale": False, "game_running": False,
                "plugin": result.get("plugin"), "teleport": result.get("teleport"), "build_folder": None}

    def schedule_status(self, delay=500):
        if self.closing:
            return
        if self.status_job is not None:
            try:
                self.root.after_cancel(self.status_job)
            except tk.TclError:
                pass
        try:
            self.status_job = self.root.after(delay, self.refresh_status)
        except tk.TclError:
            self.status_job = None

    def refresh_status(self):
        """Ask train_setup.status (v2) where this plan is; fall back to what the window knows."""
        self._cancel_job("status_job")
        status = None
        if self.plan_path is not None:
            try:
                function = getattr(self.setup, "status", None)
            except Exception:
                function = None
            if callable(function):
                try:
                    result = function(str(self.plan_path))
                    status = dict(result) if isinstance(result, dict) else None
                except Exception:
                    status = None
        if status is None:
            status = self.fallback_status()
        self.status_data = status
        self.refresh_conflicts()
        self.update_action_states()
        self.update_steps()
        return status

    def refresh_conflicts(self, force=False):
        if not self.feature("placement_conflicts"):
            self.conflict_var.set("")
            return
        key = json.dumps([self.editor.plan.get("placement"), self.editor.plan.get("points")], sort_keys=True, default=str)
        if key == self.conflict_key and not force:
            return
        self.conflict_key = key
        try:
            conflicts = self.model.placement_conflicts(self.editor.plan)
            self.conflicts = list(conflicts) if isinstance(conflicts, (list, tuple)) else None
        except Exception as error:
            self.conflicts = None
            self.conflict_var.set("Could not check what else is placed here: %s" % error)
            return
        self.conflict_var.set(conflicts_text(self.conflicts))

    def find_free_spot(self):
        result = self._guard(self.editor.free_spot)
        if result is None:
            return None
        moved, details = result
        if moved:
            center = self.editor.plan["placement"]["center"]
            self.set_status("Moved the line's centre to X %s, Y %s (Creation Kit coordinates). Ctrl+Z undoes it." % (
                format_value(center[0]), format_value(center[1])))
        else:
            self.set_status("This spot is already free; nothing moved.")
        self.after_plan_change()
        self.refresh_conflicts(force=True)
        return details

    def setup_everything(self, install=False, playtest=False):
        if self.busy():
            return False
        if not self.save():
            self.set_status("Save the plan first; setup works from the saved file.")
            return False
        try:
            setup = self.setup
        except Exception as error:
            self.dialogs.error(TITLE, "The setup module could not be loaded: %s" % error)
            return False
        if playtest or install:
            status = self.refresh_status()
            if status.get("game_running"):
                self._game_running_message()
                return False
        path = str(self.plan_path)
        self.stop_event = threading.Event()
        stop = self.stop_event
        if playtest:
            if _setup_takes_playtest(setup):
                work = lambda emit: setup.setup(path, emit=emit, install=True, stop=stop, playtest=True)  # noqa: E731
            else:
                def work(emit):
                    result = setup.setup(path, emit=emit, install=True, stop=stop)
                    if isinstance(result, dict):
                        result["playtest"] = setup.playtest(path, emit=emit, stop=stop)
                    return result
            label = "Install and test in game"
        else:
            work = lambda emit: setup.setup(path, emit=emit, install=install, stop=stop)  # noqa: E731
            label = "Set up and install" if install else "Set everything up"
        return self._start(label, work, self._setup_done)

    def _game_running_message(self):
        message = "Fallout 4 is running. Close the game first, then press the button again."
        self.set_status(message)
        self.dialogs.error(TITLE, message)

    def run_action(self, key):
        if key == "setup":
            return self.setup_everything(install=False)
        if key == "install":
            return self.setup_everything(install=True)
        if key == "install_test":
            return self.setup_everything(install=True, playtest=True)
        if key == "playtest":
            return self.playtest()
        if key == "uninstall":
            return self.uninstall()
        return False

    def primary(self):
        key, _label = primary_action(self.status_data or self.fallback_status(), self.editor.dirty)
        return self.run_action(key)

    def playtest(self):
        if self.busy() or not self.plan_path:
            return False
        status = self.refresh_status()
        if status.get("game_running"):
            self._game_running_message()
            return False
        if not status.get("installed"):
            self.set_status("Install the line first: choose Set up and install, or press the main button.")
            return False
        path = str(self.plan_path)
        self.stop_event = threading.Event()
        stop = self.stop_event
        return self._start("Test in game", lambda emit: self.setup.playtest(path, emit=emit, stop=stop), self._playtest_done)

    def uninstall(self):
        if self.busy() or not self.plan_path:
            return False
        if not self.dialogs.confirm(TITLE, "Remove this line's last installation from the game?"):
            return False
        path = str(self.plan_path)
        self.stop_event = None
        return self._start("Remove from game", lambda emit: self.setup.uninstall(path, emit=emit), self._uninstall_done)

    def scan_blend(self):
        if not self.feature("scan_blend"):
            self.set_status(NEEDS_NEWER % "scan_blend")
            return False
        if self.busy():
            return False
        source = str(get_path(self.editor.plan, ("train", "source"), "") or "").strip()
        if not source:
            self.dialogs.error(TITLE, "Choose the train's .blend file first (the ... button next to Source .blend).")
            return False
        if not Path(source).is_file():
            self.dialogs.error(TITLE, "The .blend file was not found:\n%s" % source)
            return False
        self.stop_event = None
        model = self.model
        return self._start("Scan .blend", lambda emit: model.scan_blend(source, emit=emit), self._scan_done,
                           plain_errors=(ValueError, OSError))

    def cancel(self):
        if self.stop_event is not None and self.busy():
            self.stop_event.set()
            self.log_line("Cancelling after the current step...")
            self.set_status("Cancelling after the current step...")

    def _start(self, label, work, done, plain_errors=()):
        self.monitor = None
        self.monitor_plan = copy.deepcopy(self.editor.plan)
        self.monitor_table.delete(*self.monitor_table.get_children())
        events = self.events
        error_type = getattr(self._setup, "SetupError", None)
        plain = tuple(plain_errors) + ((error_type,) if isinstance(error_type, type) else ())

        def emit(line):
            events.put(('monitor',line) if isinstance(line,dict) and 'monitor' in line else ('log',str(line)))

        def job():
            try:
                result = work(emit)
                events.put(("done", label, done, result))
            except Exception as error:
                if plain and isinstance(error, plain):
                    events.put(("failed", label, str(error)))
                else:
                    events.put(("crash", label, error, traceback.format_exc()))
            finally:
                events.put(("idle",))

        self.log_line("== %s ==" % label, "ok")
        self.set_status("%s... (Cancel stops after the current step)" % label if self.stop_event is not None else "%s..." % label)
        self.worker = threading.Thread(target=job, daemon=True, name="route-planner")
        self._set_running(True)
        self.worker.start()
        return True

    def _set_running(self, running):
        state = "disabled" if running else "normal"
        for button in self.file_buttons + [self.primary_button, self.more_button, self.scan_button]:
            button.configure(state=state)
        self.cancel_button.configure(state="normal" if running and self.stop_event is not None else "disabled")
        if not running:
            if not self.feature("scan_blend"):
                self.scan_button.configure(state="disabled")
            self.refresh_status()

    def process_events(self):
        """Handle everything the worker queued (called by the poll loop; tests call it directly)."""
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == 'monitor':
                self.monitor = event[1]['monitor']
                row=self.monitor
                self.log_line('Monitor: %s station %s, relative delay %+.1f s (buffered log)' % (row['kind'],row['station']+1,row['delay_s']),'report')
                table=getattr(self,'monitor_table',None)
                if table is not None:
                    table.insert('', 'end', values=(row['kind'],row['station']+1 if row['station']>=0 else '-',round(row['phase_s'],2),
                        round(row['dispatch_lag_s'],3) if 'dispatch_lag_s' in row else '-'))
                    children=table.get_children()
                    if len(children)>200:table.delete(*children[:-200])
                    table.see(table.get_children()[-1])
                self.redraw()
            elif kind == "log":
                self.log_line(event[1])
            elif kind == "done":
                _, label, done, result = event
                self.log_line("%s finished." % label, "ok")
                try:
                    done(result)
                except Exception as error:  # never let a strange result kill the window
                    self.log_line("Could not show the result: %s" % error, "error")
            elif kind == "failed":
                _, label, message = event
                self.log_line("%s stopped: %s" % (label, message), "error")
                self.set_status("%s stopped: %s" % (label, message))
                self.dialogs.error(label, message)
            elif kind == "crash":
                _, label, error, trace = event
                for line in trace.rstrip().splitlines():
                    self.log_line(line, "error")
                last = ("%s: %s" % (type(error).__name__, error)).strip()
                self.set_status("%s failed: %s (see log)" % (label, last))
                self.dialogs.error(label, "%s\n\nSee the log for details." % last)
            elif kind == "idle":
                self.worker = None
                self.stop_event = None
                self._set_running(False)

    def _poll(self):
        if self.closing:
            return
        self.process_events()
        if self.monitor and self.busy() and not self.drag:self.redraw()
        self.poll_ticks += 1
        if self.poll_ticks % 50 == 0 and not self.busy() and not self.drag:
            self.refresh_status()  # notices the game starting/stopping and builds made elsewhere
        try:
            self.poll_job = self.root.after(100, self._poll)
        except tk.TclError:
            pass

    def _setup_done(self, result):
        self.last_result = result if isinstance(result, dict) else {}
        r = self.last_result
        lines = []
        for key, label in (("plugin", "Plugin"), ("manifest", "Build manifest"), ("project", "Project"), ("receipt", "Install receipt")):
            if r.get(key):
                lines.append("%s: %s" % (label, r[key]))
        for key, value in (r.get("operations") or {}).items():
            lines.append("Operations %s: %s" % (key, value))
        lines.append("Installed into the game: %s" % ("yes" if r.get("installed") else "no"))
        teleport = r.get("teleport") or {}
        if teleport.get("cell"):
            lines.append("In game: coc %s%s" % (teleport["cell"], ("  (or bat %s)" % teleport["bat"]) if teleport.get("bat") else ""))
        for line in lines:
            self.log_line(line)
        for message in r.get("warnings") or []:
            self.log_line("Warning: %s" % message)
        for message in r.get("errors") or []:
            self.log_line("Error: %s" % message, "error")
        if "playtest" in r:
            self._report_playtest(r.get("playtest"))
            return
        self.set_status("Setup finished%s." % (" and installed" if r.get("installed") else ""))
        next_step = ("Next: press \"Test in game again\" to watch it." if r.get("installed")
                     else "Next: press \"Install and test in game\".")
        self.dialogs.info("Set everything up", "Done.\n\n" + "\n".join(lines[:8]) + "\n\n" + next_step)

    def _report_playtest(self, result):
        report = result.get("report") if isinstance(result, dict) else None
        self.log_line("Game test result:", "ok")
        crashed = isinstance(report, dict) and report.get("crashed")
        for line in playtest_summary(report):
            self.log_line(line, "error" if crashed or line.startswith("  - ") else "report")
        if isinstance(report, dict):
            ok = not report.get("errors") and not crashed and (report.get("departures") or 0) > 0
            self.set_status("Game test finished: %s." % ("trains ran without problems" if ok else "see the log for what went wrong"))
        else:
            self.set_status("Game test session finished.")

    def _playtest_done(self, result):
        if isinstance(result, dict):
            for key, value in result.items():
                if key != "report":
                    self.log_line("%s: %s" % (key, value))
        self._report_playtest(result)

    def _uninstall_done(self, _result):
        self.set_status("Removed from the game.")
        if self.last_result:
            self.last_result["installed"] = False

    def _scan_done(self, result):
        if not isinstance(result, dict):
            self.dialogs.error(TITLE, "The scan did not return a list of parts.")
            return
        meshes = [m for m in result.get("meshes") or [] if isinstance(m, dict)]
        roles = result.get("roles") or {}
        self.log_line("Found %d part%s in the .blend." % (len(meshes), "" if len(meshes) == 1 else "s"))
        for role, label in (("body", "Body"), ("doors", "Doors"), ("wheels", "Wheels")):
            self.log_line("  %s: %s" % (label, ", ".join(roles.get(role) or []) or "(none guessed)"))
        if is_number(result.get("car_length_m")):
            self.log_line("  Car length: %.1f m" % result["car_length_m"])
        choice = self.dialogs.pick_meshes(result)
        if not choice:
            self.set_status("Scan finished; nothing was changed.")
            return
        if self._guard(self.editor.apply_scan, result, choice.get("roles"), choice.get("car_length_m")):
            self.set_status("Train parts filled in from the .blend. Ctrl+Z undoes it.")
        else:
            self.set_status("The train parts were already set like that.")
        self.after_plan_change()

    # -- links ----------------------------------------------------------
    def build_folder(self):
        r = self.last_result or {}
        if r.get("manifest"):
            return Path(r["manifest"]).parent
        folder = (self.status_data or {}).get("build_folder")
        if folder and Path(folder).is_dir():
            return Path(folder)
        if self.plan_path:
            try:
                output = self.model.to_project(self.editor.plan, str(self.plan_path)).get("output")
                if output and Path(output).is_dir():
                    return Path(output)
            except Exception:
                return None
        return None

    def link_path(self, key):
        if key == "build":
            return self.build_folder()
        operations = (self.last_result or {}).get("operations") or {}
        if key == "report":
            found = pick_path(operations, ("report",), (".html", ".md", ".txt", ".json"))
        else:
            found = pick_path(operations, ("route-plan", "route_plan", "track", "plan"), (".svg", ".png", ".html"))
        if found:
            return Path(found)
        folder = self.build_folder()
        if folder and folder.is_dir():
            names = {"report": ("operations-report.html", "operations-report.md"), "track": ("route-plan.svg",)}[key]
            for name in names:
                for candidate in folder.rglob(name):
                    return candidate
        return None

    def open_link(self, key):
        path = self.link_path(key)
        if path is None or not Path(path).exists():
            self.dialogs.error(TITLE, "Nothing to open yet. Run Set everything up first.")
            return
        open_with_system(path)

    def action_state(self, label):
        """State ("normal"/"disabled") of an entry in the main button's arrow menu."""
        return str(self.action_menu.entrycget(self.action_items[label], "state"))

    def update_action_states(self):
        if self.busy():
            return
        status = self.status_data or self.fallback_status()
        dirty = self.editor.dirty
        key, label = primary_action(status, dirty)
        self.primary_key = key
        running = bool(status.get("game_running"))
        installed = bool(status.get("installed"))
        self.primary_button.configure(text=label, state="disabled" if running and key != "setup" else "normal")
        self.tip(self.primary_button, ("Fallout 4 is running; close it first." if running and key != "setup" else PRIMARY_TIPS[key]))
        menu = self.action_menu
        has_plan = self.plan_path is not None
        menu.entryconfigure(self.action_items["Set up only"], state="normal")
        menu.entryconfigure(self.action_items["Set up and install"], state="disabled" if running else "normal")
        menu.entryconfigure(self.action_items["Test in game"], state="normal" if has_plan and installed and not running else "disabled")
        menu.entryconfigure(self.action_items["Remove from game"], state="normal" if has_plan and installed and not running else "disabled")
        for (name, on), widget in zip(status_badges(status, dirty), (self.badge_labels[n] for n in ("Saved", "Built", "Staged", "Installed"))):
            widget.configure(text=("✓ " if on else "○ ") + name, foreground="#1b6e20" if on else "#999")
        notices = []
        if running:
            notices.append("Fallout 4 is running")
        if status.get("built") and (status.get("stale") or dirty):
            notices.append("Plan changed since the last build")
        self.notice_label.configure(text="  ·  ".join(notices))
        built = bool(status.get("built")) or self.last_result is not None or self.build_folder() is not None
        for link, button in self.link_buttons.items():
            button.configure(state="normal" if built and self.link_path(link) is not None else "disabled")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    root = tk.Tk()
    try:
        Planner(root, plan_path=argv[0] if argv else None, quick_start=True)
    except ImportError as error:
        root.withdraw()
        messagebox.showerror(TITLE, "The route planner needs route_plan.py beside it.\n%s" % error)
        root.destroy()
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
