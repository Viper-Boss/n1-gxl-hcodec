"""Build the report graphic from audited measurements, without external assets."""
from pathlib import Path
import json
from xml.sax.saxutils import escape

def chart(data,live_runs):
    items=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 578" role="img" aria-labelledby="title">',
           '<title id="title">N1 HCODEC \u00b7 P1 \u00b7 ME step 2 / \u9608\u503c\u626b\u63cf</title>',
           '<rect width="1120" height="578" rx="18" fill="#0f1925"/>',
           '<g font-family="Segoe UI, Noto Sans CJK SC, Microsoft YaHei, sans-serif">']
    white='#f3f7fa'
    mute='#abc0d0'
    mint='#5ce2c1'
    amber='#ffbb75'
    def text(x,y,label,size=17,color=white,anchor='start',bold=400):
        items.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{bold}" text-anchor="{anchor}">{escape(str(label))}</text>')
    def rect(x,y,w,h,fill):
        items.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="4" fill="{fill}"/>')
    text(34,48,'N1   /   HCODEC     \u2022     ME step 2   /   \u8fd0\u52a8\u4f30\u8ba1\u7b2c 2 \u6b65',25,bold=700)
    text(34,84,'P1   \u00b7   1080p   /   Mean time in ms   /   \u5e73\u5747\u8017\u65f6\uff08\u6beb\u79d2\uff09',16,mute)
    rect(625,70,19,13,mint)
    text(654,82,'Command \u2192 IRQ  \u786c\u4ef6\u6bb5',15)
    rect(881,70,19,13,'#779adf')
    text(910,82,'Remainder  \u5176\u4f59\u65f6\u95f4',15)
    fixed=[(r['mask'],r['hw_ms'],r['p1']['mean_ms']) for k,r in data.items() if 'hw_ms' in r]
    live=[(a['capture']['mask'],a['encoding']['P1']['command_irq_ms'],a['encoding']['P1']['mean_ms']) for k in live_runs for a in data['run'+str(k)]['arms']]
    for j,rows in enumerate([fixed,live]):
        base=34+j*545
        text(base,142,['Q55   /   \u56fa\u5b9a\u6837\u672c   \u00b7   n = 29','UVC   /   \u91c7\u96c6\u5361   \u00b7   n = 33'][j],20,bold=600)
        x=base+62
        scale=375/max(25,max(z[2] for z in fixed+live))
        for i,(threshold,hw,total) in enumerate(rows):
            y=186+52*i
            text(base+44,y+6,str(threshold)+('*' if i==5 else ''),16,white,'end')
            rect(x,y-12,total*scale,24,'#779adf')
            rect(x,y-12,hw*scale,24,mint)
            text(x+14,y+6,f'{hw:.2f}',16,'#103043',bold=600)
            text(x+total*scale+11,y+6,f'{total:.2f}',16,bold=600)
        bx=x+scale*1000/60
        items.append(f'<path d="M{bx} 161 V475" stroke="{amber}" stroke-width="2.5" stroke-dasharray="5 4"/>')
        text(bx,499,'16.67 ms',16,amber,'middle',600)
    text(34,548,'*   64 repeated last  /  \u672b\u5c3e\u590d\u6d4b 64      \u00b7      Full call = both segments  /  \u4e24\u6bb5\u5408\u8ba1\u4e3a\u6574\u5e27\u7f16\u7801\u8c03\u7528',16,mute)
    return '\n'.join(items+['</g></svg>',''])
