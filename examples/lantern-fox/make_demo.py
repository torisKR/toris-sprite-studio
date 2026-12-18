"""Regenerate the two original Lantern Fox PNGs and sprite-gen-style JSON examples.

Optional developer tool: Python 3 + Pillow. Not needed to run Sprite Studio.
"""
from pathlib import Path
from PIL import Image, ImageDraw
from math import sin, cos, pi
import json
OUT=Path(__file__).resolve().parent
CELL=64

def make_frame(variant, i, count, state):
    p=2*pi*i/count
    bob=round(abs(sin(p))*2) if state=='walk' else round(sin(p))
    img=Image.new('RGBA',(CELL,CELL))
    d=ImageDraw.Draw(img)
    outline='#382b40'; fur='#e99450'; lit='#ffb969'; shade='#bb6749'
    cloth,light,deep=(('#398b87','#76c9ad','#315d67') if variant=='b' else ('#656d9e','#98a3cf','#424965'))
    def poly(points, color, edge=None, dy=0, dx=0):
        d.polygon([(x+dx,y+bob+dy) for x,y in points],fill=color,outline=edge)
    def line(points, color, dy=0, dx=0):
        d.line([(x+dx,y+dy,y+bob+dy)[:1]+(y+bob+dy,) for x,y in points],fill=color,width=1)
    def rect(x0,y0,x1,y1,col): d.rectangle((x0,y0+bob,x1,y1+bob),fill=col)
    sw=round(5*sin(p)) if state=='walk' else 0
    tail=round(2*cos(p))
    # A swept, tufted tail, back boot and travelling cloak.
    poly([(23,40),(19,39),(13,32),(10,33),(7,28),(6,32),(3,30),(4,40),(8,47),(15,50),(22,48),(26,45)],fur,outline,tail)
    poly([(5,32),(9,35),(9,32),(13,36),(13,39),(10,38),(11,42),(8,41),(8,44),(6,40)],'#ffe0af',dy=tail)
    poly([(10,46),(16,47),(23,41),(23,46),(15,49)],shade,dy=tail)
    poly([(25,44),(31,45),(30+sw,51),(32+sw,53),(33+sw,56),(24+sw,56),(23+sw,54)],deep,outline)
    poly([(30,44),(36,44),(34-sw,52),(38-sw,54),(38-sw,57),(29-sw,57),(27-sw,55)],'#765246',outline)
    poly([(30-sw,52),(34-sw,53),(36-sw,54),(30-sw,54)],'#c28b68')
    poly([(24,29),(36,30),(38,36),(36,42),(38,48),(30,47),(25,49),(19,48),(21,38)],cloth,outline)
    poly([(26,32),(29,34),(26,39),(25,45),(21,46),(23,36)],light)
    poly([(32,33),(36,34),(34,41),(36,45),(30,45)],deep)
    # Long ear silhouettes read at 1x; their dark inner lining anchors the face.
    poly([(18,21),(16,10),(17,5),(22,9),(27,15),(30,14),(35,5),(38,4),(38,18),(42,22),(43,26),(49,27),(46,31),(41,33),(35,35),(28,34),(23,31),(17,30),(19,27),(15,25)],fur,outline)
    poly([(17,7),(21,10),(25,15),(22,14),(19,13)],'#52364b')
    poly([(19,10),(23,14),(20,14)],'#e68f82')
    poly([(32,15),(36,7),(37,6),(36,16)],'#593749')
    poly([(33,15),(36,10),(35,16)],'#edaa8a')
    poly([(19,20),(24,17),(31,16),(35,17),(32,19),(24,20)],lit)
    poly([(18,23),(24,24),(22,26),(28,26),(30,29),(36,28),(38,26),(42,26),(43,27),(48,27),(45,30),(40,32),(34,33),(27,32),(24,30),(20,29),(22,27)],'#ffe1af')
    rect(34,21,37,24,outline);rect(36,21,37,22,'#fff5d3')
    rect(40,23,41,24,outline);rect(46,27,48,28,outline)
    poly([(32,20),(35,19),(38,19)],shade)
    poly([(21,30),(27,32),(33,33),(36,32),(35,35),(29,36),(22,34)],light,outline)
    if variant=='b':
        flutter=round(sin(p)*2)
        poly([(24,32),(19,33),(13,31+flutter),(10,32+flutter),(12,34+flutter),(9,35+flutter),(15,36+flutter),(20,35),(24,36)],light,outline)
        poly([(19,34),(13,33+flutter),(15,34+flutter)],'#bce2bc')
    # Side pouch with worn brass clasp.
    poly([(21,35),(24,34),(33,41),(32,43),(27,41)],'#704c44',outline)
    poly([(29,40),(36,39),(38,41),(37,46),(30,47),(28,45)],'#a76c47',outline)
    rect(31,42,35,42,'#e4ac6e');rect(33,43,33,44,'#f6d48d')
    arm=round(2*cos(p)) if state=='walk' else 0
    poly([(34,34),(37,33),(39,36),(41,37+arm),(45,36+arm),(46,38+arm),(41,40+arm),(37,39),(34,37)],cloth,outline)
    poly([(42,36+arm),(45,35+arm),(46,36+arm),(45,38+arm),(42,38+arm)],'#efab70',outline)
    if variant=='b':
        # Open iron cage and an individually animated flame, not a filter on A.
        poly([(44,39+arm),(46,35+arm),(48,35+arm),(50,39+arm)],None,outline)
        poly([(43,39+arm),(50,39+arm),(52,42+arm),(51,48+arm),(48,50+arm),(44,49+arm),(42,45+arm)],'#836046',outline)
        poly([(44,42+arm),(50,42+arm),(49,47+arm),(45,47+arm)],'#ffb84d')
        rect(46,44+arm,48,46+arm,'#fff2a6');rect(43,40+arm,50,40+arm,'#dfa45c')
        rect(47,42+arm,47,43+arm,'#f1ce77')
    return img

def run():
    for variant,n in [('a',6),('b',8)]:
        sheet=Image.new('RGBA',(CELL*n,CELL*2)); layout={};anim={}
        for row,(state,k,fps) in enumerate([('idle',4,6),('walk',n,12)]):
            layout[state]=[]
            for i in range(k):
                sheet.paste(make_frame(variant,i,k,state),(i*CELL,row*CELL))
                layout[state].append(dict(x=i*CELL,y=row*CELL,w=CELL,h=CELL))
            anim[state]=dict(row=row,frames=k,fps=fps,loop=True)
        stem=f'lantern-fox-{variant}'
        sheet.save(OUT/f'{stem}.png',optimize=True)
        manifest=dict(game_input=stem+'.png',frame_layout=dict(sheetWidth=sheet.width,sheetHeight=sheet.height,cellWidth=CELL,cellHeight=CELL,rows=layout),animation=dict(rows=anim))
        (OUT/f'{stem}.json').write_text(json.dumps(manifest,indent=2)+'\n')
if __name__=='__main__':run()
