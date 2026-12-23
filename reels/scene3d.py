"""Blender(bpy) 3D 장면 렌더 - "버리지 못한 물건 = 되고 싶었던 나" 장면 (keep_vs_letgo).

`python3 -m reels.scene3d <job.json>` 로 별도 프로세스에서 실행된다 (bpy 는 무거워서 본 프로세스와 분리).
job.json: {"out": "frames 폴더", "fps": 15, "total": 29.0, "res": [540, 960], "samples": 8,
           "events": [{"act": "hold|putback|item|ghosts|reach|letgo|loop", "t": 시작초, "item": 0}, ...],
           "items": [{"kind": "book|shoe|diary", "ghost": "read|run|write"}, ...]}
출력: out/0001.png ... + out/anchors.json (프레임별 물건·캐릭터의 화면 좌표, 0~1).

고정 카메라, 어두운 타일 벽 + 반사 바닥, 흰 클레이 캐릭터, Cycles CPU (로컬).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
import mathutils
from bpy_extras.object_utils import world_to_camera_view

D = math.radians

# ── 포즈: 관절 → (x회전, y회전) 도. y회전 + 는 화면 왼쪽으로 스윙 ─────────────
BASE = dict(spine=(0, 0), neck=(0, 0), l_sh=(0, 12), l_el=(0, 4), r_sh=(0, -12), r_el=(0, -4),
            l_hip=(0, 4), l_kn=(0, 0), r_hip=(0, -4), r_kn=(0, 0))
POSES = {
    "stand": BASE,
    # 오른손(화면 오른쪽)을 상자 위로 뻗어 물건을 든다, 고개는 상자 쪽
    "hold": dict(BASE, spine=(0, -4), neck=(8, -14), r_sh=(-10, -78), r_el=(0, -8), l_sh=(0, 10)),
    # 왼쪽 선반으로 몸을 돌려 내려놓는다
    "shelf": dict(BASE, spine=(0, 10), neck=(10, 18), l_sh=(-20, 70), l_el=(0, 20), r_sh=(0, -14),
                  l_hip=(0, 2), r_hip=(0, -8)),
    # 뒤를 돌아보는 느낌: 고개 들고 팔 살짝
    "look": dict(BASE, neck=(-14, 6), l_sh=(0, 18), r_sh=(0, -18), l_el=(0, 10), r_el=(0, -10)),
    "drop": dict(BASE, spine=(0, -4), neck=(16, -14), r_sh=(-10, -70), r_el=(0, 30), l_sh=(0, 10)),
    # 물건을 품에 끌어안기
    # 팔뚝을 앞으로 내밀어 그 위에 물건을 받쳐 든다 (팔이 물건을 뚫지 않게)
    "hug": dict(BASE, spine=(-3, 0), neck=(-6, 0), l_sh=(-16, 2), l_el=(-74, 0), r_sh=(-16, -2), r_el=(-74, 0)),
    # 끌어안은 채 왼손을 뒤쪽 유령에게 뻗기 (몸은 왼쪽으로 돌아 있음)
    "reach": dict(BASE, spine=(-3, 0), neck=(-6, 0), l_sh=(-80, 8), l_el=(-8, 0), r_sh=(-16, -2), r_el=(-74, 0)),
    # 두 팔을 상자 쪽으로 내밀어 내려놓기
    "give": dict(BASE, spine=(-2, -6), neck=(-4, -10), l_sh=(-62, -32), l_el=(-12, 0), r_sh=(-62, -40), r_el=(-12, 0)),
    # 유령: 가슴 펴고 선 당당한 자세
    "proud": dict(BASE, spine=(-4, 0), neck=(-8, 0), l_sh=(0, 28), l_el=(0, -50), r_sh=(0, -28), r_el=(0, 50)),
    "open": dict(BASE, neck=(-6, 0), l_sh=(0, 40), l_el=(0, 20), r_sh=(0, -40), r_el=(0, -20)),
    # 유령 포즈
    "read": dict(BASE, neck=(22, 0), l_sh=(-55, 18), l_el=(-60, -10), r_sh=(-55, -18), r_el=(-60, 10)),
    "run": dict(BASE, spine=(-10, 0), l_sh=(50, 6), l_el=(-80, 0), r_sh=(-50, -6), r_el=(-80, 0),
                l_hip=(-45, 2), l_kn=(70, 0), r_hip=(30, -2), r_kn=(20, 0)),
    "write": dict(BASE, neck=(25, -6), r_sh=(-40, -30), r_el=(-70, 0), l_sh=(-45, 25), l_el=(-60, 10)),
}

FIG_X, BOX_X = -0.35, 0.55
GHOST_X, GHOST_Y = -1.0, 1.1


# ── 재질 ─────────────────────────────────────────────
def mat(name, rgb, rough=0.5, alpha=1.0, emit=0.0, spec=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = spec
    if alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


def tile_wall_mat():
    m = bpy.data.materials.new("wall")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.inputs["Color1"].default_value = (0.016, 0.016, 0.018, 1)
    br.inputs["Color2"].default_value = (0.012, 0.012, 0.014, 1)
    br.inputs["Mortar"].default_value = (0.003, 0.003, 0.004, 1)
    br.inputs["Scale"].default_value = 1.6
    br.inputs["Mortar Size"].default_value = 0.012
    br.inputs["Brick Width"].default_value = 1.2
    br.inputs["Row Height"].default_value = 0.6
    br.offset = 0.5
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Object"], br.inputs["Vector"])
    nt.links.new(br.outputs["Color"], b.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    nt.links.new(br.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.75
    return m


# ── 도형 ─────────────────────────────────────────────
def link(o, parent=None, m=None):
    if m:
        o.data.materials.append(m)
    if parent:
        o.parent = parent
    return o


def empty(name, loc, parent=None):
    o = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(o)
    o.location = loc
    o.parent = parent
    o.rotation_mode = "XYZ"
    return o


def smooth(o):
    for p in o.data.polygons:
        p.use_smooth = True
    return o


class Family:
    """메타볼 한 덩어리. 같은 family 의 원소들은 점토처럼 녹아 붙어서 관절 이음새가 없는 한 몸이 된다."""
    def __init__(self, name, m):
        self.name, self.m, self.n = name, m, 0

    def obj(self, parent, loc):
        mb = bpy.data.metaballs.new(f"{self.name}_d{self.n}")
        mb.resolution, mb.render_resolution, mb.threshold = 0.05, 0.022, 0.6
        oname = self.name if self.n == 0 else f"{self.name}.{self.n:03d}"
        o = bpy.data.objects.new(oname, mb)
        bpy.context.collection.objects.link(o)
        if self.n == 0:
            o.data.materials.append(self.m)
        o.parent, o.location = parent, loc
        self.n += 1
        return o, mb

    def capsule(self, parent, a, b, radius):
        a, b = mathutils.Vector(a), mathutils.Vector(b)
        o, mb = self.obj(parent, (a + b) / 2)
        e = mb.elements.new(type="CAPSULE")
        e.size_x = max((b - a).length / 2, 1e-3)
        e.radius = radius
        e.stiffness = 2.6
        e.rotation = mathutils.Vector((1, 0, 0)).rotation_difference(b - a)  # 캡슐 X축 → a→b 방향
        return o

    def ball(self, parent, loc, radius):
        o, mb = self.obj(parent, loc)
        e = mb.elements.new(type="BALL")
        e.radius = radius
        e.stiffness = 2.6
        return o


def segment(name, parent, length, radius, fam, up=False):
    """parent 관절에서 아래(-Z, up 이면 +Z)로 뻗는 메타볼 캡슐. 끝 관절 empty 를 돌려준다."""
    sgn = 1 if up else -1
    fam.capsule(parent, (0, 0, 0), (0, 0, sgn * length), radius)
    return empty(name + "_end", (0, 0, sgn * length), parent)


MB_R = 1.55   # 메타볼은 threshold 때문에 표면이 원소 반지름보다 안쪽에 생긴다: 보정 배율
SHOULDER = 0.15
# 받쳐 든 물건 높이 (spine 기준): 팔뚝 윗면 0.275 부터 책 → 러닝화 → 다이어리 순서로 쌓는다
STACK_Z = [0.28, 0.40, 0.62]


class Figure:
    def __init__(self, name, x, y, m, scale=1.0):
        self.root = empty(name + "_root", (x, y, 0))
        self.root.scale = (scale,) * 3
        fam = Family(name + "MB", m)
        r = 0.085 * MB_R
        self.pelvis = empty(name + "_pelvis", (0, 0, 1.02), self.root)
        self.j = {}
        self.j["spine"] = empty(name + "_spine", (0, 0, 0), self.pelvis)
        fam.capsule(self.pelvis, (-0.075, 0, 0), (0.075, 0, 0), r * 0.95)           # 골반
        chest = segment(name + "_torso", self.j["spine"], 0.58, r * 1.05, fam, up=True)
        fam.capsule(chest, (-SHOULDER, 0, -0.05), (SHOULDER, 0, -0.05), r * 0.9)   # 어깨선
        self.j["neck"] = empty(name + "_neck", (0, 0, 0), chest)
        fam.capsule(self.j["neck"], (0, 0, 0), (0, 0, 0.12), r * 0.8)
        self.head = fam.ball(self.j["neck"], (0, 0, 0.30), 0.235 * 1.3)
        for side, sx in (("l", -1), ("r", 1)):
            self.j[f"{side}_sh"] = empty(f"{name}_{side}sh", (sx * SHOULDER, 0, -0.05), chest)
            el = segment(f"{name}_{side}up", self.j[f"{side}_sh"], 0.36, r * 0.9, fam)
            self.j[f"{side}_el"] = empty(f"{name}_{side}el", (0, 0, 0), el)
            hand = segment(f"{name}_{side}lo", self.j[f"{side}_el"], 0.34, r * 0.88, fam)
            fam.ball(hand, (0, 0, 0), r * 1.05)                                    # 손
            setattr(self, f"{side}_hand", hand)
            self.j[f"{side}_hip"] = empty(f"{name}_{side}hip", (sx * 0.075, 0, 0), self.pelvis)
            kn = segment(f"{name}_{side}th", self.j[f"{side}_hip"], 0.48, r, fam)
            self.j[f"{side}_kn"] = empty(f"{name}_{side}kn", (0, 0, 0), kn)
            foot = segment(f"{name}_{side}sh2", self.j[f"{side}_kn"], 0.48, r * 0.95, fam)
            fam.capsule(foot, (0, 0, 0), (0, -0.10, 0), r * 0.95)                 # 발

    def pose(self, p: dict, frame: int):
        for k, (rx, ry) in p.items():
            o = self.j[k]
            o.rotation_euler = (D(rx), D(ry), 0)
            o.keyframe_insert("rotation_euler", frame=frame)


def rounded_box(name, size, loc, m, bevel=0.03, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    mod = o.modifiers.new("bev", "BEVEL")
    mod.width = bevel
    mod.segments = 3
    smooth(o)
    link(o, parent, m)
    return o


def make_item(kind, name, mats):
    """물건 하나 (원점이 바닥면 중앙)."""
    root = empty(name, (0, 0, 0))
    if kind == "book":
        rounded_box(name + "_c", (0.36, 0.26, 0.09), (0, 0, 0.045), mats["red"], 0.012, root)
        rounded_box(name + "_p", (0.33, 0.24, 0.07), (0.012, 0, 0.045), mats["paper"], 0.006, root)
    elif kind == "shoe":
        rounded_box(name + "_s", (0.40, 0.15, 0.05), (0, 0, 0.025), mats["white"], 0.02, root)
        rounded_box(name + "_u", (0.32, 0.14, 0.12), (-0.03, 0, 0.10), mats["orange"], 0.05, root)
        rounded_box(name + "_t", (0.14, 0.13, 0.07), (0.13, 0, 0.075), mats["orange"], 0.03, root)
    elif kind == "diary":
        rounded_box(name + "_c", (0.24, 0.30, 0.05), (0, 0, 0.025), mats["navy"], 0.01, root)
        rounded_box(name + "_b", (0.03, 0.305, 0.052), (0.07, 0, 0.026), mats["gold"], 0.004, root)
    return root


def keyvis(o, frame, visible):
    for c in [o, *o.children_recursive]:
        c.hide_render = not visible
        c.keyframe_insert("hide_render", frame=frame)


def keyloc(o, frame, loc):
    o.location = loc
    o.keyframe_insert("location", frame=frame)


def keyrot(o, frame, deg_z):
    o.rotation_euler = (0, 0, D(deg_z))
    o.keyframe_insert("rotation_euler", frame=frame)


def keyscale(o, frame, s):
    o.scale = (s,) * 3 if isinstance(s, (int, float)) else s
    o.keyframe_insert("scale", frame=frame)


def iter_fcurves(action):
    if hasattr(action, "fcurves") and len(action.fcurves):
        yield from action.fcurves
        return
    for layer in getattr(action, "layers", []):  # Blender 4.4+ slotted actions
        for strip in layer.strips:
            for bag in strip.channelbags:
                yield from bag.fcurves


def ease_all():
    for o in bpy.data.objects:
        ad = o.animation_data
        if not ad or not ad.action:
            continue
        for fc in iter_fcurves(ad.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT" if fc.data_path == "hide_render" else "BEZIER"


# ── 장면 ─────────────────────────────────────────────
def build(job):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    fps = job.get("fps", 15)
    sc.render.fps = fps
    total_f = int(math.ceil(job["total"] * fps))
    sc.frame_start, sc.frame_end = 1, total_f
    F = lambda t: 1 + int(round(t * fps))

    mats = dict(white=mat("white", (0.86, 0.86, 0.88), 0.42), red=mat("red", (0.55, 0.12, 0.10), 0.5),
                paper=mat("paper", (0.85, 0.82, 0.74), 0.8), orange=mat("orange", (0.95, 0.42, 0.10), 0.45),
                navy=mat("navy", (0.06, 0.10, 0.25), 0.4), gold=mat("gold", (0.85, 0.62, 0.20), 0.3),
                wood=mat("wood", (0.20, 0.13, 0.08), 0.55), card=mat("card", (0.42, 0.29, 0.16), 0.8),
                floor=mat("floor", (0.02, 0.02, 0.022), 0.28),
                ghost=mat("ghost", (0.75, 0.85, 1.0), 0.3, alpha=0.28, emit=0.6))
    wall = tile_wall_mat()

    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, 0))
    link(bpy.context.object, m=mats["floor"])
    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 2.6, 6), rotation=(math.pi / 2, 0, 0))
    link(bpy.context.object, m=wall)

    # 상자 (오른쪽, 열린 종이상자)
    bx = BOX_X
    for (sz, loc) in [((0.62, 0.48, 0.03), (bx, 0.1, 0.015)), ((0.03, 0.48, 0.42), (bx - 0.31, 0.1, 0.21)),
                      ((0.03, 0.48, 0.42), (bx + 0.31, 0.1, 0.21)), ((0.62, 0.03, 0.42), (bx, 0.34, 0.21)),
                      ((0.62, 0.03, 0.42), (bx, -0.14, 0.21))]:
        rounded_box("box", sz, loc, mats["card"], 0.006)
    flap = rounded_box("flapL", (0.03, 0.48, 0.24), (0, 0, 0.12), mats["card"], 0.006)
    flap.location, flap.rotation_euler = (bx - 0.31, 0.1, 0.42), (0, D(55), 0)
    flap2 = rounded_box("flapR", (0.03, 0.48, 0.24), (0, 0, 0.12), mats["card"], 0.006)
    flap2.location, flap2.rotation_euler = (bx + 0.31, 0.1, 0.42), (0, D(-55), 0)

    hero = Figure("hero", FIG_X, 0.0, mats["white"])
    items = job["items"]
    ITEM_S = 1.3  # 물건을 크게: 이야기의 주인공이 물건이라 화면에서 읽혀야 한다

    # 오른손에 든 물건 (훅/루프), 품에 쌓이는 물건, 상자로 떨어지는 물건
    def hand_copy(kind, name):
        h = make_item(kind, name, mats)
        h.parent = hero.r_hand
        h.location = (0.0, 0.0, -0.05)
        h.rotation_euler = (D(90), 0, D(90))
        h.scale = (ITEM_S,) * 3
        return h
    hand0 = hand_copy(items[0]["kind"], "hand0")
    hand_loop = hand_copy(items[1 % len(items)]["kind"], "handL")
    stack, drops = [], []
    for i, it in enumerate(items):
        st = make_item(it["kind"], f"stack{i}", mats)
        st.parent = hero.j["spine"]
        st.location = (0.0, -0.33, STACK_Z[i])
        st.rotation_euler = (0, 0, D(3 - 6 * i))
        st.scale = (ITEM_S,) * 3
        stack.append(st)
        d = make_item(it["kind"], f"drop{i}", mats)
        d.scale = (ITEM_S,) * 3
        drops.append(d)

    # 유령 하나 ('되고 싶었던 나'): 왼쪽 뒤, 옆모습으로 주인공을 향함
    ghost = Figure("ghost", GHOST_X, GHOST_Y, mats["ghost"], scale=1.0)
    ghost.root.rotation_euler = (0, 0, D(30))
    ghost.pose(POSES["proud"], 1)
    ghosts = [ghost]

    ev = sorted(job["events"], key=lambda e: e["t"])

    def t_of(act, default):
        hits = [e["t"] for e in ev if e["act"] == act]
        return hits[0] if hits else default
    T_end = job["total"]
    t_put = t_of("putback", 3.0)
    t_items = [e for e in ev if e["act"] == "item"]
    t_ghost = t_of("ghosts", T_end * 0.5)
    t_reach = t_of("reach", T_end * 0.65)
    t_let = t_of("letgo", T_end * 0.75)
    t_loop = t_of("loop", T_end - 3.0)

    # 초기 가시성
    keyvis(hand0, 1, True)
    keyvis(hand_loop, 1, False)
    for o in stack + drops:
        keyvis(o, 1, False)
    keyvis(ghost.root, 1, False)

    # HOOK: 상자 위로 책을 들고 망설임 (손이 살짝 내려갔다 올라옴)
    hero.pose(POSES["hold"], 1)
    hero.pose(dict(POSES["hold"], r_sh=(-10, -70)), F(min(1.3, t_put * 0.45)))
    hero.pose(POSES["hold"], F(max(0.2, t_put - 0.25)))
    # PUTBACK: 다시 품으로 (끌어안기)
    hero.pose(POSES["hug"], F(t_put + 0.6))
    keyvis(hand0, F(t_put + 0.45), False)
    keyvis(stack[0], F(t_put + 0.45), True)

    # ITEM: 품의 물건이 하나씩 늘어남 (팝)
    for e in t_items:
        i = e.get("item", 0)
        st = stack[i]
        if i > 0:
            keyvis(st, F(e["t"]), True)
        keyscale(st, F(e["t"]), ITEM_S * (0.2 if i > 0 else 1.0))
        keyscale(st, F(e["t"] + 0.22), ITEM_S * 1.25)
        keyscale(st, F(e["t"] + 0.45), ITEM_S)
        hero.pose(dict(POSES["hug"], spine=(-4, 0)), F(e["t"] + 0.1))
        hero.pose(POSES["hug"], F(e["t"] + 0.5))

    # GHOSTS: 뒤에서 '되고 싶었던 나' 가 나타남, 주인공이 돌아봄
    keyvis(ghost.root, F(t_ghost), True)
    keyscale(ghost.root, F(t_ghost), 0.01)
    keyscale(ghost.root, F(t_ghost + 0.4), 1.06)
    keyscale(ghost.root, F(t_ghost + 0.65), 1.0)
    keyloc(ghost.root, F(t_ghost), (GHOST_X, GHOST_Y, 0))
    keyrot(hero.root, 1, 0)
    keyrot(hero.root, F(t_ghost + 0.3), 0)
    keyrot(hero.root, F(t_ghost + 1.0), -55)
    hero.pose(POSES["hug"], F(t_reach))

    # REACH: 한 손을 뻗지만 유령은 뒤로 물러남
    hero.pose(POSES["reach"], F(t_reach + 0.7))
    keyloc(ghost.root, F(t_reach + 0.3), (GHOST_X, GHOST_Y, 0))
    keyloc(ghost.root, F(t_reach + 1.3), (GHOST_X - 0.15, GHOST_Y + 1.0, 0))
    hero.pose(POSES["reach"], F(t_let - 0.1))
    keyrot(hero.root, F(t_let - 0.2), -55)

    # LETGO: 상자 쪽으로 돌아서 물건을 내려놓음 → 유령이 걸어와 주인공과 합쳐짐
    keyrot(hero.root, F(t_let + 0.4), 0)
    hero.pose(POSES["hug"], F(t_let + 0.4))
    hero.pose(POSES["hug"], F(t_let + 0.5))
    hero.pose(POSES["give"], F(t_let + 1.1))
    # 받쳐 든 자리에서 그대로 떨어져 나가 포물선으로 상자에 들어간다 (교체 순간 위치가 같아서 티가 안 남)
    t_sw = t_let + 0.45
    for i, (st, d) in enumerate(zip(stack, drops)):
        start = (FIG_X, -0.33, 1.02 + STACK_Z[i])
        end_ = (BOX_X + (i - 1) * 0.07, 0.1, 0.05 + i * 0.07)
        t0 = t_sw + 0.04 + i * 0.05   # 거의 동시에: 팔이 움직이기 전에 물건이 먼저 떠난다
        keyvis(st, F(t_sw), False)
        keyvis(d, F(t_sw), True)
        keyloc(d, F(t_sw), start)
        keyloc(d, F(t0), start)
        keyloc(d, F(t0 + 0.25), ((start[0] + end_[0]) / 2, -0.62, start[2] + 0.04))  # 머리 쪽이 아니라 앞으로
        keyloc(d, F(t0 + 0.6), end_)
        d.rotation_euler = (0, 0, D(3 - 6 * i))
        d.keyframe_insert("rotation_euler", frame=F(t0))
        d.rotation_euler = (D(6 * i), D(10), D(25 - 18 * i))
        d.keyframe_insert("rotation_euler", frame=F(t0 + 0.6))
    hero.pose(POSES["stand"], F(t_let + 1.8))
    keyloc(ghost.root, F(t_let + 1.4), (GHOST_X - 0.15, GHOST_Y + 1.0, 0))
    keyloc(ghost.root, F(t_let + 2.8), (FIG_X - 0.05, 0.05, 0))
    keyvis(ghost.root, F(t_let + 2.85), False)
    hero.pose(POSES["open"], F(t_let + 2.95))
    hero.pose(POSES["open"], F(t_loop - 0.1))

    # LOOP: 다음 물건을 들고 다시 상자 위에서 망설임 = 첫 장면과 같은 구도
    hero.pose(POSES["stand"], F(t_loop + 0.4))
    keyvis(hand_loop, F(t_loop + 0.5), True)
    keyscale(hand_loop, F(t_loop + 0.5), ITEM_S * 0.2)
    keyscale(hand_loop, F(t_loop + 0.8), ITEM_S)
    hero.pose(POSES["hold"], F(t_loop + 1.2))
    hero.pose(POSES["hold"], total_f)
    on_shelf = stack

    ease_all()

    # 조명: 왼쪽 위 키라이트 + 림 + 약한 채움
    def area(loc, rot, energy, size, color=(1, 1, 1)):
        bpy.ops.object.light_add(type="AREA", location=loc, rotation=rot)
        L = bpy.context.object
        L.data.energy, L.data.size, L.data.color = energy, size, color
        return L
    area((-3.0, -3.5, 5.0), (D(50), 0, D(-40)), 650, 2.5)
    area((3.0, 2.0, 3.2), (D(65), 0, D(125)), 520, 1.5, (0.8, 0.88, 1.0))
    area((0, -6, 1.5), (D(90), 0, 0), 35, 6.0)
    bpy.ops.object.light_add(type='SPOT', location=(-0.3, 0.2, 5.5))
    sp = bpy.context.object
    sp.data.energy, sp.data.spot_size, sp.data.spot_blend = 900, D(55), 0.6
    sc.world = bpy.data.worlds.new("w")
    sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.01, 0.01, 0.012, 1)

    # 카메라 (고정)
    bpy.ops.object.camera_add(location=(-0.15, -7.4, 1.55), rotation=(D(84), 0, 0))
    cam = bpy.context.object
    cam.data.lens = 40
    cam.data.sensor_fit = "VERTICAL"
    sc.camera = cam

    res = job.get("res", [540, 960])
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = job.get("samples", 8)
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.glossy_bounces = 4, 2, 2
    sc.cycles.transparent_max_bounces = 6
    sc.render.use_persistent_data = True
    sc.render.image_settings.file_format = "PNG"
    return sc, cam, hero, on_shelf, ghosts, total_f


def anchor(sc, cam, obj, dz=0.0):
    p = obj.matrix_world.translation + mathutils.Vector((0, 0, dz))
    v = world_to_camera_view(sc, cam, p)
    return [round(v.x, 4), round(1 - v.y, 4)]


def main(job_path):
    job = json.loads(Path(job_path).read_text())
    out = Path(job["out"])
    out.mkdir(parents=True, exist_ok=True)
    sc, cam, hero, on_shelf, ghosts, total_f = build(job)
    frames = job.get("only_frames") or range(1, total_f + 1)
    anchors = []
    for f in frames:
        sc.frame_set(f)
        anchors.append({"frame": f, "hero_head": anchor(sc, cam, hero.head, 0.3),
                        "items": [anchor(sc, cam, o, 0.25) for o in on_shelf],
                        "ghosts": [anchor(sc, cam, g.root, 2.35) for g in ghosts]})
        target = out / f"{f:04d}.png"
        if target.exists() and not job.get("force"):
            continue
        sc.render.filepath = str(target)
        bpy.ops.render.render(write_still=True)
        print(f"FRAME {f}/{total_f}", flush=True)
    (out / "anchors.json").write_text(json.dumps(anchors))


if __name__ == "__main__":
    main(sys.argv[-1])
