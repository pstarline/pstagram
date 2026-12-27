"""Wan 에 줄 밑그림(구도·색·캐릭터 비율). 글자 자리(제목 y<430, 자막 y 1340~1420)는 비워 둔다. 1080x1920."""
import math, os, sys
from pathlib import Path

import cairo

OUT = Path(os.environ.get("WAN_HOME", Path.home() / "wan")) / "work"
W, H = 1080, 1920
def rad(c, x, y, r0, r1, stops, w=W, h=H):
    g = cairo.RadialGradient(x, y, r0, x, y, r1)
    for o, col in stops: g.add_color_stop_rgba(o, *col)
    c.set_source(g)
def rr(c, x, y, w, h, r):
    c.new_path()
    for cx, cy, a in ((x+w-r, y+r, -90), (x+w-r, y+h-r, 0), (x+r, y+h-r, 90), (x+r, y+r, 180)): c.arc(cx, cy, r, math.radians(a), math.radians(a+90))
    c.close_path()
def ball(c, x, y, rx, ry, base=(.93,.94,.98), dark=(.60,.63,.78), rot=0):
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(rx, ry)
    g = cairo.RadialGradient(-.25, -.35, .05, 0, 0, 1); g.add_color_stop_rgb(0, 1, 1, 1); g.add_color_stop_rgb(.55, *base); g.add_color_stop_rgb(1, *dark)
    c.set_source(g); c.arc(0, 0, 1, 0, 7); c.fill(); c.restore()
def room(c, floor=1500):
    g = cairo.LinearGradient(0, 0, 0, H); g.add_color_stop_rgb(0, .045, .055, .13); g.add_color_stop_rgb(.7, .10, .12, .25); g.add_color_stop_rgb(1, .05, .06, .13); c.set_source(g); c.paint()
def window(c, x, y, w, h, op, moon=None):
    rr(c, x-18, y-18, w+36, h+36, 10); c.set_source_rgb(.36, .30, .42); c.fill()
    c.save(); c.rectangle(x, y, w, h); c.clip()
    g = cairo.LinearGradient(0, y, 0, y+h); g.add_color_stop_rgb(0, .04, .07, .22); g.add_color_stop_rgb(1, .13, .20, .45); c.set_source(g); c.paint()
    if moon:
        mx, my, r = moon
        rad(c, mx, my, r*.5, r*4, ((0, (1, .93, .7, .55)), (1, (1, .93, .7, 0)))); c.paint()
        c.push_group(); c.arc(mx, my, r, 0, 7); c.set_source_rgb(1, .95, .76); c.fill(); c.set_operator(cairo.OPERATOR_DEST_OUT); c.arc(mx+r*.45, my-r*.2, r*.85, 0, 7); c.fill(); c.pop_group_to_source(); c.paint()
    c.rectangle(x+w/2-6, y, 12, h); c.rectangle(x, y+h*.5, w, 12); c.set_source_rgb(.36, .30, .42); c.fill()
    c.restore()
    cw = w*(.5 - .36*op)+30
    for s in (0, 1):
        for i in range(5):
            fx = x-30+cw*i/5 if s == 0 else x+w+30-cw*(i+1)/5
            g = cairo.LinearGradient(fx, 0, fx+cw/5, 0); g.add_color_stop_rgb(0, .20, .16, .36); g.add_color_stop_rgb(.5, .36, .29, .56); g.add_color_stop_rgb(1, .20, .16, .36)
            c.set_source(g); c.rectangle(fx, y-30, cw/5+1, h+90); c.fill()
def bed(c, top=1230, right=720):
    rr(c, -60, top-190, 110, 520, 30); c.set_source_rgb(.33, .22, .20); c.fill()
    rr(c, -40, top+90, right+40, 200, 20); c.set_source_rgb(.30, .20, .19); c.fill()
    g = cairo.LinearGradient(0, top, 0, top+150); g.add_color_stop_rgb(0, .62, .67, .85); g.add_color_stop_rgb(1, .38, .43, .66); c.set_source(g); rr(c, 10, top, right-10, 150, 46); c.fill()
