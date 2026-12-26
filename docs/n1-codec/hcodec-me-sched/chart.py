"""Build the report graphic from audited measurements, without external assets."""
from pathlib import Path
import json
from xml.sax.saxutils import escape

def chart(data,live_runs):
    items=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 770" role="img" aria-labelledby="title">',
           '<title id="title">N1 HCODEC \u00b7 P1 \u00b7 ME and scheduler / \u8fd0\u52a8\u4f30\u8ba1\u4e0e\u8c03\u5ea6</title>',
           '<rect width="1120" height="770" rx="18" fill="#0f1925"/>',
           '<g font-family="Segoe UI, Noto Sans CJK SC, Microsoft YaHei, sans-serif">']
    white='#f3f7fa'
    mute='#abc0d0'
    mint='#5ce2c1'
    amber='#ffbb75'
    def text(x,y,label,size=17,color=white,anchor='start',bold=400):
        items.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{bold}" text-anchor="{anchor}">{escape(str(label))}</text>')
    def rect(x,y,w,h,fill):
        items.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="4" fill="{fill}"/>')
    text(34,46,'N1   /   P1   \u00b7   ME and CPU scheduling   /   \u8fd0\u52a8\u4f30\u8ba1\u4e0e\u8c03\u5ea6',26,bold=700)
    text(34,80,'1080p60    /    vmalloc    /    RTP Q8    /    33 P1 per arm   \u00b7   ms',16,mute)
    rows=[(str(k)+'AB'[j],a) for k in live_runs for j,a in enumerate(data['run'+str(k)]['arms'])]
    low=12
    high=max(19,max(a['encoding']['P1']['p95_ms'] for _,a in rows)+.5)
    def x(ms):return 283+473*(ms-low)/(high-low)
    text(34,131,'ME   /   CPU   /   nice',16,mute)
    for j,val in enumerate(['Mean','P95','Hit  \u8fbe\u6807']):
        text(839+94*j,131,val,16,mute,'middle')
    for ms in (12,14,16,18):
        items.append(f'<path d="M{x(ms)} 150 V670" stroke="#304252"/>')
        text(x(ms),131,ms,14,mute,'middle')
    target=x(1000/60)
    items.append(f'<path d="M{target} 146 V670" stroke="{amber}" stroke-width="2" stroke-dasharray="4 4"/>')
    text(target,107,'16.67',15,amber,'middle',600)
    for i,(label,a) in enumerate(rows):
        y=172+i*(480/max(len(rows)-1,1))
        w=a['worker']
        p=a['encoding']['P1']
        txt=str(a['capture']['mask'])+'    '+('CPU1' if w['cpus']==[1] else 'Auto')+'    '+str(w['nice'])
        text(34,y+5,label,15,mute)
        text(77,y+5,txt,17,white,bold=600)
        col=mint if p['p95_ms']<=1000/60 else amber
        x1,x2=x(p['mean_ms']),x(p['p95_ms'])
        items.append(f'<path d="M{x1} {y} H{x2}" stroke="{col}" stroke-width="3"/>')
        items.append(f'<circle cx="{x1}" cy="{y}" r="6.5" fill="{col}"/><path d="M{x2} {y-8} v16" stroke="{col}" stroke-width="3"/>')
        for j,val in enumerate([f"{p['mean_ms']:.2f}",f"{p['p95_ms']:.2f}",str(33-p["above"])+'/33']):
            text(839+94*j,y+6,val,17,col if j else white,'middle',600)
    text(34,714,'\u25cf  Mean  \u5747\u503c       \u2503  P95      \u00b7      Hit = full encode call \u2264 1/60 s   /   \u8fbe\u6807\u6309\u5b8c\u6574\u7f16\u7801\u8c03\u7528\u8ba1\u7b97',17,white)
    text(34,747,'Live camera input varies by arm   /   \u5b9e\u62cd\u8f93\u5165\u968f\u65f6\u95f4\u53d8\u5316',15,mute)
    return '\n'.join(items+['</g></svg>',''])
