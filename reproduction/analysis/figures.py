# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""No generative image output is used. Helper for the current article. Use ReportLab 4.4.10.
"""
import argparse, json, math
from pathlib import Path
import reportlab
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics as pm
from reportlab.pdfbase.ttfonts import TTFont

FONTS=Path(reportlab.__file__).parent/"fonts"
for font,file in [("Regular","Vera.ttf"),("Bold","VeraBd.ttf")]:
    pm.registerFont(TTFont(font,str(FONTS/file)))

NAVY="#173D62"
BLUE="#246A9D"
GREY="#526579"
PALE="#D6DFE7"
ICE="#EFF4F8"
RED="#B3393D"
PAPER="#FFFFFF"
W=474
class Plot:
    def __init__(self,name,h,title):
        self.h=h
        self.c=Canvas(str(folder/(name+".pdf")),pagesize=(W,h),invariant=1,pageCompression=1,initialFontName="Regular")
        self.c.setTitle(title)
        self.c.setCreator("ScorePolicyAudit / ReportLab")
        self.c.setAuthor("Dayoung Ryu and Jinhong Yang")
        self.c.setLineCap(1)
        self.text=[]
    def label(self,x,t,s,size=10,color=NAVY,bold=False,align="l"):
        c=self.c
        face="Bold" if bold else "Regular"
        s=str(s)
        if any(ord(ch) not in pm.getFont(face).face.charWidths for ch in s):raise ValueError("Unavailable font character")
        width=pm.stringWidth(s,face,size)
        x-={"l":0,"c":0.5,"r":1}[align]*width
        assert x>=0 and x+width<=W and t-size>=-0.5 and t+size*.23<=self.h,(x,t,s)
        for a,b,e,f,ss in self.text:
            if min(e,x+width)-max(x,a)>0.15 and min(f,t+size*.16)-max(b,t-size*.75)>0.1:
                raise ValueError(f"Label overlap: {s} / {ss}")
        self.text.append((x,t-size*.75,x+width,t+size*.16,s))
        c.setFillColor(HexColor(color))
        c.setFont(face,size)
        c.drawString(x,self.h-t,s)
    def line(self,x,y,x2,y2,color=PALE,width=.7,dash=None):
        c=self.c
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(width)
        c.setDash(dash or [])
        c.line(x,self.h-y,x2,self.h-y2)
    def block(self,x,y,w,h,color):
        self.c.setFillColor(HexColor(color))
        self.c.rect(x,self.h-y-h,w,h,stroke=0,fill=1)
    def point(self,x,y,r=3,color=BLUE,kind="dot"):
        c=self.c
        c.setDash([])
        c.setLineWidth(1.35)
        c.setStrokeColor(HexColor(color))
        c.setFillColor(HexColor(PAPER if kind=="ring" else color))
        if kind=="square":
            self.block(x-r,y-r,2*r,2*r,color)
        elif kind=="diamond":
            p=c.beginPath()
            p.moveTo(x,self.h-y+r)
            for a,b in ((r,0),(0,-r),(-r,0),(0,r)):
                p.lineTo(x+a,self.h-y+b)
            p.close()
            c.drawPath(p,stroke=0,fill=1)
        else:
            c.circle(x,self.h-y,r,stroke=int(kind=="ring"),fill=1)
    def end(self):
        self.c.showPage()
        self.c.save()