def stand(c, x=790, y=1190, glow=1.0):
    rr(c, x, y, 330, 420, 14); c.set_source_rgb(.34, .23, .20); c.fill(); rr(c, x-14, y-6, 360, 34, 10); c.set_source_rgb(.46, .32, .26); c.fill()
    rr(c, x+40, y+80, 230, 110, 10); c.set_source_rgb(.28, .19, .17); c.fill()
    if glow: rad(c, x+110, y-90, 20, 300, ((0, (.55, .72, 1, .5*glow)), (1, (.55, .72, 1, 0)))); c.paint()
    c.save(); c.translate(x+110, y-88); c.rotate(-.06); rr(c, -52, -88, 104, 178, 16); c.set_source_rgb(.06, .06, .10); c.fill(); rr(c, -44, -78, 88, 158, 8)
    c.set_source_rgb(*((.70, .84, 1) if glow else (.10, .11, .17))); c.fill(); c.restore()
def face(c, x, y, r, dx=0, dy=0, mood="calm"):
    for s in (-1, 1):
        rad(c, x+dx+s*r*.52, y+dy+r*.30, 2, r*.24, ((0, (1, .62, .68, .75)), (1, (1, .62, .68, 0)))); c.arc(x+dx+s*r*.52, y+dy+r*.30, r*.24, 0, 7); c.fill()
        ex, ey = x+dx+s*r*.34, y+dy
        c.set_source_rgb(.04, .04, .07); c.set_line_width(r*.06); c.set_line_cap(1)
        if mood == "happy": c.arc(ex, ey+r*.05, r*.13, math.pi*1.1, math.pi*1.9); c.stroke(); continue
        c.save(); c.translate(ex, ey); c.scale(r*.105, r*.155); c.arc(0, 0, 1, 0, 7); c.restore(); c.fill()
        c.arc(ex+r*.035, ey-r*.06, r*.035, 0, 7); c.set_source_rgb(1, 1, 1); c.fill()
        if mood == "sad":
            c.set_source_rgb(.35, .35, .45); c.set_line_width(r*.035); c.move_to(ex-s*r*.12, ey-r*.30); c.line_to(ex+s*r*.13, ey-r*.23); c.stroke()
    c.set_source_rgb(.25, .16, .20); c.set_line_width(r*.04); c.new_path()
    if mood == "sad": c.arc(x+dx, y+dy+r*.40, r*.09, math.pi*1.15, math.pi*1.85)
    else: c.arc(x+dx, y+dy+r*(.22 if mood == "calm" else .20), r*(.10 if mood == "calm" else .16), math.pi*.15, math.pi*.85)
    c.stroke()
def scarf(c, x, y, w, tail=True):
    Y, D = (.96, .75, .16), (.72, .50, .08)
    if tail:
        g = cairo.LinearGradient(x+w*.1, 0, x+w*.42, 0); g.add_color_stop_rgb(0, *D); g.add_color_stop_rgb(.4, *Y); g.add_color_stop_rgb(1, *D); c.set_source(g); rr(c, x+w*.12, y, w*.28, w*.62, 16); c.fill()
    ball(c, x, y, w*.56, w*.20, Y, D)
def body(c, x, y, r, sit=True, hands=None):
    """머리 중심 (x,y), 반지름 r. 통통한 몸, 짧은 팔다리."""
    ball(c, x, y+r*1.62, r*.62, r*.78)
    if sit:
        for s in (-1, 1): ball(c, x+s*r*.34+r*.10, y+r*2.28, r*.24, r*.44, rot=-.05*s); ball(c, x+s*r*.36+r*.16, y+r*2.70, r*.27, r*.19)
    for s in (-1, 1):
        hx, hy = hands[0 if s < 0 else 1] if hands else (x+s*r*.62, y+r*1.95)
        ax, ay = x+s*r*.52, y+r*1.25; ball(c, (ax+hx)/2, (ay+hy)/2, r*.17, math.dist((ax, ay), (hx, hy))/2+r*.15, rot=-math.atan2(hx-ax, hy-ay))
def head(c, x, y, r, dx=0, dy=0, mood="calm"):
    scarf(c, x, y+r*.98, r*1.55); ball(c, x, y, r, r*.96); face(c, x, y, r, dx, dy, mood)
def make(name, draw):
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); c = cairo.Context(s); draw(c); s.write_to_png(str(OUT / f"g_{name}.png"))
def g_sit(c, person=True):
    room(c); window(c, 640, 600, 330, 420, 0); bed(c); stand(c)
    if person: body(c, 330, 860, 150); head(c, 330, 860, 150, 14, 4)
    else:
        for i, (dx, dy, w) in enumerate(((0, 0, 270), (30, -44, 230))): ball(c, 380+dx, 1215+dy, w/2, 40, (.96, .75, .16), (.72, .50, .08))
