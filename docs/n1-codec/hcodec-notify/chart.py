"""Render the six real arms using only verified metrics."""
def chart(data):
    rows=[a for pair in data.values() for a in pair['arms']]
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 800" role="img">',
         '<title>N1 GXL | 1080p60 poll and frame deadlines</title>',
         '<rect width="1100" height="800" rx="24" fill="#0b1524"/>',
         '<g font-family="Segoe UI, Arial, sans-serif" fill="#f3f9ff">']
    def text(x,y,s,size=17,color='#f3f9ff',bold=0):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{700 if bold else 400}">{s}</text>')
    def rect(x,y,w,h,color):
        svg.append(f'<rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" rx="4" fill="{color}"/>')
    mint='#62e4ba'
    blue='#81bcff'
    dim='#adbfda'
    text(36,45,'N1   /   GXL     •     1080p60     /     D',16,mint,1)
    text(35,91,'Wake-to-run and P-frame deadlines',33,bold=1)
    text(36,125,'Hybrid MJPEG  →  H.264      /      Same synthetic scene      /      Dual priority, no affinity pin',18,dim)
    for x,label in [(36,'Experiment'),(256,'To CPU · p95 µs'),(475,'Poll exit · p95 µs'),(690,'Late P / total'),(896,'Chrome · fps')]:
        text(x,179,label,17,dim,1)
    for i,(label,a) in enumerate(zip(['B    Baseline','S    Sync hint','E    Epoll','Q    1 ms slice','J     Combined','B2  Baseline','Q2  1 ms slice','E2   Epoll'],rows)):
        y=227+63*i
        if i%2:rect(20,y-30,1060,58,'#122438')
        m=a['flow']['all']
        f=a['budget']['groups']['all_p']
        text(36,y,label,19,bold=1)
        for x,v,maximum,color in [(256,1000*m['to_cpu']['p95'],1100*max(r['flow']['all']['to_cpu']['p95'] for r in rows),mint),(475,1000*m['exit']['p95'],1100*max(r['flow']['all']['exit']['p95'] for r in rows),blue)]:
            text(x,y,f'{v:.2f}',19)
            rect(x,y+10,164,6,'#344763')
            rect(x,y+10,164*v/maximum,6,color)
        text(690,y,f"{f['late']} / {f['n']}",19,'#ffd387')
        text(896,y,f"{a['browser']['presented']:.2f}",19)
    text(36,741,'To CPU starts at CAPTURE completion entry. Poll exit starts at the final ready check. Late means over 16.67 ms.',16,dim)
    text(36,770,'Fixed dual priority and compact CMA. Chrome counts presented frames. Each bar column uses its own scale.',16,dim)
    return '\n'.join(svg+['</g></svg>',''])
