"""Draw the two-frame stick figures shown in the app.

Original artwork generated from joint angles; no third-party images.
Run from the project root (needs Pillow):  python scripts/draw_exercises.py
Writes assets/exercises/<id>_1.png, <id>_2.png and src/constants/exercise-images.ts.

Angles are in degrees: 0 points down, 90 right, 180 up, -90 left.
"""

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "exercises"
WIDTH, HEIGHT, UNIT, SS = 400, 300, 4.4, 3  # output size, pixels per unit, supersampling
FLOOR = 62.0  # floor line in units from the top
BG, NEAR, FAR, PROP, LINE = "#182333", "#F3F7FA", "#6E849E", "#69D3CC", "#3A4D66"
TORSO, NECK, UPPER, FORE, THIGH, SHIN, FOOT, HEAD = 17, 6, 9.5, 9, 12.5, 12.5, 4.5, 4.2


def step(point, angle, length):
    radians = math.radians(angle)
    return (point[0] + length * math.sin(radians), point[1] + length * math.cos(radians))


class Pose:
    def __init__(self, t=180, a=(8, 6), a2=None, l=(0, 0), l2=None, h=None, f=90, f2=None,
                 front=False, bend=0, lift=0, props=(), anchor="ankle", arrows=()):
        self.t, self.a, self.a2, self.l, self.l2 = t, a, a2, l, l2
        self.h, self.f, self.f2, self.front, self.bend = h, f, f2, front, bend
        self.lift, self.props, self.anchor, self.arrows = lift, props, anchor, arrows

    def joints(self):
        hip = (0.0, 0.0)
        sh = step(hip, self.t, TORSO)
        head = step(sh, self.t if self.h is None else self.h, NECK)
        a2 = self.a2 or ((-self.a[0], -self.a[1]) if self.front else self.a)
        l2 = self.l2 or ((-self.l[0], -self.l[1]) if self.front else self.l)
        f2 = self.f2 if self.f2 is not None else (-90 if self.front else self.f)
        spread_s, spread_h = (4.6, 3.0) if self.front else (0.0, 0.0)
        result = {"hip": hip, "sh": sh, "head": head}
        for suffix, arm, leg, foot, side in (("", self.a, self.l, self.f, 1), ("2", a2, l2, f2, -1)):
            shoulder = (sh[0] + side * spread_s, sh[1])
            pelvis = (hip[0] + side * spread_h, hip[1])
            elbow = step(shoulder, arm[0], UPPER)
            hand = step(elbow, arm[1], FORE)
            knee = step(pelvis, leg[0], THIGH)
            ankle = step(knee, leg[1], SHIN)
            toe = step(ankle, foot, FOOT if not self.front else FOOT * 0.6)
            result.update({f"shoulder{suffix}": shoulder, f"pelvis{suffix}": pelvis, f"el{suffix}": elbow,
                           f"hand{suffix}": hand, f"knee{suffix}": knee, f"ankle{suffix}": ankle,
                           f"toe{suffix}": toe})
        return result


def place(frames):
    """Put both frames on the floor, keep the anchor joint still and centre them."""
    everything = [pose.joints() for pose in frames]
    hanging = any(item[0] == "bar" for item in frames[0].props)
    if hanging:  # the hands stay on the bar at the same height in both frames
        bar = FLOOR - 1 - max(max(p[1] for p in joints.values()) - joints["hand"][1] + pose.lift
                              for pose, joints in zip(frames, everything))
    placed = []
    for pose, joints in zip(frames, everything):
        lowest = max(point[1] for name, point in joints.items() if name != "head")
        lowest = max(lowest, joints["head"][1] + HEAD)
        dy = bar - joints["hand"][1] if hanging else FLOOR - lowest - pose.lift
        dx = -joints[pose.anchor][0]
        placed.append({name: (x + dx, y + dy) for name, (x, y) in joints.items()})
    xs = [p[0] for joints in placed for p in joints.values()]
    centre = (min(xs) + max(xs)) / 2
    top = min(min(min(p[1] for p in joints.values()), joints["head"][1] - HEAD) for joints in placed)
    scale = min(1.0, (FLOOR - 4) / (FLOOR - top))  # keep tall poses inside the picture
    return [{name: (WIDTH / UNIT / 2 + (x - centre) * scale, FLOOR + (y - FLOOR) * scale)
             for name, (x, y) in joints.items()} for joints in placed]