def g_phone(c):
    room(c); window(c, 700, 560, 330, 420, 0); bed(c, 1290, 1000)
    x, y, r = 350, 940, 170; body(c, x, y, r, True, ((x-60, y+r*1.72), (x+110, y+r*1.72))); head(c, x, y, r, 14, 26, "calm")
    rad(c, x+25, y+r*1.5, 10, 300, ((0, (.60, .76, 1, .55)), (1, (.60, .76, 1, 0)))); c.paint(); c.save(); c.translate(x+25, y+r*1.62); rr(c, -70, -52, 140, 112, 14); c.set_source_rgb(.07, .07, .11); c.fill(); c.restore()
def g_blanket(c):
    room(c); window(c, 640, 600, 330, 420, 0); bed(c); stand(c)
    c.translate(-40, 90); x, y, r = 380, 860, 150; B, D = (.36, .44, .74), (.18, .22, .46)
    c.move_to(90, 1290); c.curve_to(90, 1100, 170, 1000, 195, 860); c.curve_to(215, 590, 545, 590, 565, 860); c.curve_to(590, 1000, 690, 1120, 680, 1290); c.close_path()
    g = cairo.RadialGradient(330, 800, 40, 380, 950, 470); g.add_color_stop_rgb(0, .47, .56, .86); g.add_color_stop_rgb(.6, *B); g.add_color_stop_rgb(1, *D); c.set_source(g); c.fill()
    ball(c, x+6, y+14, 128, 118, (.20, .25, .50), (.12, .15, .34)); ball(c, x+6, y+18, 112, 104); face(c, x+6, y+10, 122, 6, 8, "sad")
def g_lump(c):
    room(c); window(c, 760, 560, 300, 420, 0); bed(c, 1210, 1040)
    rr(c, 60, 1010, 470, 230, 90); g = cairo.LinearGradient(0, 1010, 0, 1240); g.add_color_stop_rgb(0, .80, .83, .95); g.add_color_stop_rgb(1, .52, .56, .76); c.set_source(g); c.fill()
    x, y, r = 310, 960, 140; ball(c, x, y, r, r*.96); face(c, x, y+22, r, 0, 0, "sad")
    c.move_to(20, 1340); c.curve_to(30, 1150, 120, 1050, 250, 1050); c.curve_to(420, 1035, 520, 1010, 660, 1020); c.curve_to(860, 1030, 1010, 1130, 1030, 1340); c.close_path()
    g = cairo.RadialGradient(480, 1040, 40, 520, 1200, 560); g.add_color_stop_rgb(0, .50, .59, .88); g.add_color_stop_rgb(.55, .36, .44, .74); g.add_color_stop_rgb(1, .17, .21, .44); c.set_source(g); c.fill()
def g_off(c):
    room(c); bed(c, 1150, 620); body(c, 200, 850, 105); head(c, 200, 850, 105, 10, 0)
    s = c.get_target(); s.flush()
    rr(c, 230, 1290, 1000, 700, 20); c.set_source_rgb(.40, .28, .24); c.fill()
    c.save(); c.translate(570, 1070); c.rotate(-.05); rr(c, -135, -235, 270, 480, 40); c.set_source_rgb(.05, .05, .09); c.fill(); rr(c, -118, -215, 236, 440, 26); c.set_source_rgb(.09, .11, .19); c.fill(); c.restore()
def g_moon(c):
    room(c); window(c, 470, 520, 480, 620, 1, (720, 720, 74)); rr(c, -20, 1210, W+40, 90, 14); c.set_source_rgb(.44, .36, .44); c.fill()
    g = cairo.LinearGradient(0, 1290, 0, 1500); g.add_color_stop_rgb(0, .20, .17, .30); g.add_color_stop_rgb(1, .08, .08, .17); c.set_source(g); c.rectangle(0, 1300, W, 700); c.fill()
    x, y, r = 300, 790, 150; body(c, x, y, r, True); head(c, x, y, r, 52, -26, "calm")
    rad(c, 700, 740, 60, 720, ((0, (1, .92, .68, .22)), (1, (1, .92, .68, 0)))); c.paint()
def g_close(c):
    room(c); window(c, 620, 470, 420, 640, 1, (850, 690, 66)); x, y, r = 420, 1010, 225; body(c, x, y, r, False); head(c, x, y, r, 20, -8, "happy")
    rad(c, 850, 700, 60, 900, ((0, (1, .90, .62, .30)), (1, (1, .90, .62, 0)))); c.paint()
for n, d in dict(sit=g_sit, empty=lambda c: g_sit(c, False), phone=g_phone, blanket=g_blanket, lump=g_lump, off=g_off, moon=g_moon, close=g_close).items(): make(n, d)
