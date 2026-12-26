"""Generate the two figures from checked numeric summaries, standard library only."""
import json
from pathlib import Path

root=Path(__file__).resolve().parent
data=[json.loads((root/(name+'.json')).read_text()) for name in ('me','mb','skip','joint')]
for zh in (False,True):
    title='强制 IDR 后第一张 P 帧的编码时间' if zh else 'Encode time for the first P frame after a forced IDR'
    out=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 462" role="img">',
         f'<title>{title}</title>','<rect width="920" height="462" fill="#0e1c2d" rx="14"/>',
         '<g font-family="Segoe UI, Microsoft YaHei, sans-serif" fill="#f5f9ff">']
    def label(x,y,text,size=15,color='#f5f9ff',weight=400):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}">{text}</text>')
    label(34,43,title,23,weight=650)
    label(35,76,'各组独立对照 · 每档 33 次 · 短竖线表示 P95' if zh else
          'Separate controls  /  33 events per arm  /  Small tick = P95',16,'#abc2da')
    colors=['#91b7ed','#50dfba']
    for j,s in enumerate(['基线均值','候选均值'] if zh else ['Baseline mean','Candidate mean']):
        label(604+j*147,75,s,16,colors[j],600)
    for t in range(0,33,4):
        x=152+t*22
        out.append(f'<path d="M{x} 119v286" stroke="#25384f"/>')
        label(x-5,432,str(t),14,'#b3c5d9')
    label(876,432,'ms')
    for i,row in enumerate(data):
        y=131+i*72
        label(35,y+21,(['ME 搜索','宏块权重','Skip 阈值','三项联用'] if zh else
                          ['ME','MB weight','Skip','Combined'])[i],17,weight=600)
        for j,key in enumerate(['baseline','candidate']):
            v=row[key]['encoding']['P1']
            w=v['mean_ms']*22
            x=152+v['p95_ms']*22
            z=y+j*24
            out.append(f'<rect x="152" y="{z}" width="{w:.1f}" height="15" rx="3" fill="{colors[j]}"/>')
            out.append(f'<path d="M{x:.1f} {z-1}v17" stroke="#fafafa" stroke-width="2"/>')
            label(max(x,152+w)+9,z+13,f"{v['mean_ms']:.2f}",15,colors[j],600)
    out.append('<path d="M518.67 117v289" stroke="#ffc661" stroke-dasharray="5 4" stroke-width="2.5"/>')
    label(481,109,'16.67 ms',15,'#ffc661',600)
    out.append('</g></svg>')
    (root/('results.zh-CN.svg' if zh else 'results.svg')).write_text('\n'.join(out)+'\n',encoding='utf8')
