"""Build a text edge mask for the exact 12-frame desktop replay. Pillow 12.3."""
import hashlib, io, struct, gzip, base64, json, sys
from pathlib import Path
from PIL import Image

def make(blob):
    assert hashlib.sha256(blob).hexdigest()=='42e492391a598e6be069c64f0cc13ef2202dcf238866f896bd18bbcd9274811a'
    result=None
    for k in range(12):
        n,=struct.unpack('<I',blob[:4])
        im=Image.open(io.BytesIO(blob[4:4+n]))
        blob=blob[4+n:]
        im.draft('L',im.size)
        assert im.mode=='L' and im.size==(1920,1080)
        y=im.tobytes()
        edges=[]
        # Keep both outside columns of static text. Exclude borders and chart.
        for top in range(64,1056,32):
            for x in [*range(32,608,32), *range(1312,1888,32)]:
                for i in range(8):
                    for j in range(1,8):
                        pixel=(top+i)*1920+x+j
                        tile=(top//32*60+x//32)*64+i*8+j
                        diff=y[pixel]-y[pixel-1]
                        if abs(diff)>=32:
                            edges.append((tile,diff))
        if result is None:result=edges
        assert edges==result
    assert not blob and len(result)>500
    return result

if __name__=='__main__':
    raw=gzip.decompress(Path(sys.argv[1]).read_bytes())
    data=make(raw)
    Path('text-edges.json').write_text(json.dumps(data,separators=(',',':'))+'\n',encoding='ascii')
    print(len(data),sum(abs(x[1]) for x in data))
