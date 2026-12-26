"""Build the report graphic from audited measurements, without external assets."""
from pathlib import Path
import json
from xml.sax.saxutils import escape

def chart(data,live_runs):
    items=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 578" role="img" aria-labelledby="title">',
           '<title id="title">N1 HCODEC \u00b7 P1 macroblock progress / P1 \u5b8f\u5757\u8fdb\u5ea6</title>',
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
    text(38,45,'N1   /   HCODEC    \u00b7    P1 \u5b8f\u5757\u8fdb\u5ea6   /   Macroblock progress',23,white,bold=700)
    text(38,79,'1080p60    \u00b7    33 scheduled refreshes per arm    \u00b7    ms',16,mute)
    palette=['#54c7ae','#84affa','#c3a2fd','#ffba7e']
    for j,label in enumerate(('0\u201316','17\u201333','34\u201350','51\u201367')):
        rect(275+j*151,100,15,15,palette[j])
        text(296+j*151,114,label,16,mute)
    text(38,115,'\u5b8f\u5757\u884c / MB rows',16,mute)
    i=0
    for run in live_runs:
        for j,arm in enumerate(data[f'run{run}']['arms']):
            if not arm['profile']:continue
            p=arm['profile']['P1']
            c=arm['capture']
            key=str(run)+('B' if j else 'A')
            mode={32:'QP '+str(c['floor']),34:'MB 64',40:'ME2 64'}[c['mask']]
            y=164+i*54
            text(38,y,key,16,mute)
            text(95,y,mode,17,white,bold=600)
            x=222
            for value,color in zip(p['bands_ms'],palette):
                width=24*value
                rect(x,y-21,width-1,30,color)
                text(x+width/2,y,f"{value:.2f}",15,'#101f2e','middle',600)
                x+=width
            text(x+12,y,f"{p['hw_ms']:.2f}",17,white,bold=600)
            i+=1
    items.append('<path d="M622 131 V471" stroke="#ffffff" stroke-opacity=".88" stroke-width="2" stroke-dasharray="5 6"/>')
    text(622,490,'16.67 ms',16,amber,'middle')
    text(38,523,'\u8272\u5757\u6309\u9996\u6b21\u5230\u8fbe\u7b2c 17\u300134\u300151 \u884c\u5212\u5206\u3002\u53f3\u4fa7\u603b\u65f6\u957f\u5305\u542b\u53d1\u4ee4\u524d\u914d\u7f6e\u3002',16,mute)
    text(38,550,'Bands use first observed crossings of rows 17, 34 and 51. Totals include pre-command setup.',16,mute)
    items.extend(['</g>','</svg>'])
    return '\n'.join(items)+'\n'
