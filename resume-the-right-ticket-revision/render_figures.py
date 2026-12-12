"""Render a measured SVG chart and workflow schematic without third-party plotting packages."""
import argparse
import csv
from html import escape
from pathlib import Path

INK="#16243b"
MUTED="#40536a"
RED="#a83432"
GREEN="#007363"
EDGE="#d5dfea"
PALE="#f4f8fc"
FONT="DejaVu Sans, sans-serif"


def text(x,y,body,size=22,fill=INK,bold=False,anchor="start"):
    return f'<text x="{x}" y="{y}" fill="{fill}" font-family="{FONT}" font-size="{size}" font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(str(body))}</text>'


def rect(x,y,w,h,fill,stroke="none",radius=0):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}"/>'


def line(x1,y1,x2,y2,fill=EDGE,arrow=False):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{fill}" stroke-width="2"'+(' marker-end="url(#arrow)"' if arrow else '')+'/>'


def svg(path,w,h,title,desc,parts):
    start=f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img"><title>{escape(title)}</title><desc>{escape(desc)}</desc>'
    defs=f'<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="{MUTED}"/></marker></defs>'
    path.write_text(start+defs+rect(0,0,w,h,"#ffffff")+"\n"+"\n".join(parts)+"\n</svg>\n")


def chart(data,out):
    def stat(s,p,k):
        subset=[r for r in data if r["scenario"]==s and r["policy"]==p and r["boundary"]!="none"]
        return sum(int(r[k]) for r in subset),len(subset)
    names=(("unchanged","No ticket change"),("metadata","Internal label only"),("new_message","New customer message"),
           ("closed","Closed"),("reassigned","Reassigned"),("race","Late customer message"))
    n=stat("race","blind","stale_or_ineligible_deliveries")[1]
    p=[text(48,62,"A saved reply can still be stale",39,bold=True),
       text(50,106,f"Synthetic SQLite destination · {n} workflows per shown bar across two crash points",21,MUTED),
       text(50,161,"Stale or ineligible replies accepted",25,bold=True),
       rect(343,184,25,13,RED,radius=3),text(378,197,"Blind resume + send",19,MUTED),
       rect(596,184,25,13,GREEN,radius=3),text(631,197,"Revision guard",19,MUTED)]
    x0,width=345,529
    for tick in sorted(set(range(0,n+1,max(1,n//4)))|{n}):
        x=x0+round(width*tick/n)
        p.extend([line(x,220,x,590),text(x,616,tick,17,MUTED,anchor="middle")])
    for i,(s,label) in enumerate(names):
        y=230+i*60
        p.append(text(50,y+24,label,21))
        for j,(policy,color) in enumerate((("blind",RED),("guarded",GREEN))):
            value,den=stat(s,policy,"stale_or_ineligible_deliveries")
            assert den==n
            y2=y+j*23
            w=round(width*value/n)
            if w:
                p.append(rect(x0,y2,w,15,color,radius=4))
            else:
                p.append(f'<circle cx="{x0}" cy="{y2+7}" r="4" fill="{color}"/>')
            p.append(text(x0+w+10,y2+14,value,17,color,bold=True))
    p.extend([rect(50,660,920,152,PALE,EDGE,12),text(72,698,"The after-read race: doing a second read was not enough",24,bold=True)])
    for i,(policy,label) in enumerate((("blind","Blind send"),("read_only","Final read only"),("guarded","Atomic acceptance"))):
        s,dd=stat("race",policy,"stale_or_ineligible_deliveries")
        v,vv=stat("race",policy,"current_eligible_deliveries")
        assert dd==vv==n
        x=73+i*305
        p.append(text(x,738,label,20,bold=True))
        p.append(text(x,774,f"{s}/{n} stale  ·  {v}/{n} current",18,MUTED))
    p.append(text(50,854,"Counts are from controlled fixtures, not production rates. No live messages were sent.",18,MUTED))
    svg(out,1020,886,"A saved reply can still be stale","Paired counts by scenario with a separate final-read-only race comparator.",p)


def diagram(out):
    w,h=1020,817
    p=[text(48,57,"Resume the right ticket revision",37,bold=True),
       text(49,94,"Reference flow: four local models, persisted state, and a simulated destination",20,MUTED)]

    def box(x,y,bw,bh,title,subtitle,fill=PALE):
        p.extend((rect(x,y,bw,bh,fill,EDGE,12),text(x+bw/2,y+30,title,21,bold=True,anchor="middle"),
                  text(x+bw/2,y+54,subtitle,17,MUTED,anchor="middle")))

    def arrow(x1,y1,x2,y2):
        p.append(line(x1,y1,x2,y2,MUTED,arrow=True))

    box(235,130,550,74,"Restart with the old LangGraph thread","SQLite retains the old ticket and saved model outputs")
    arrow(510,204,510,225)
    box(235,226,550,74,"Read the current authoritative ticket","Compare revision, open status, and automation owner")
    for x in (181,510,839):
        arrow(510,305,x,362)
    box(49,363,264,80,"Still current","Resume the saved thread")
    box(378,363,264,80,"Relevant change","Start a new revision thread")
    box(707,363,264,80,"Closed / reassigned","Suppress automatic send",fill="#fdf6f4")
    arrow(181,443,462,486); arrow(510,443,562,486)
    box(235,487,550,75,"Prepare the proposal","Triage → Specialist → Draft → Review; reuse only valid work")
    arrow(510,562,510,590)
    box(235,591,550,76,"Check and accept in one transaction","Destination checks expected revision, status, and owner",fill="#edf8f4")
    arrow(510,667,325,707); arrow(510,667,695,707)
    box(81,708,405,75,"Accepted","Record the current proposal",fill="#edf8f4")
    box(534,708,405,75,"Rejected","Re-read; rebuild once if still eligible",fill="#fdf6f4")
    svg(out,w,h,"Resume the right ticket revision","On restart compare authoritative ticket state. Reuse only current work. The simulated destination rechecks and accepts atomically.",p)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("trials_csv",type=Path)
    p.add_argument("outdir",type=Path)
    args=p.parse_args()
    args.outdir.mkdir(exist_ok=True)
    with args.trials_csv.open() as f:
        chart(list(csv.DictReader(f)),args.outdir/"ticket-revision-results.svg")
    diagram(args.outdir/"ticket-revision-workflow.svg")


if __name__=="__main__":
    main()
