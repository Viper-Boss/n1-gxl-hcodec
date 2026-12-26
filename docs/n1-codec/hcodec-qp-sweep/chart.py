"""Build the report graphic from audited measurements, without external assets."""
from pathlib import Path
import json
from xml.sax.saxutils import escape

def chart(data,live_runs):
    items=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 480" role="img" aria-labelledby="title">',
           '<title id="title">Forced IDR QP sweep on N1 / N1 \u5f3a\u5236\u5237\u65b0\u91cf\u5316\u5bf9\u7167</title>',
           '<rect width="1120" height="480" rx="18" fill="#0f1925"/>',
           '<g font-family="Segoe UI, Noto Sans CJK SC, Microsoft YaHei, sans-serif">']
    white='#f3f7fa'
    mute='#abc0d0'
    mint='#5ce2c1'
    amber='#ffbb75'
    def text(x,y,label,size=17,color=white,anchor='start',bold=400):
        items.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{bold}" text-anchor="{anchor}">{escape(str(label))}</text>')
    def rect(x,y,w,h,fill):
        items.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="4" fill="{fill}"/>')
    text(38,48,'N1   /   HCODEC     +     1080p60',23,white,bold=700)
    text(1080,48,'60 fps  \u00b7  16.67 ms / frame',18,mute,'end')
    text(38,100,'\u56fa\u5b9a\u6837\u672c  /  Fixed Q55',22,white,bold=700)
    text(38,129,'\u9996\u6b21\u8d85\u65f6\u6b21\u6570  /  Timeouts in 29 forced IDRs',16,mute)
    text(564,100,'\u5b9e\u62cd  /  Camera',22,white,bold=700)
    text(564,129,'\u9996\u5f20 P \u5e27\u5e73\u5747\u8017\u65f6  /  Mean P1 time (ms)',16,mute)
    live=[a for k in live_runs for a in data[f'run{k}']['arms']]
    for j,qp in enumerate((36,38,40,42,44)):
        row=data[f'run{j}']
        t=next(a['encoding']['P1']['mean_ms'] for a in live if a['capture']['floor']==qp and not a['capture']['transition'])
        y=176+48*j
        text(38,y,f'QP {qp}',17,mint if qp==40 else white,bold=600)
        rect(115,y-16,325,16,'#26384b')
        n=row['retried']
        if n:rect(115,y-16,325*n/29,16,amber)
        text(488,y,n,18,amber if n else mint,'end',600)
        text(564,y,f'QP {qp}',17,mint if qp==40 else white,bold=600)
        rect(640,y-16,360,16,'#26384b')
        rect(640,y-16,360*t/36,16,mint if qp==40 else '#8bafe8')
        text(1080,y,f'{t:.2f}',18,white,'end',600)
    items.append('<path d="M806.67 148 V378" stroke="#ffcc86" stroke-width="2" stroke-dasharray="4 4"/>')
    text(806.67,400,'16.67 ms',15,amber,'middle')
    text(38,432,'\u542f\u52a8\u5e27\u9664\u5916\uff0cP1 \u8fc7\u6e21\u5173\u95ed\u3002\u5b9e\u62cd\u53d6\u5404\u6863\u9996\u4e2a\u5b8c\u6574\u7ec4\u3002',16,mute)
    text(38,457,'Excludes startup. Transition off. First complete camera arm per QP.',16,mute)
    items.extend(['</g>','</svg>'])
    return '\n'.join(items)+'\n'
