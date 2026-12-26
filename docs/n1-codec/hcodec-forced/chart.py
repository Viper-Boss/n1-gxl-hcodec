"""Render all six frame positions on a shared time axis."""
import json, math
from pathlib import Path
from html import escape

s=json.loads(Path("summary.json").read_text())
for cn in (False,True):
    def tr(en,zh):return zh if cn else en
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="920" height="510" viewBox="0 0 920 510">',
         '<rect width="920" height="510" rx="18" fill="#0b1a28"/>',
         '<g font-family="system-ui, sans-serif">']
    colors=['#82baff','#57e4bd']
    def text(x,y,value,size=16,color='#f0f7ff',anchor='start',weight=500):
        svg.append(f'<text x="{x}" y="{y}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}" font-size="{size}">{escape(str(value))}</text>')
    text(30,44,tr("Forced IDR and the next five frames","强制关键帧及随后五帧"),26,weight=700)
    text(30,79,tr("Mean encode time (ms)","平均编码耗时（ms）"),17)
    text(402,79,tr("A   Cap off","A   强制上限关闭"),17,colors[0])
    text(630,79,tr("B   Cap at QP 34","B   强制上限 QP 34"),17,colors[1])
    names=['scheduledIDR','P1','P2','P3','P4','P5']
    vals=[[s[arm]['encoding'][name]['mean_ms'] for name in names] for arm in ('baseline','candidate')]
    limit=max(40,math.ceil(max(map(max,vals))/10)*10)
    scale=280/limit
    for value in range(0,limit+1,10):
        y=402-scale*value
        text(55,y+5,value,14,'#94a9bc','end')
        svg.append(f'<path d="M70 {y}H890" stroke="#324459"/>')
    for i,name in enumerate(names):
        x=140+136*i
        text(x,434,'IDR' if i==0 else name,18,anchor='middle',weight=700)
        for j,arm in enumerate(vals):
            v=arm[i]
            h=v*scale
            xx=x-29+j*58
            svg.append(f'<rect x="{xx-24}" y="{402-h:.2f}" width="48" height="{h:.2f}" fill="{colors[j]}" rx="4"/>')
            text(xx,432-h,f'{v:.2f}',15,'#071b28','middle',700)
    y=402-scale*1000/60
    svg.append(f'<path d="M70 {y:.2f}H890" stroke="#ffaf56" stroke-width="2" stroke-dasharray="5 5"/>')
    text(30,479,tr("Dashed line   /   16.67 ms at 60 fps","虚线   /   60 fps 单帧预算 16.67 ms"),16,'#ffbf79')
    text(890,479,tr("33 scheduled refreshes per arm","每组 33 次定点刷新"),16,'#a5bcd2','end')
    svg.append('</g></svg>')
    Path('results'+('.zh-CN' if cn else '')+'.svg').write_bytes(('\n'.join(svg)+'\n').encode())