class Canvas:
    def __init__(self):
        self.image = Image.new("RGB", (WIDTH * SS, HEIGHT * SS), BG)
        self.draw = ImageDraw.Draw(self.image)

    def px(self, point):
        return (point[0] * UNIT * SS, point[1] * UNIT * SS)

    def line(self, points, color, width=2.4):
        pixels = [self.px(p) for p in points]
        size = int(width * UNIT * SS)
        self.draw.line(pixels, fill=color, width=size, joint="curve")
        for x, y in (pixels[0], pixels[-1]):
            self.draw.ellipse((x - size / 2, y - size / 2, x + size / 2, y + size / 2), fill=color)

    def circle(self, center, radius, fill=None, outline=None, width=1.2):
        x, y = self.px(center)
        r = radius * UNIT * SS
        self.draw.ellipse((x - r, y - r, x + r, y + r), fill=fill, outline=outline, width=int(width * UNIT * SS))

    def box(self, left, top, right, bottom, color=LINE):
        self.draw.rounded_rectangle((*self.px((left, top)), *self.px((right, bottom))), radius=2 * SS * UNIT, fill=color)

    def done(self):
        return self.image.resize((WIDTH, HEIGHT), Image.LANCZOS)


def prop(canvas, item, joints, frame):
    kind, *args = item
    if kind == "db":  # dumbbell held in each named hand
        for name in args:
            x, y = joints[name]
            canvas.line([(x - 3, y), (x + 3, y)], PROP, 1.2)
            canvas.line([(x - 3, y - 1.8), (x - 3, y + 1.8)], PROP, 1.8)
            canvas.line([(x + 3, y - 1.8), (x + 3, y + 1.8)], PROP, 1.8)
    elif kind == "kb":
        x, y = joints[args[0]]
        canvas.circle((x, y + 1.2), 2.2, outline=PROP, width=1.0)
        canvas.circle((x, y + 4.8), 3.3, fill=PROP)
    elif kind == "band":  # straight segments between joints
        canvas.line([joints[name] for name in args], PROP, 0.8)
    elif kind == "bench":  # a seat or step whose top is under a joint
        name, left, right = args[:3]
        x, y = joints[name]
        top = y + (args[3] if len(args) > 3 else 1.6)
        canvas.box(x + left, top, x + right, top + 3)
        for leg in (x + left + 1, x + right - 2.5):
            canvas.box(leg, top + 2, leg + 1.5, FLOOR + 1)
    elif kind == "wall":
        name, offset = args
        x = joints[name][0] + offset
        canvas.box(x, 6, x + 3, FLOOR + 1)
    elif kind == "bar":
        x, y = joints["hand"]
        canvas.line([(x - 22, y), (x + 22, y)], PROP, 1.6)
    elif kind == "rope":
        hx, hy = joints["hand"]
        h2x, h2y = joints["hand2"]
        dip = FLOOR - 0.5 if frame == 0 else joints["head"][1] - HEAD - 5
        mid = (hx + h2x) / 2
        points = []
        for i in range(21):
            u = i / 20
            control_y = 2 * dip - (hy + h2y) / 2
            x = (1 - u) ** 2 * h2x + 2 * (1 - u) * u * mid + u ** 2 * hx
            x += math.sin(math.pi * u) * (hx - h2x) * (u - 0.5) * 0.9
            y = (1 - u) ** 2 * h2y + 2 * (1 - u) * u * control_y + u ** 2 * hy
            points.append((x, y))
        canvas.line(points, PROP, 0.7)


def arrow(canvas, center, radius, start, end):
    """Curved motion arrow; angles use the same convention as the body."""
    points = [step(center, start + (end - start) * i / 16, radius) for i in range(17)]
    canvas.line(points, PROP, 0.8)
    tip, before = points[-1], points[-3]
    direction = math.atan2(tip[1] - before[1], tip[0] - before[0])
    for turn in (2.5, -2.5):
        canvas.line([tip, (tip[0] + 3 * math.cos(direction + turn), tip[1] + 3 * math.sin(direction + turn))], PROP, 0.8)


