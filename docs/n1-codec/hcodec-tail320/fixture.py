"""Generate a synthetic dense desktop with a moving chart. Pillow 12.3.0."""
from PIL import Image, ImageDraw, ImageFont
import random,io,struct,hashlib,math
from pathlib import Path
im=Image.new('RGB',(1920,1080),'#132033')
r=random.Random(320)
d=ImageDraw.Draw(im)
font=ImageFont.load_default(size=16)
for i in range(3):
    x=i*640
    d.rectangle((x+9,14,x+630,1065),fill='#192d44',outline='#42c7ac')
    d.text((x+24,27),'GXL  /  VIDEO LAB     1080P60     PIPELINE     %02d'%i,font=font,fill='#68ecc5')
    for y in range(64,1054,35):
        row='  '.join('%05d %04x  %03d.%03d'%(r.randrange(10000),r.randrange(65536),r.randrange(256),r.randrange(256)) for j in range(3))
        d.text((x+20,y),row,font=font,fill=r.choice(['#b9d2ee','#f5d394','#e8eff5','#82cbd6']))
for k in range(12):
    f=im.copy()
    g=ImageDraw.Draw(f)
    x=690+int(65*math.sin(math.pi*k/6))
    g.rectangle((x,422,x+510,646),fill='#253952',outline='#a4d8ff',width=2)
    for j in range(55):
        h=round(100+71*math.sin(.35*j+k*math.pi/6)+20*math.cos(j))
        g.rectangle((x+j*9+7,637-h,x+j*9+13,638),fill='#5cddbf' if j%2 else '#e49668')
    buf=io.BytesIO()
    f.save(buf,format='JPEG',quality=58,subsampling=1)
    if k==0:blob=b''
    blob+=struct.pack('<I',len(buf.getvalue()))+buf.getvalue()
Path('scene.bin').write_bytes(blob)
print(len(blob)//12-4,hashlib.sha256(blob).hexdigest())
