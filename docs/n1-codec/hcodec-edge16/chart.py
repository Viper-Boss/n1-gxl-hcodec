"""Render observed row peaks and episodes. No frame contents are used."""
from pathlib import Path
import json

def chart(rows):
    a,b,c,d=[arm for p in rows.values() for arm in p['arms']]
    z=['<svg xmlns="http://www.w3.org/2000/svg" width="1050" height="554" viewBox="0 0 1050 554">',
       '<title>N1 top-row peaks and pre-RTP bright frames</title>',
       '<rect width="1050" height="554" rx="18" fill="#0c1c2b"/>',
       '<g font-family="Segoe UI,DejaVu Sans,sans-serif">']
    def text(x,y,s,size=16,col='#dcecf7',w=400):
        z.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{w}" fill="{col}">{s}</text>')
    def rect(x,y,w,h,col):
        z.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{h}" rx="3" fill="{col}"/>')
    blue='#88c3ea'; red='#ff916d';green='#60e1ba'
    text(34,46,'N1    /    Tracking the bright edge',29,'#ffffff',700)
    event=a['stages']['events'][0]
    text(34,82,f"Baseline frame {event['index']}    /    Peak luma on row zero    /    0 to 255",17,blue)
    for j,(name,v) in enumerate(zip(['CPU decode','After DMA sync','Reference in','Local reconstruction','H.264 decoded'],
        [event['cpu'][1],event['cpu'][4],event['reference'][1],event['recon'][1],event['output'][1]])):
        x=34+199*j
        rect(x,106,184,95,'#17334a')
        text(x+11,133,name,15)
        text(x+11,177,v,31,green if j!=4 else red,700)
    text(34,251,'Pre-RTP stream    /    Full runs in test order',20,'#ffffff',600)
    text(35,289,'Mode',15,blue);text(175,289,'Frame index within each run',15,blue)
    text(742,289,'Bright frames',15,blue);text(905,289,'Chrome fps',15,blue)
    for j,t in enumerate([a,b,c,d]):
        y=311+j*44
        cap=51-t['fix']
        name=('Trace' if j<2 else 'Lean')+f'   QP {cap}'
        text(35,y+16,name,16)
        n=t['capture']['encoded']
        rect(175,y,532,19,'#20514f')
        for l,r in t['ranges']:
            rect(175+532*l/n,y,max(1,532*(r+1-l)/n),19,red)
        bad=t['quality16']['decoded_white']
        text(742,y+16,f'{bad} / {n}',16,red if bad else green,600)
        text(905,y+16,f"{t['browser']['presented']:.2f}",16)
    rect(35,510,19,14,red)
    text(65,523,'First-row peak above 200',15)
    text(392,523,'Trace includes surface reads. Lean uses the previous replay engine.',15,blue)
    return '\n'.join(z+['</g></svg>',''])

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    (root/'edge.svg').write_bytes(chart(json.loads((root/'summary.json').read_text())).encode())
