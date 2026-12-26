"""Generate the bilingual figure from the audited data."""
def chart(data):
    ink='#eef5ff'
    muted='#adc1d7'
    mint='#65e2c0'
    amber='#ffc18c'
    out=['<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="560" viewBox="0 0 1120 560">',
         '<title>HCODEC / ME 320 / ordinary P / 1080p60</title>',
         '<rect width="1120" height="560" rx="20" fill="#0e1c2c"/>',
         '<g font-family="Segoe UI, Noto Sans CJK SC, Microsoft YaHei, sans-serif">']
    def text(x,y,label,c=ink,size=17,bold=400):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{c}" font-weight="{bold}">{label}</text>')
    def bar(y,n,c):
        out.append(f'<rect x="220" y="{y-14}" width="{n*14:.2f}" height="17" rx="4" fill="{c}"/>')
        text(229+n*14,y,f'{n:.2f}',c,15,600)
    text(34,48,'N1   /   ME 320     \u00b7     \u666e\u901a P \u5e27   Ordinary P pictures',ink,27,700)
    text(34,83,'1920 \u00d7 1080   /   MJPEG 60 fps   /   vmalloc CAPTURE   /   RTP Q8   /   1,324 P per arm',muted)
    for x,s in [(34,'\u914d\u7f6e  Scope'),(220,'\u5747\u503c  Mean   /   ms'),(703,'\u8fbe\u6807  On time'),(865,'Chrome'),(990,'\u63a5\u6536 Mbps')]:
        text(x,129,s,muted,16)
    j=0
    for k,run in data.items():
        for i,a in enumerate(run.get('arms',[])):
            y=182+j*78
            p=a['ordinary']
            b=a['browser']
            text(34,y,str(int(k)+1)+'AB'[i],muted)
            text(80,y,'All P  \u5168 P' if a['extend'] else 'P1 only',ink,18,600)
            bar(y-11,p['command_irq_ms'],mint)
            bar(y+14,p['mean_ms'],amber)
            text(707,y,"%.2f%%"%(100*(1-p['above']/p['count'])))
            text(860,y,"%.2f fps"%b['presented'])
            text(1003,y,"%.2f"%b['mbps'])
            j+=1
    out.append('<path d="M453.33 139 V449" stroke="#f0f3f6" stroke-dasharray="4 4"/>')
    text(415,473,'16.67 ms',muted,15)
    text(34,523,'\u25cf   \u786c\u4ef6\u6bb5  HW',mint,17,600)
    text(247,523,'\u25cf   \u6574\u5e27  Full call',amber,17,600)
    text(516,523,'\u8fbe\u6807\u6309\u6574\u5e27\u8ba1\u7b97    /    On time = full call \u2264 1/60 s',muted,16)
    return '\n'.join(out+['</g></svg>',''])
