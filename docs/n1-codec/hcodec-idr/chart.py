"""Horizontal bars start at zero. Each row has its own scale."""
from pathlib import Path
from html import escape
import json

for cn in (False,True):
    def label(en,zh):return zh if cn else en
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 940 646" width="940" height="646">',
         '<rect width="940" height="646" rx="20" fill="#0c1e2d"/>',
         '<g font-family="system-ui, sans-serif" fill="#eef6ff">']
    def text(x,y,s,size=17,color='#eef6ff',weight=500):
        svg.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}">{escape(s)}</text>')
    text(32,45,label("N1   /   1080p60 hybrid decoding","N1   /   1080p60 混合解码"),27,weight=700)
    text(32,76,label("Each row has its own scale. Lower is better except for fps.","每行独立刻度，除帧率外均为越低越好。"),16,'#a1bbcf')
    colors=['#80b7ff','#52ebbb']
    for i,(sub,title,keys) in enumerate([
        ('idr',label("01    Periodic IDR cap    ·    off → QP 34","01    周期关键帧上限    ·    关闭 → QP 34"),
          [('encoding.P1.mean_ms',label('P1 mean   /   ms','P1 平均耗时   /   ms')),('encoding.P2.mean_ms',label('P2 mean   /   ms','P2 平均耗时   /   ms'))]),
        ('gop',label("02    Feedback enabled    ·    60 → 240 frames","02    启用按需刷新    ·    60 → 240 帧"),
          [('browser.mbps',label('Receive   /   Mbps','浏览器接收   /   Mbps')),('browser.p95_ms',label('P95 latency   /   ms','延迟 P95   /   ms'))]),
        ('accept',label("03    Service engine    ·    default → 4 s","03    独立服务引擎    ·    默认 → 4 秒"),
          [('browser.presented',label('Presented   /   fps','浏览器呈现   /   fps')),('browser.mbps',label('Receive   /   Mbps','浏览器接收   /   Mbps'))])]):
        s=json.loads((Path(sub)/'summary.json').read_text())
        y=120+i*173
        text(32,y,title,20,weight=700)
        for j,(key,name) in enumerate(keys):
            vals=[s[x] for x in ('baseline','candidate')]
            for field in key.split('.'):vals=[x[field] for x in vals]
            text(32,y+47+61*j,name)
            for a,v in enumerate(vals):
                yy=y+18+j*61+a*24
                width=v/max(vals)*452
                text(272,yy+15,'AB'[a],15,colors[a])
                svg.append(f'<rect x="302" y="{yy}" width="{width:.2f}" height="16" rx="5" fill="{colors[a]}"/>')
                text(770,yy+15,f'{v:.2f}',16,colors[a],700)
    text(32,620,label("A then B   /   live input   /   1 frame at 60 fps = 16.67 ms","每组先 A 后 B   /   实时采集   /   60 fps 单帧预算为 16.67 ms"),16,'#a1bbcf')
    svg.append('</g></svg>')
    Path('results'+('.zh-CN' if cn else '')+'.svg').write_bytes(('\n'.join(svg)+'\n').encode())