def render(pose, joints, frame):
    canvas = Canvas()
    canvas.line([(3, FLOOR + 1.6), (WIDTH / UNIT - 3, FLOOR + 1.6)], LINE, 0.9)
    for item in pose.props:
        if item[0] in ("bench", "wall"):
            prop(canvas, item, joints, frame)
    far_color = NEAR if pose.front else FAR
    for chain in (("pelvis2", "knee2", "ankle2", "toe2"), ("shoulder2", "el2", "hand2")):
        canvas.line([joints[name] for name in chain], far_color)
    if pose.front:
        canvas.line([joints["shoulder2"], joints["shoulder"]], NEAR)
        canvas.line([joints["pelvis2"], joints["pelvis"]], NEAR)
    hip, sh = joints["hip"], joints["sh"]
    if pose.bend:
        length = math.dist(hip, sh) or 1
        normal = ((sh[1] - hip[1]) / length, -(sh[0] - hip[0]) / length)
        control = ((hip[0] + sh[0]) / 2 + normal[0] * pose.bend, (hip[1] + sh[1]) / 2 + normal[1] * pose.bend)
        canvas.line([tuple((1 - u) ** 2 * hip[i] + 2 * (1 - u) * u * control[i] + u ** 2 * sh[i] for i in (0, 1))
                     for u in (n / 12 for n in range(13))], NEAR, 3.0)
    else:
        canvas.line([hip, sh], NEAR, 3.0)
    canvas.line([sh, joints["head"]], NEAR, 1.8)
    for chain in (("pelvis", "knee", "ankle", "toe"), ("shoulder", "el", "hand")):
        canvas.line([joints[name] for name in chain], NEAR)
    canvas.circle(joints["head"], HEAD, fill=NEAR)
    for item in pose.props:
        if item[0] not in ("bench", "wall"):
            prop(canvas, item, joints, frame)
    for name, radius, start, end in pose.arrows:
        arrow(canvas, joints[name], radius, start, end)
    return canvas.done()


# ---------------------------------------------------------------------------
# Poses
# ---------------------------------------------------------------------------
P = Pose


def V(**kw):  # front view, hips as the fixed point
    return Pose(front=True, anchor="hip", **kw)


def S(**kw):  # lying on the back, head to the left
    return Pose(**{"t": -90, "a": (90, 90), "l": (135, 45), "anchor": "sh", **kw})


def R(**kw):  # lying face down, head to the right
    return Pose(**{"t": 90, "a": (-90, -90), "l": (-90, -90), "f": -90, "anchor": "hip", **kw})


def Q(**kw):  # hands and knees
    return Pose(**{"t": 110, "a": (0, 0), "l": (0, -90), "h": 100, "f": -90, "anchor": "knee", **kw})


def plank(t=109.5, **kw):
    return Pose(**{"t": t, "a": (0, 0), "l": (-(t - 180 + 180) + 39, -(t - 180 + 180) + 39), "f": 10,
                   "anchor": "toe", **kw})


def stand(**kw):
    return Pose(**{"a": (8, 6), **kw})


HOLD = dict(t=180, l=(88, 0), a=(20, 80), anchor="hip")  # sitting on a chair
DBS = ("db", "hand", "hand2")

