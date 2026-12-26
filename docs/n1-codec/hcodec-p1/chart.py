"""SVG from the per-position means, independent of the live harness."""
import json
from pathlib import Path
base=Path(__file__).resolve().parent
s=json.loads((base/'summary.json').read_text())
def draw(zh):
    def t(en,cn):return cn if zh else en
    title=t('First five P frames after periodic IDRs','周期关键帧之后的五张 P 帧')
    out=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 530" role="img">',
         f'<title>{title}</title><rect width="960" height="530" rx="14" fill="#112239"/>',
         '<g font-family="system-ui,sans-serif" fill="#e5edf6">']
    def label(x,y,v,size=17,color="#e5edf6",anchor="start"):
        out.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" text-anchor="{anchor}">{v}</text>')
    label(36,47,title,28)
    colors=['#7bc4ff','#44dcb3']
    label(37,83,t('■ A  Original QP','■ A  原始 QP'),18,colors[0])
    label(310,83,t('■ B  Midpoint on P1','■ B  首张 P 帧取中点'),18,colors[1])
    for panel,field in enumerate(['mean_ms','h264']):
        start=70+465*panel
        label(start,137,[t('Mean encode call · ms','平均编码耗时 · 毫秒'),t('Mean output · kB','平均输出大小 · 千字节')][panel],19)
        values=[[s[k]['encoding'][f'P{i}'][field]/(1000 if panel else 1) for i in range(1,6)] for k in ('baseline','candidate')]
        maximum=max(20 if not panel else 1,max(map(max,values)))*1.2
        for j in range(5):
            x=start+j*79
            label(x+34,473,f'P{j+1}',17,anchor='middle')
            for series in range(2):
                v=values[series][j]
                y=441-270*v/maximum
                left=x+series*35
                out.append(f'<rect x="{left}" y="{y:.2f}" width="30" height="{441-y:.2f}" rx="3" fill="{colors[series]}"/>')
                label(left+15,round(y-9),f'{v:.1f}' if v<100 else f'{v:.0f}',13,colors[series],'middle')
        if panel==0:
            y=441-270*(1000/60)/maximum
            out.append(f'<path d="M45 {y:.2f} H464" stroke="#ffbb61" stroke-width="2" stroke-dasharray="6,5"/>')
            label(33,511,t('Dashed line · 16.67 ms frame budget','虚线 · 每帧 16.67 毫秒预算'),16,'#ffbb61')
    out+=['</g></svg>','']
    return '\n'.join(out)
for zh,lang in [(False,''),(True,'.zh-CN')]:
    (base/f'comparison{lang}.svg').write_bytes(draw(zh).encode())
