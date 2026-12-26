"""Regenerate the pace chart using the archived numeric summary."""
def chart(data):
    arms=[a for run in data.values() for a in run['arms']]
    labels=['A   Control','T   Encoder nice','S   RTP spread','V   Jitter target','J   Combined','A2   Control']
    colors=['#97aed0','#8cd1fa','#57e7c8','#efbd65','#ddaafb','#97aed0']
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1110 684" role="img">',
         '<title>Phicomm N1 | Scheduled P1 latency, peak RTP writes and Chrome presentation</title>',
         '<rect width="1110" height="684" rx="20" fill="#101d32"/>',
         '<g font-family="system-ui,sans-serif" fill="#f5f7fa">']
    def label(x,y,t,font=15,color='#dbe8fa'):
        svg.append(f'<text x="{x}" y="{y}" font-size="{font}" fill="{color}">{t}</text>')
    label(36,46,'N1   /   1080p60      •      3 Mbps      •      ME 320      •      P QP ≤ 50',23)
    label(36,80,'33 scheduled P1 calls per arm    /    RTP completion times    /    Browser samples near one second',16)
    cols=[(212,216,'P1 call   /   ms','median — P95 — max'),
          (504,200,'10 ms peak   /   Mbps','RTP writes, no wire overhead'),
          (792,225,'Chrome   /   fps','presentedFrames deltas')]
    upper=max(21,max(a['curve'][1]['call']['peak'] for a in arms)+.7)
    ceiling=max(a['pace']['peaks']['10'] for a in arms)*1.12
    low=min(53,min(min(a['pace']['fps']) for a in arms)-.5)
    high=max(63,max(max(a['pace']['fps']) for a in arms)+.5)
    for x,w,t,s in cols:
        label(x,132,t,18)
        label(x,155,s,13,'#adc0da')
    for j,(a,c) in enumerate(zip(arms,colors)):
        y=200+j*72
        svg.append(f'<path d="M32 {y+36}h1040" stroke="#30415e"/>')
        label(36,y-2,labels[j],17,c)
        label(36,y+20,f'{33-len(a["pace"]["late"])}/33 on time',13)
        def xt(t):return 212+(t-12)*216/(upper-12)
        def line(x1,y1,x2,y2,color,w=1):
            svg.append(f'<path d="M{x1:.2f} {y1:.2f}L{x2:.2f} {y2:.2f}" stroke="{color}" stroke-width="{w}"/>')
        call=a['curve'][1]['call']
        line(xt(1000/60),y-24,xt(1000/60),y+24,'#f58679',2)
        line(xt(call['p50']),y,xt(call['peak']),y,c,3)
        for key,r in [('p50',4),('p95',7),('peak',4)]:
            svg.append(f'<circle cx="{xt(call[key]):.1f}" cy="{y}" r="{r}" fill="{c}"/>')
        label(432,y+5,f'{call["p95"]:.2f}',14,c)
        mb=a['pace']['peaks']['10']
        line(504,y,504+200*mb/ceiling,y,c,13)
        label(704,y+5,f'{mb:.1f}',15,c)
        fps=a['pace']['fps']
        def fy(t):return y+26-52*(t-low)/(high-low)
        line(792,fy(60),1017,fy(60),'#f58679')
        points=' '.join(f'{792+225*k/(len(fps)-1):.1f},{fy(v):.1f}' for k,v in enumerate(fps))
        svg.append(f'<polyline points="{points}" fill="none" stroke="{c}" stroke-width="1.8"/>')
        label(1025,y+5,f'{a["browser"]["presented"]:.2f}',15,c)
    label(36,648,'Red guides   /   16.67 ms and 60 fps          Numbers   /   P1 P95, peak Mbps and mean presentation fps',15)
    return '\n'.join(svg+['</g></svg>'])+'\n'