POSES = {
    "bodyweight_squat": [stand(), P(t=150, a=(90, 92), l=(78, -32))],
    "reverse_lunge": [stand(), P(a=(10, 8), l=(78, 0), l2=(-22, -86), f2=0)],
    "lateral_lunge": [V(a=(12, -45), l=(10, 8)), V(a=(12, -45), l=(68, 0), l2=(-52, -52))],
    "glute_bridge": [S(), S(t=-65, l=(100, 39))],
    "single_leg_bridge": [S(l2=(115, 115)), S(t=-65, l=(100, 39), l2=(112, 112))],
    "standing_calf_raise": [stand(anchor="toe"), stand(f=38, anchor="toe", lift=0)],
    "wall_push_up": [P(t=165, a=(70, 100), l=(-18, -18), props=(("wall", "hand", 1),)),
                     P(t=150, a=(20, 130), l=(-28, -28), props=(("wall", "hand", 1),))],
    "floor_push_up": [P(t=109, a=(0, 0), l=(-71, -71), f=10, anchor="toe"),
                      P(t=93, a=(-75, 68), l=(-87, -87), f=10, anchor="toe")],
    "bird_dog": [Q(), Q(a2=(92, 92), l2=(-84, -84))],
    "dead_bug": [S(a=(180, 180), l=(180, 90)), S(a=(180, 180), a2=(-105, -105), l=(180, 90), l2=(108, 108))],
    "forearm_plank": [P(t=88, a=(0, 90), l=(-12, -90), f=-90, anchor="el"),
                      P(t=97, a=(0, 90), l=(-83, -83), f=10, anchor="el")],
    "side_plank": [P(t=122, a=(0, 90), a2=(-70, 60), l=(-90, -90), anchor="el"),
                   P(t=106, a=(0, 90), a2=(178, 178), l=(-75, -75), anchor="el")],
    "prone_back_extension": [R(), R(t=114, h=108, a=(-78, -82), l=(-95, -95))],
    "standing_knee_drive": [P(a=(120, 150), l=(12, 6), l2=(-26, -26)), P(a=(30, 95), l=(2, 2), l2=(105, -5))],
    "mountain_climber": [P(t=109, a=(0, 0), l=(-71, -71), f=10, anchor="hand"),
                         P(t=106, a=(0, 0), l=(-73, -73), l2=(62, -62), f=10, anchor="hand")],
    "jumping_jack": [V(a=(8, 4), l=(3, 3)), V(a=(150, 168), l=(24, 24), lift=2)],
    "high_knee_run": [P(a=(-35, 55), a2=(40, 125), l=(95, -5), l2=(0, 0)),
                      P(a=(40, 125), a2=(-35, 55), l=(0, 0), l2=(95, -5))],
    "march_in_place": [P(a=(-20, 30), a2=(25, 80), l=(62, 0), l2=(0, 0)),
                       P(a=(25, 80), a2=(-20, 30), l=(0, 0), l2=(62, 0))],
    "skater_step": [V(t=168, a=(70, 20), a2=(-45, -20), l=(28, -4), l2=(30, 50)),
                    V(t=192, a=(45, 20), a2=(-70, -20), l=(-30, -50), l2=(-28, 4))],
    "bear_crawl": [Q(t=104, l=(24, -76), f=10), Q(t=104, l=(52, -52), l2=(8, -88), a2=(34, 24), f=10)],
    "hip_flexor_stretch": [P(a=(30, -5), l=(86, 0), l2=(-8, -90), f2=-90),
                           P(a=(30, -5), l=(100, -16), l2=(-36, -90), f2=-90)],
    "cat_cow": [Q(bend=6, h=62), Q(bend=-4.5, h=135)],
    "thoracic_rotation": [Q(a2=(55, -110), arrows=(("sh", 12, 40, 150),)),
                          Q(a2=(165, -110), arrows=(("sh", 12, 60, 165),))],
    "seated_hamstring_stretch": [P(t=178, l=(86, 70), l2=(88, 0), a=(20, 70), anchor="hip",
                                   props=(("bench", "hip", -7, 6),)),
                                 P(t=140, l=(86, 70), l2=(88, 0), a=(45, 65), anchor="hip",
                                   props=(("bench", "hip", -7, 6),))],
    "standing_calf_stretch": [P(a=(75, 100), l=(15, 0), l2=(-15, -15), props=(("wall", "hand", 1),)),
                              P(t=160, a=(80, 100), l=(40, -8), l2=(-32, -32), props=(("wall", "hand", 1),))],
    "standing_quad_stretch": [stand(a=(75, 95), a2=(-10, -20), l2=(-5, -100), props=(("wall", "hand", 1),)),
                              stand(a=(75, 95), a2=(-22, -35), l2=(-8, -155), props=(("wall", "hand", 1),))],
    "shoulder_circles": [V(a=(10, 6), arrows=(("shoulder", 6, 20, 290), ("shoulder2", 6, -20, -290))),
                         V(a=(28, 12), h=180, arrows=(("shoulder", 6, 200, 470), ("shoulder2", 6, -200, -470)))],
    "hip_circles": [V(t=170, a=(55, -55), l=(12, 6), arrows=(("hip", 9, -60, 60),)),
                    V(t=190, a=(55, -55), l=(12, 6), arrows=(("hip", 9, 60, -60),))],
    "single_leg_balance": [V(a=(45, 60), l=(2, 0), l2=(-2, -2)), V(a=(70, 85), l=(2, 0), l2=(-22, 30))],
    "chair_step_up": [P(t=172, l=(75, -5), l2=(0, 0), anchor="ankle2", props=(("bench", "ankle", -4, 8),)),
                      P(a=(20, 10), l=(0, 0), l2=(35, -40), lift=11, anchor="ankle", props=(("bench", "ankle", -4, 8),))],
    "dumbbell_goblet_squat": [stand(a=(30, 150), props=(("db", "hand"),)),
                              P(t=157, a=(35, 150), l=(80, -30), props=(("db", "hand"),))],
    "dumbbell_romanian_deadlift": [stand(a=(5, 5), props=(DBS,)), P(t=105, a=(0, 0), l=(22, -10), props=(DBS,))],
    "dumbbell_bent_over_row": [P(t=112, a=(0, 0), l=(32, -16), props=(DBS,)),
                               P(t=112, a=(-70, 10), l=(32, -16), props=(DBS,))],
    "dumbbell_floor_press": [S(a=(95, 180), props=(DBS,)), S(a=(180, 180), props=(DBS,))],
    "dumbbell_overhead_press": [V(a=(78, 180), props=(DBS,)), V(a=(172, 180), props=(DBS,))],
    "dumbbell_reverse_lunge": [stand(a=(3, 3), props=(DBS,)),
                               P(a=(3, 3), l=(78, 0), l2=(-22, -86), f2=0, props=(DBS,))],
    "dumbbell_biceps_curl": [stand(a=(3, 5), props=(DBS,)), stand(a=(5, 155), props=(DBS,))],
    "dumbbell_triceps_extension": [stand(a=(158, 176), props=(("db", "hand"),)),
                                   stand(a=(155, -55), props=(("db", "hand"),))],
    "dumbbell_farmer_carry": [P(a=(3, 3), l=(22, 6), l2=(-20, -30), props=(DBS,)),
                              P(a=(3, 3), l=(-20, -30), l2=(22, 6), props=(DBS,))],
    "dumbbell_bench_press": [S(a=(75, 178), l=(95, 5), lift=12, props=(("bench", "hip", -28, 4), DBS)),
                             S(a=(180, 180), l=(95, 5), lift=12, props=(("bench", "hip", -28, 4), DBS))],
    "band_seated_row": [P(t=180, a=(70, 95), l=(92, 90), f=170, anchor="hip", props=(("band", "toe", "hand"),)),
                        P(t=184, a=(-35, 80), l=(92, 90), f=170, anchor="hip", props=(("band", "toe", "hand"),))],
    "band_pull_apart": [V(a=(40, -70), props=(("band", "hand2", "hand"),)),
                        V(a=(95, 92), props=(("band", "hand2", "hand"),))],
    "band_lateral_walk": [V(a=(35, -40), l=(14, -2), props=(("band", "knee2", "knee"),)),
                          V(a=(35, -40), l=(36, 2), l2=(-14, 2), props=(("band", "knee2", "knee"),))],
    "band_good_morning": [stand(a=(25, 165), props=(("band", "ankle", "sh"),)),
                          P(t=108, a=(95, -105), l=(18, -8), props=(("band", "ankle", "sh"),))],
    "band_biceps_curl": [stand(a=(3, 8), props=(("band", "ankle", "hand"),)),
                         stand(a=(5, 150), props=(("band", "ankle", "hand"),))],
    "kettlebell_deadlift": [P(t=125, a=(-8, -8), l=(62, -28), props=(("kb", "hand"),)),
                            stand(a=(5, 5), props=(("kb", "hand"),))],
    "kettlebell_swing": [P(t=120, a=(-30, -30), l=(50, -22), props=(("kb", "hand"),)),
                         stand(a=(88, 90), props=(("kb", "hand"),))],
    "kettlebell_suitcase_carry": [P(a=(3, 3), a2=(-20, 10), l=(22, 6), l2=(-20, -30), props=(("kb", "hand"),)),
                                  P(a=(3, 3), a2=(20, 45), l=(-20, -30), l2=(22, 6), props=(("kb", "hand"),))],
    "rope_basic_skip": [V(a=(28, 75), l=(3, 3), lift=4, props=(("rope",),)),
                        V(a=(28, 75), l=(3, 3), props=(("rope",),))],
    "rope_alternate_step": [V(a=(28, 75), l=(3, 3), l2=(-28, 4), props=(("rope",),)),
                            V(a=(28, 75), l=(28, -4), l2=(-3, -3), props=(("rope",),))],
    "pull_up": [P(a=(178, 182), l=(20, -60), anchor="hand", props=(("bar",),)),
                P(a=(55, 172), l=(20, -55), anchor="hand", props=(("bar",),))],
    "hanging_knee_raise": [P(a=(178, 182), l=(6, -10), anchor="hand", props=(("bar",),)),
                           P(a=(178, 182), l=(100, -5), anchor="hand", props=(("bar",),))],
    "band_assisted_pull_up": [P(a=(178, 182), l=(15, -60), l2=(5, -40), anchor="hand",
                                props=(("bar",), ("band", "hand", "ankle"))),
                              P(a=(55, 172), l=(20, -60), l2=(5, -40), anchor="hand",
                                props=(("bar",), ("band", "hand", "ankle")))],
    # Added exercises
    "clamshell": [S(a=(-90, -90), l=(118, 62), l2=(118, 62)), S(a=(-90, -90), l=(152, 38), l2=(118, 62))],
    "side_lying_leg_raise": [S(a=(-90, -90), l=(90, 90), l2=(90, 90)), S(a=(-90, -90), l=(128, 128), l2=(90, 90))],
    "straight_leg_raise": [S(l=(90, 90), l2=(135, 45)), S(l=(135, 135), l2=(135, 45))],
    "standing_hip_extension": [stand(a=(75, 95), a2=(-5, -5), props=(("wall", "hand", 1),)),
                               stand(t=170, a=(75, 95), a2=(-5, -5), l2=(-38, -38), props=(("wall", "hand", 1),))],
    "standing_side_leg_raise": [V(a=(75, 90), a2=(-10, -6), l=(2, 2)),
                                V(a=(75, 90), a2=(-10, -6), l=(2, 2), l2=(-42, -42))],
    "wall_sit": [P(t=180, a=(20, 40), l=(48, -18), anchor="ankle", props=(("wall", "hip", -4.5),)),
                 P(t=180, a=(75, 92), l=(88, 0), anchor="ankle", props=(("wall", "hip", -4.5),))],
    "seated_calf_raise": [P(**HOLD, props=(("bench", "hip", -7, 6),)),
                          P(**{**HOLD, "l": (102, -4)}, f=38, props=(("bench", "hip", -7, 6),))],
    "incline_push_up": [P(t=132, a=(8, 8), l=(-48, -48), f=10, anchor="toe", props=(("bench", "hand", -3, 9),)),
                        P(t=118, a=(-68, 52), l=(-62, -62), f=10, anchor="toe", props=(("bench", "hand", -3, 9),))],
    "knee_push_up": [P(t=118, a=(0, 0), l=(-55, -100), f=-90, anchor="knee"),
                     P(t=98, a=(-70, 66), l=(-72, -105), f=-90, anchor="knee")],
    "pike_push_up": [P(t=52, a=(38, 38), l=(-38, -38), f=60, anchor="toe"),
                     P(t=62, a=(-22, 68), l=(-32, -32), f=60, anchor="toe")],
    "prone_y_raise": [R(a=(90, 90)), R(t=100, a=(112, 112))],
    "prone_w_raise": [R(a=(90, 90)), R(t=100, a=(-55, 85))],
    "scapular_squeeze": [V(a=(25, -15)), V(a=(72, 172), arrows=(("sh", 9, 70, 20), ("sh", 9, -70, -20)))],
    "arm_circles": [V(a=(92, 92), arrows=(("hand", 5, 20, 300), ("hand2", 5, -20, -300))),
                    V(a=(104, 104), arrows=(("hand", 5, 200, 480), ("hand2", 5, -200, -480)))],
    "chair_triceps_dip": [P(a=(-18, -5), l=(75, 25), lift=3, anchor="hand", props=(("bench", "hand", -8, 3),)),
                          P(a=(-85, 5), l=(100, 40), anchor="hand", props=(("bench", "hand", -8, 3),))],
    "dumbbell_lateral_raise": [V(a=(10, 6), props=(DBS,)), V(a=(90, 92), props=(DBS,))],
    "dumbbell_hammer_curl": [stand(a=(3, 5), props=(DBS,)), stand(a=(12, 140), props=(DBS,))],
    "band_chest_press": [P(a=(-55, 95), l=(8, 0), l2=(-8, -8), props=(("band", "sh", "hand"),)),
                         P(a=(88, 92), l=(8, 0), l2=(-8, -8), props=(("band", "sh", "hand"),))],
    "band_triceps_extension": [stand(a=(155, -50), props=(("band", "ankle", "hand"),)),
                               stand(a=(160, 176), props=(("band", "ankle", "hand"),))],
    "crunch": [S(a=(-60, 90)), S(t=-112, h=-130, a=(-85, 70))],
    "heel_tap": [S(t=-100, h=-112, a=(80, 82), a2=(100, 100)), S(t=-100, h=-112, a=(100, 100), a2=(80, 82))],
    "lying_leg_raise": [S(l=(96, 96)), S(l=(170, 170))],
    "pelvic_tilt": [S(), S(t=-83, arrows=(("hip", 9, 150, 210),))],
    "seated_march": [P(**{**HOLD, "l": (112, 5)}, l2=(88, 0), props=(("bench", "hip", -7, 6),)),
                     P(**{**HOLD, "l": (88, 0)}, l2=(112, 5), props=(("bench", "hip", -7, 6),))],
    "shadow_boxing": [P(t=172, a=(90, 92), a2=(10, 150), l=(20, -5), l2=(-20, -15)),
                      P(t=172, a=(10, 150), a2=(90, 92), l=(20, -5), l2=(-20, -15))],
    "step_jack": [V(a=(8, 4), l=(3, 3)), V(a=(150, 168), l=(3, 3), l2=(-34, -34))],
    "child_pose": [P(t=165, a=(20, 40), l=(75, -90), f=-90, anchor="knee"),
                   P(t=100, h=72, a=(70, 92), l=(55, -92), f=-90, anchor="knee")],
    "doorway_chest_stretch": [P(a=(90, 180), l=(8, 0), l2=(-8, -8), props=(("wall", "el", 1),)),
                              P(t=170, a=(65, 180), l=(25, -5), l2=(-20, -20), props=(("wall", "el", 1),))],
    "triceps_stretch": [V(a=(165, -100), a2=(-30, 120)), V(a=(172, -130), a2=(-140, 100))],
    "knee_to_chest_stretch": [S(a=(75, 95), l=(150, 40), l2=(92, 90)), S(a=(105, 120), l=(200, 55), l2=(92, 90))],
    "figure_four_stretch": [S(a=(60, 90), l=(135, 45), l2=(160, 100)),
                            S(a=(120, 100), l=(175, 70), l2=(195, 95))],
    "lying_hamstring_stretch": [S(a=(75, 95), l=(150, 150), l2=(90, 90)), S(a=(120, 130), l=(180, 180), l2=(90, 90))],
    "ankle_circles": [stand(a=(75, 95), a2=(-5, -5), l2=(30, 0), f2=110,
                            props=(("wall", "hand", 1),), arrows=(("ankle2", 6, 20, 300),)),
                      stand(a=(75, 95), a2=(-5, -5), l2=(30, 0), f2=60,
                            props=(("wall", "hand", 1),), arrows=(("ankle2", 6, 200, 480),))],
}


def main() -> None:
    catalog = json.loads((ROOT / "backend" / "data" / "exercises.json").read_text(encoding="utf-8"))
    ids = [item["id"] for item in catalog]
    missing = sorted(set(ids) - set(POSES))
    if missing:
        raise SystemExit(f"No drawing for: {', '.join(missing)}")
    OUT.mkdir(parents=True, exist_ok=True)
    for identifier in ids:
        frames = POSES[identifier]
        for index, (pose, joints) in enumerate(zip(frames, place(frames)), 1):
            image = render(pose, joints, index - 1).convert("P", palette=Image.ADAPTIVE, colors=32)
            image.save(OUT / f"{identifier}_{index}.png", optimize=True)
    lines = ["// Generated by scripts/draw_exercises.py. Do not edit by hand.",
             "export const exerciseImages: Record<string, [number, number]> = {"]
    lines += [f"  {i}: [require('@/assets/exercises/{i}_1.png'), require('@/assets/exercises/{i}_2.png')],"
              for i in ids]
    lines.append("};")
    (ROOT / "src" / "constants" / "exercise-images.ts").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(ids)} exercises drawn")


if __name__ == "__main__":
    main()
