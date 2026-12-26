"""Rebuild the vector chart from verified Chrome statistics."""
from pathlib import Path
import json

def chart(data):
    arms=[a for pair in data.values() for a in pair['arms']]
    labels=['320 A','192','256','224','288','320 B']
    order=[1,3,2,4,0,5]
    s=['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="636" viewBox="0 0 1080 636">',
       '<title>Ordinary P search, WebRTC throughput and low luma scores by frame position</title>',
       '<rect width="1080" height="636" rx="16" fill="#0e1b2a"/>',
       '<g font-family="Segoe UI,DejaVu Sans,sans-serif" fill="#f1f6fc">']
    def text(x,y,t,size=16,color='#e1ecf6',weight=400,anchor='start'):
        s.append(f'<text x="{x}" y="{y}" fill="{color}" font-weight="{weight}" font-size="{size}" text-anchor="{anchor}">{t}</text>')
    def box(x,y,w,h,c):
        s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="2" fill="{c}"/>')
    text(36,46,'N1  /  Ordinary P search at 1080p60',28,'#ffffff',700)
    text(36,78,'P1 fixed at 320     /     WebRTC presentation and decoded luma     /     16 refresh cycles per run',17,'#99bed8')
    for x,label in [(36,'ME'),(128,'Chrome fps'),(325,'Call P95'),(441,'Low / 960'),(564,'Low scores by position after IDR')]:
        text(x,132,label,16,'#91b5cf',600)
    for k in [1,10,20,30,40,50,60]:
        text(568+8*(k-1),161,str(k),13,'#9cb2c5',400,'middle')
    palette=['#224358','#797054','#c58246','#f57855','#fc515d','#ff355f','#d7359b']
    for j,i in enumerate(order):
        a=arms[i];b=a['browser'];p=a['continuous']['chrome'];y=181+j*53
        text(36,y+21,labels[i],17,'#f8fbff',600)
        box(128,y+5,109,14,'#243b50')
        box(128,y+5,round(109*b['presented']/60,2),14,'#51d6bc' if b['presented']>=59.5 else '#8fb4df')
        text(249,y+20,f"{b['presented']:.2f}",16)
        text(325,y+20,f"{a['ordinary']['p95_ms']:.2f} ms",16)
        text(444,y+20,p['p1_60']['low'],18,'#ffb478' if p['p1_60']['low'] else '#65e2c7',600)
        for k,r in enumerate(p['position'][1:61]):
            box(564+k*8,y,7,26,palette[min(6,r['low'])])
    text(36,525,'Heatmap',17,'#f9fbff',700)
    text(130,525,'Cycles below 20 dB at each position',16,'#b3cedf')
    for i,c in enumerate(palette):
        box(564+i*65,508,23,19,c)
        text(594+i*65,524,'6+' if i==6 else i,15)
    text(36,571,'Each row covers P1 to P60. The two 320 runs bracket the sweep. Lower P95 is better.',16,'#a7c3da')
    text(36,601,'Frame budget 16.667 ms     /     192 had no low scores here, but missed the throughput target.',16,'#a7c3da')
    return '\n'.join(s+['</g></svg>',''])
if __name__=='__main__':
    root=Path(__file__).resolve().parent
    (root/'sweep.svg').write_bytes(chart(json.loads((root/'summary.json').read_text())).encode())
