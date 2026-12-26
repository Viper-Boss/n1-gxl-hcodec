"""Deterministic chart. QP averages use all 33 scheduled cycles, text uses 16."""
def chart(data):
    arms=[a for run in data.values() for a in run['arms']]
    colors=['#9cb8dd','#f3ba58','#c7a0ff','#62e8bb']
    names=['A   Control','L   Forecast','P   QP ramp','J   Combined']
    s=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1030 710" role="img">',
       '<title>N1 H.264 | IDR to P60 | Per-position QP and text contrast</title>',
       '<rect width="1030" height="710" rx="18" fill="#0d192b"/>',
       '<g font-family="system-ui,sans-serif" fill="#f0f6ff">']
    def label(x,y,t,size=16,color='#e4edfa',anchor='start'):
        s.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}">{t}</text>')
    label(40,42,'N1  /  1080p60     •     IDR to P60',26)
    for i,(a,c,n) in enumerate(zip(arms,colors,names)):
        label(42+245*i,80,n,18,c)
        rate=a['capture']['encoded_mbps']
        score=100*a['quality16']['p1_60']['contrast']
        label(42+245*i,106,f'{rate:.3f} Mbps   /   {score:.2f}% text',15)
    for y,lo,hi,title in [(174,30,50,'Requested QP   /   33 cycles'),(455,65,100,'Text contrast (%)   /   16 cycles')]:
        label(40,y-23,title,17)
        def pt(i,v):
            return (84+15*i,y+(hi-v)*177/(hi-lo))
        for i in range(0,61,10):
            x=84+15*i
            label(x,y+202,'IDR' if not i else 'P'+str(i),14,'#b4c7dc','middle')
            s.append(f'<path d="M{x} {y}v177" stroke="#23364e"/>')
        for v in range(lo,hi+1,5):
            _,h=pt(0,v)
            label(66,h+5,v,14,'#aec3de','end')
            s.append(f'<path d="M84 {h}h900" stroke="#344860"/>')
        if lo==65:
            _,h=pt(0,85)
            s.append(f'<path d="M84 {h}h900" stroke="#ddeaff" stroke-dasharray="7 5"/>')
        for j,(a,c) in enumerate(zip(arms,colors)):
            values=[r['qp'] for r in a['curve']] if lo==30 else [r['contrast']*100 for r in a['quality16']['positions']]
            points=' '.join(f'{x:.1f},{h:.1f}' for x,h in [pt(i,v) for i,v in enumerate(values)])
            s.append(f'<polyline points="{points}" stroke="{c}" fill="none" stroke-width="2.6"/>')
    label(40,690,'Synthetic desktop    /    ME 320    /    P cap 50    /    Three shared slots    /    Text target 85%',15,'#adc4dd')
    return '\n'.join(s+['</g></svg>'])+'\n'
