"""Generate the two report figures from the published numbers."""
import json
from pathlib import Path

root = Path(__file__).resolve().parent
data = json.loads((root / 'summary.json').read_text())

def draw(zh):
    def t(en, cn):
        return cn if zh else en
    title = t('The first P after each periodic IDR', '每个周期关键帧后的首张 P 帧')
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 490" role="img">',
           f'<title>{title}</title>', '<rect width="960" height="490" rx="16" fill="#101e31"/>',
           '<g font-family="system-ui, sans-serif" fill="#f7fbff">']
    def label(x,y,v,size=16,color="#f7fbff",bold=400):
        out.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{bold}">{v}</text>')
    label(36,48,title,28,bold=650)
    label(36,81,t('Mean HCODEC time in ms   /   GOP 60   /   Startup pair excluded',
                  '平均 HCODEC 耗时（毫秒）  /  GOP 60  /  排除启动时的首对帧'),17,"#bbcee4")
    for i,(name,desc) in enumerate([('baseline',t('A   Mode 0 + adaptive','A   模式 0 + 自适应校正')),
                                    ('candidate',t('B   Mode 3 + raw CPU','B   模式 3 + CPU 原始软解'))]):
        y=126+175*i
        label(36,y,desc,18,'#e2ecf8',600)
        label(835,y,t('Over budget','超时帧数'),15,'#bbcee4')
        for j,(k,tag) in enumerate([('periodicIDR','IDR'),('postIDR',t('First P','首张 P')),('ordinary',t('Other P','其他 P'))]):
            f=data[name]['encoding'][k]
            w=f['mean_ms']*19
            h=y+17+41*j
            label(36,h+19,tag)
            out.append(f'<rect x="148" y="{h}" width="{w:.2f}" height="25" rx="3" fill="#a8bdd8"/>')
            out.append(f'<rect x="148" y="{h}" width="{19*f["command_irq_ms"]:.2f}" height="25" rx="3" fill="#42d5b8"/>')
            label(round(158+w),h+19,format(f["mean_ms"],'.2f'),17,bold=600)
            label(835,h+19,f'{f["above"]} / {f["count"]}',16,'#ffca75' if j==1 else '#f7fbff')
    x=148+19*1000/60
    out.append(f'<path d="M{x:.2f} 134 V437" stroke="#ffca75" stroke-width="2.5" stroke-dasharray="5 4"/>')
    label(426,121,'16.67 ms',16,'#ffca75',600)
    label(36,470,t('■  Command → IRQ','■  发命令 → 中断'),16,'#42d5b8')
    label(260,470,t('■  Remaining time inside encode call','■  编码调用内其余时间'),16,'#bbcee4')
    label(747,470,'N1   /   1080p60',16,'#bbcee4')
    out.extend(['</g>','</svg>',''])
    return '\n'.join(out)

if __name__=='__main__':
    for zh, suffix in [(False,''),(True,'.zh-CN')]:
        (root / ('gop'+suffix+'.svg')).write_bytes(draw(zh).encode())
