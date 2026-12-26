"""Rebuild the bilingual report's measurement chart from the checked summaries."""
def chart(data):
    rows=[a for run in data.values() for a in run['arms']]
    labels=['A / original','T / typed','S / Skip','Q / QP tiers','R / text','J / R + Skip','I / inter','X / R + inter','X2 / repeat','B / budget']
    s=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1050 690" role="img">',
       '<title>Phicomm N1 | H.264 byte allocation and live browser results</title>',
       '<rect width="1050" height="690" rx="18" fill="#0e1c2d"/>',
       '<g font-family="system-ui,sans-serif" fill="#edf6ff">']
    def text(x,y,t,size=16,fill='#edf6ff',align='start'):
        s.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{align}">{t}</text>')
    def rect(x,y,w,h,c):
        s.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{h}" rx="2" fill="{c}"/>')
    text(36,45,'N1   /   1080p60     •     ME 320     •     P QP ≤ 50',25)
    text(36,78,'GXL    +    2 CPU workers     /     H.264    /    WebRTC    /    Chrome',16,'#a3bddb')
    for x,t in [(36,'Run'),(214,'P frames'),(330,'IDR')]:
        if x>36:rect(x-20,109,12,12,'#58d3c4' if x==214 else '#ffbb6a')
        text(x,122,t)
    for x,t in [(645,'Mbps'),(760,'View fps'),(883,'P95 ms'),(1010,'Text %')]:text(x,122,t,16,'#aec4df','end')
    for i,(a,name) in enumerate(zip(rows,labels)):
        y=158+i*47
        if i%2==1:rect(24,y-25,1000,38,'#16283d')
        text(36,y,name)
        p=a['rate']['p_mbps']*82
        rect(194,y-14,p,16,'#58d3c4')
        rect(194+p,y-14,a['rate']['idr_mbps']*82,16,'#ffbb6a')
        for x,v,f in [(645,a['capture']['encoded_mbps'],3),(760,a['browser']['presented'],2),
                      (883,a['browser']['p95_ms'],1),(1010,a['quality16']['p1_60']['contrast']*100,2)]:
            text(x,y,f'{v:.{f}f}',17,'#f6f9ff','end')
    s.append('<path d="M440 132V599" stroke="#fff" stroke-width="2" stroke-dasharray="4 4"/>')
    text(440,625,'3 Mbps',15,'#f6f9ff','middle')
    text(36,662,'Synthetic MJPEG loop   •   P95 from source timestamp to expected display   •   Quality over P1–P60',16,'#aec4df')
    return '\n'.join(s+['</g></svg>'])+'\n'
