"""Offline plot. Only standard library modules are required."""
def chart(data,pairs):
    bg='#101e2f'
    text='#f1f6fa'
    mute='#a2bbcf'
    cyan='#60dfd0'
    gold='#ffbf80'
    out=['<svg xmlns="http://www.w3.org/2000/svg" width="1140" height="590" viewBox="0 0 1140 590">',
         '<title>N1 | GXL | HCODEC | Heavy replay</title>',
         f'<rect width="1140" height="590" rx="18" fill="{bg}"/>',
         '<g font-family="Segoe UI, Noto Sans CJK SC, Microsoft YaHei, sans-serif">']
    def write(x,y,s,fill=text,size=17,weight=400):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}">{s}</text>')
    def bar(x,y,w,c):
        out.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="12" rx="4" fill="{c}"/>')
    write(35,48,'N1   /   HCODEC     \u00b7     1080p60   /   \u590d\u6742\u573a\u666f\u56de\u653e   Heavy replay',text,26,700)
    write(35,83,'P1 ME 320     \u00b7     vmalloc CAPTURE     \u00b7     RTP Q8     \u00b7     16 scheduled P1 per arm',mute)
    for x,label in [(35,'Arm  \u7ec4\u522b'),(204,'Mean  \u5747\u503c   /   ms'),(601,'P1 hit  \u8fbe\u6807'),(759,'IDR write  \u5199\u5305'),(957,'Chrome  \u5448\u73b0')]:
        write(x,130,label,mute,16)
    k=0
    for run,settings in pairs.items():
        for j,p in enumerate(settings):
            a=data[str(run)]['arms'][j]
            label={0:'Base',1:'DQ',2:'WQ',4:'RTP',7:'All'}[p]
            y=168+44*k
            write(35,y+4,f"{run}{'AB'[j]}   {label}",text if p else mute,17,600)
            e=a['encoding']['P1']
            for dy,num,c in [(-14,e['mean_ms'],cyan),(2,a['split']['regular_calls']['mean'],gold)]:
                bar(204,y+dy,num*10,c)
                write(212+num*10,y+dy+11,f'{num:.2f}',c,14)
            write(612,y+4,str(16-e['above'])+'/16')
            write(763,y+4,"%.2f ms"%a['split']['refresh_tx']['write']['mean'])
            write(966,y+4,"%.2f fps"%a['browser']['presented'])
            k+=1
    out.append('<path d="M370.67 145 V498" stroke="#ffffff" stroke-dasharray="3 3" opacity=".9"/>')
    write(346,520,'16.67 ms',mute,14)
    write(35,558,'\u25cf   P1',cyan,18,600)
    write(163,558,'\u25cf   Other P  \u666e\u901a P',gold,18,600)
    write(547,558,'Full encode call   /   \u6574\u5e27\u7f16\u7801\u8017\u65f6\u542b\u63d0\u4ea4\u548c\u51fa\u961f',mute)
    return '\n'.join(out+['</g></svg>',''])
