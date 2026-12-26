"""Render the six real arms using only verified metrics."""
def chart(data):
    rows=[a for pair in data.values() for a in pair['arms']]
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 670" role="img">',
         '<title>N1 GXL | 1080p60 Submission path and event deferral</title>',
         '<rect width="1100" height="670" rx="24" fill="#0b1524"/>',
         '<g font-family="Segoe UI, Arial, sans-serif" fill="#f3f9ff">']
    def text(x,y,s,size=17,color='#f3f9ff',bold=0):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{700 if bold else 400}">{s}</text>')
    def rect(x,y,w,h,color):
        svg.append(f'<rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" rx="4" fill="{color}"/>')
    mint='#62e4ba'
    blue='#81bcff'
    dim='#adbfda'
    text(36,45,'N1   /   GXL     •     1080p60     /     D + Q + R',16,mint,1)
    text(35,91,'QBUF, worker dispatch and event deferral',33,bold=1)
    text(36,125,'Hybrid MJPEG  →  H.264      /      Same synthetic scene      /      Dual priority, 1 ms slice, no pin',18,dim)
    for x,label in [(36,'Experiment'),(256,'QBUF peak · ms'),(475,'Dispatch peak (ms)'),(690,'Late P / total'),(896,'Chrome · fps')]:
        text(x,179,label,17,dim,1)
    for i,(label,a) in enumerate(zip(['R      Base','SN    Fixed','N      Nice +3','E      Event','NE    Both','SN2  Fixed'],rows)):
        y=227+63*i
        if i%2:rect(20,y-30,1060,58,'#122438')
        m=a['flow']['all']
        f=a['budget']['groups']['all_p']
        text(36,y,label,19,bold=1)
        for x,v,maximum,color in [(256,a['submission']['all']['qbuf']['max'],1.1*max(r['submission']['all']['qbuf']['max'] for r in rows),mint),(475,a['submission']['all']['dispatch']['max'],max(x['submission']['all']['dispatch']['max'] for x in rows)*1.1,blue)]:
            text(x,y,f'{v:.2f}',19)
            rect(x,y+10,164,6,'#344763')
            rect(x,y+10,164*v/maximum,6,color)
        text(690,y,f"{f['late']} / {f['n']}",19,'#ffd387')
        text(896,y,f"{a['browser']['presented']:.2f}",19)
    text(36,610,'QBUF and dispatch overlap. Dispatch spans device_run to worker entry. Late P exceeds 16.67 ms.',16,dim)
    text(36,639,'Fixed dual priority and compact CMA. Chrome counts presented frames. Each bar column uses its own scale.',16,dim)
    return '\n'.join(svg+['</g></svg>',''])
