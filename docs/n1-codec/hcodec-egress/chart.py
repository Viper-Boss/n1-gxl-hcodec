"""Build the report graphic from audited measurements, without external assets."""
from pathlib import Path
import json
from xml.sax.saxutils import escape

def chart(data,live_runs):
    items=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 578" role="img" aria-labelledby="title">',
           '<title id="title">N1 HCODEC \u00b7 ME 160 \u00b7 P1 copy and sender stalls / \u7801\u6d41\u590d\u5236\u4e0e\u53d1\u9001\u505c\u987f</title>',
           '<rect width="1120" height="578" rx="18" fill="#0f1925"/>',
           '<g font-family="Segoe UI, Noto Sans CJK SC, Microsoft YaHei, sans-serif">']
    white='#f3f7fa'
    mute='#abc0d0'
    mint='#5ce2c1'
    amber='#ffbb75'
    def text(x,y,label,size=17,color=white,anchor='start',bold=400):
        items.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{bold}" text-anchor="{anchor}">{escape(str(label))}</text>')
    def rect(x,y,w,h,fill):
        items.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="4" fill="{fill}"/>')
    text(32,50,'N1   /   ME 160     \u2022     P1 copy cost   /   \u7801\u6d41\u590d\u5236\u8017\u65f6',25,bold=700)
    text(32,86,'Without injected pauses   /   \u81ea\u7136\u5b9e\u62cd     \u00b7     Mean ms   /   \u5e73\u5747\u6beb\u79d2',16,mute)
    for i,(label,color) in enumerate([('Kernel  \u5185\u6838',mint),('User packet  \u7528\u6237\u6001',amber),('Other  \u5176\u4ed6','#8aafff')]):
        x=32+i*245
        rect(x,114,20,15,color)
        text(x+30,128,label,16)
    for i,a in enumerate(data['run0']['arms']):
        x=202
        y=158+i*62
        text(32,y+23,['DMA-contig','vmalloc'][i],18)
        edge=a['edge']
        total=edge['residual']['mean']
        k=edge['kcopy']['mean']
        u=edge['ucopy']['mean']
        for n,color in [(k,mint),(u,amber),(total-k-u,'#8aafff')]:
            rect(x,y,n*188,34,color)
            if n>.34:text(x+94*n,y+23,f'{n:.2f}',16,'#101a20','middle',600)
            x+=n*188
        text(x+14,y+23,f'{total:.2f} ms',18,white,bold=600)
    text(32,296,'Residual after subtracting kernel core time   /   \u6574\u5e27\u6263\u9664\u9a71\u52a8\u6838\u5fc3\u51fd\u6570\u540e\u7684\u4f59\u9879',15,mute)
    rect(32,321,1056,1,'#495b70')
    text(32,364,'RTP   /   Sender pause test   /   \u53d1\u9001\u7aef\u6682\u505c\u5bf9\u7167',22,bold=600)
    text(32,393,'3 \u00d7 96 ms   \u00b7   Controlled test only   /   \u4eba\u5de5\u89e6\u53d1\uff0c\u5355\u72ec\u7edf\u8ba1',16,mute)
    for i,a in enumerate(data['run1']['arms']):
        n=a['sender']
        y=438+53*i
        text(32,y,f"Q{a['depth']}",20,white,bold=700)
        text(128,y,f"Full  \u6ee1\u961f\u5217   {n['full']}",17)
        text(327,y,f"Wait for IDR  \u7b49\u5f85\u65f6\u8df3\u5e27   {n['skip']}",17)
        text(655,y,f"Freezes  \u51bb\u7ed3   {a['browser']['freezeCount']}",17)
        text(885,y,f"{a['browser']['presented']:.2f} fps",19,mint,bold=600)
    text(32,546,'1080p60    /    MJPEG 4:2:2    /    VDEC + CPU    /    HCODEC    /    WebRTC',16,mute)
    return '\n'.join(items+['</g></svg>',''])
