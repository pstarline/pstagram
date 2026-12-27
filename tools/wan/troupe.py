"""친구들 컷: 세 캐릭터를 오려 발은 바닥에 붙인 채 박자에 맞춰 들썩이고 떠들게 한다 (Wan 움직임 없이).
여러 명이 나오는 컷은 Wan 이 서로 붙이거나 얼굴을 바꾸므로, 정지 컷 한 장을 층으로 나눠 직접 움직인다.
  troupe.py <얼굴 지운 정지 컷> <기준 얼굴> <출력 폴더> [첫 장] [끝 장]     → 1080x1920 30fps jpg (앞뒤로 왕복 재생)
윤곽선 좌표는 assets/yellowscarf/stills/friends_blank.png 에서 잰 것이다. 새 정지 컷이면 bl, he, cast 를 다시 잰다.
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

from puppet import Face, _fill, ellipse, load

STILL, REF, OUT = sys.argv[1:4]
Z,N,L=1080/576,93,92/30
face=Face(REF); src=load(STILL); H,Wd=src.shape[:2]
def poly(pts):
    im=Image.new("L",(Wd*4,H*4)); ImageDraw.Draw(im).polygon([(x*4,y*4) for x,y in pts],fill=255)
    return np.asarray(im.resize((Wd,H),Image.LANCZOS)).astype(np.float32)/255
def smooth(m,k=2.6): return ((nd.gaussian_filter(m,k)-.5)*k*1.9+.5).clip(0,1)
for x,y0,y1,q in ((115,742,772,20),(306,758,784,24)):                       # 발 사이 틈은 양옆 몸 색으로 잇는다
    l,r_=src[y0:y1,x-q-3:x-q+1].mean(1),src[y0:y1,x+q:x+q+4].mean(1); k=np.linspace(0,1,2*q+1)[None,:,None]
    new=nd.gaussian_filter1d(l,1.5,axis=0)[:,None]*(1-k)+nd.gaussian_filter1d(r_,1.5,axis=0)[:,None]*k
    f=(np.minimum(np.arange(y1-y0)/9,1)[:,None]*np.minimum((q-abs(np.arange(-q,q+1)))/7,1)[None])[...,None]
    src[y0:y1,x-q:x+q+1]=src[y0:y1,x-q:x+q+1]*(1-f)+new*f
c=115
bl=[(150-70,540),(62,578),(52,592),(45,604),(39.5,620),(34,640),(29.5,660),(26,680),(24.5,692),(25.5,702),(30,710),(37,713),(43,711),(45.5,709),(45.5,718),(47.5,730),(51.5,742),(55.5,752),(60,761),(65,764.5),(90,766),(115,766)]
blue_m=np.maximum(smooth(poly(bl+[(2*c-x,y) for x,y in bl[::-1]])),ellipse(src.shape,112,500.9,84.7,76.6,.02))
he=[(300,560),(224,585),(221,594),(214,610),(206,632),(200,652),(196.5,675),(195.5,692),(197,703),(202,710.5),(210,715),(219,715.5),(221.5,722),(225,733),(230,746),(236,758),(240,768),(244,774),(255,776.5),(280,777),(297,777),(309,777),(321,777),(345,776.5),(361,774.5),(371,769),(377,758),(383,742),(387.5,728),(391,712),(398,711.5),(405,712),(411.5,706),(416.5,697),(418.3,684),(417,665),(412.5,642),(407.5,625),(401.5,608),(395.5,596),(390,585)]
sm=nd.gaussian_filter(src,(.7,.7,0)); yarn=(sm[...,0]-sm[...,2]>45)&(sm[...,0]>70)
yy,xx=np.mgrid[0:H,0:Wd].astype(np.float32)
yarn&=(yy>520)&(yy<720)&(xx>204)&(xx<408); lab,_=nd.label(nd.binary_opening(yarn,iterations=1)); yarn=nd.binary_fill_holes(lab==lab[570,300])
hero_m=np.maximum.reduce([smooth(poly(he)),ellipse(src.shape,308.8,472.9,93.8,82.2,.02),nd.gaussian_filter(nd.binary_erosion(yarn).astype(np.float32),.8)])
hero_m[(yy<556)&(np.hypot((xx-308.8)/93.8,(yy-472.9)/82.2)>1.03)&~yarn]=0
# 파란 친구: 가려진 오른팔은 왼팔을 뒤집어 그늘지게
blue=src.copy(); mir=nd.map_coordinates
flip=np.stack([mir(src[...,k],[yy,2*c-xx],order=1) for k in range(3)],-1)
w=((xx-176)/7).clip(0,1)*((yy-585)/14).clip(0,1); w=w[...,None]
blue=blue*(1-w)+flip*np.array([.60,.62,.70])*w
g=blue.mean(-1,keepdims=True); pink=g*np.array([1.17,.93,.98])*1.0+ (blue-g)*np.array([-.25,.0,-.25]); pink=pink.clip(0,255)
hole=nd.binary_dilation((blue_m>.02)|(hero_m>.02),iterations=11)|((xx>410)&(yy>405)&(yy<784))|((xx>16)&(yy>722)&(yy<784))
bg=src.copy()
# 뒤 배경: 카펫과 소파를 따로 메운다
for band in ((yy<714),(yy>=714)):
    q=src.copy(); bg=np.where(band[...,None],_fill(np.where(band[...,None],q,np.median(src[715:760,:20] if band[760,0] else src[600:700,:8],(0,1))),hole),bg)
bg=np.where((nd.gaussian_filter(hole.astype(np.float32),2)>0)[...,None],nd.gaussian_filter(bg,(1.2,1.2,0)),bg)
# 이름: (그림, 마스크, 발 가운데, 놓을 자리, 크기, 머리(x,y,D), 얼굴 dx, 고개 위상)
cast=[("blue",blue,blue_m,(115,764),(104,763),.88,(112,500.9,171.4),.07,.0),("pink",pink,blue_m,(115,764),(500,759),.80,(112,500.9,171.4),-.07,1.0),
      ("hero",src,hero_m,(307,776),(307,776),1.0,(308.8,472.9,189.7),.0,.5)]
# 가까운 가장자리에서 배경색이 묻지 않게 안쪽 색을 밖으로 번지게 한 뒤 자른다
prep=[]
for n,img,m,*rest in cast:
    core=m>.97; core=nd.binary_erosion(core,iterations=2); idx=nd.distance_transform_edt(~core,return_distances=False,return_indices=True)
    ext=np.where((m>.97)[...,None]&core[...,None],img,img[idx[0],idx[1]])
    ext=np.where(core[...,None],ext,nd.gaussian_filter(ext,(1.6,1.6,0)))
    prep.append((n,[nd.spline_filter(ext[...,k].astype(np.float32)) for k in range(3)],nd.spline_filter(nd.gaussian_filter(m,.6)),*rest))
big=np.asarray(Image.fromarray(bg.clip(0,255).astype(np.uint8)).resize((1080,1920),Image.LANCZOS)).astype(np.float32)
for (fx,fy),k in (((104,763),.88),((500,759),.80),((307,775),1.0)):          # 발밑 그림자
    Y_,X_=np.mgrid[0:1920,0:1080].astype(np.float32); d=np.hypot((X_-fx*Z-6)/(88*k*Z),(Y_-fy*Z-1)/(13*k*Z)); big*=(1-.62*np.exp(-(d/.80)**4))[...,None]
OY,OX=np.mgrid[0:1920,0:1080].astype(np.float32)
def pose(n,t,ph):
    b=lambda m:(1-np.cos(2*np.pi*m*t/L))/2
    if n=="hero": return 1+.045*b(4)-.012, 9*np.cos(np.pi*2*t/L), .5+.5*np.cos(2*np.pi*6*t/L)
    if n=="blue": return 1+.030*b(3)-.008, 6*np.cos(np.pi*3*t/L), max(0,np.cos(2*np.pi*3*t/L))
    return 1+.034*b(5)-.008, -5*np.cos(np.pi*3*t/L), max(0,-np.cos(2*np.pi*2*t/L))
def frame(t):
    out=big.copy(); info={}
    for n,col,al,foot,at,k,(hx,hy,D),dx,ph in prep:
        sy,bend,mouth=pose(n,t,ph); sx=1/np.sqrt(sy); HT=300
        ax,ay=at[0]*Z,at[1]*Z; s=k*Z
        x0,x1=int(max(ax-150*s,0)),int(min(ax+150*s,1080)); y0,y1=int(max(ay-420*s,0)),int(min(ay+14*s,1920))
        u,v=(OX[y0:y1,x0:x1]-ax)/s,(OY[y0:y1,x0:x1]-ay)/s
        sv=v/sy; h=(-sv/HT).clip(0,None); su=(u-bend*h**1.6)/sx
        at_=[sv+foot[1],su+foot[0]]
        a=nd.map_coordinates(al,at_,order=3,prefilter=False).clip(0,1)[...,None]
        q=np.stack([nd.map_coordinates(ch,at_,order=3,prefilter=False) for ch in col],-1).clip(0,255)
        out[y0:y1,x0:x1]=out[y0:y1,x0:x1]*(1-a)+q*a
        hv=hy-foot[1]; hh=-hv/HT; X=ax+s*(sx*(hx-foot[0])+bend*hh**1.6); Y=ay+s*sy*hv; DD=D*s
        deg=np.degrees(np.arctan(1.6*bend*hh**.6/HT))
        blink=max(0,1-abs(t-(1.55 if n=="hero" else .8 if n=="blue" else 2.3))/.09)
        ex,ey=X+dx*DD,Y+.03*DD
        (talkface if mouth>.22 else face).draw(out,ex,ey,DD,"smile",.75,(1,1),blink,deg)
        mx,my=ex-.005*DD-np.sin(np.radians(deg))*.172*DD,ey+.172*DD
        mh=(.012+.030*mouth)*DD; mw=(.052-.008*mouth)*DD
        if mouth>.22: ellipse_at(out,mx,my,mw,mh)
        info[n]=(X,Y,DD/2)
    return out,info
def ellipse_at(img,x,y,a,b):
    r=int(a+b+6); y0,y1,x0,x1=int(y)-r,int(y)+r,int(x)-r,int(x)+r
    v,u=np.mgrid[y0:y1,x0:x1].astype(np.float32); v-=y; u-=x
    top=np.where(v<0,.45,1.0)                                               # 위는 납작, 아래는 둥근 웃는 입
    d=np.hypot(u/a,v/(b*top)); k=((1-d)*min(a,b)/1.6+.5).clip(0,1)[...,None]
    img[y0:y1,x0:x1]=img[y0:y1,x0:x1]*(1-k)+np.array([88,44,52],np.float32)*k
talkface=Face(REF); p,px,py=talkface.part["mouth"]; talkface.part["mouth"]=(np.ones_like(p),px,py)
if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    a, b = (int(v) for v in (sys.argv[4:6] or (0, N)))
    for i in range(a, min(b, N)):
        Image.fromarray(frame(i / 30)[0].clip(0, 255).astype(np.uint8)).save(f"{OUT}/{i + 1:04d}.jpg", quality=95)
