"""Loopback only. Decode synthetic Annex B in a disposable Chrome profile."""
import base64,json,struct,sys,gzip,tempfile,subprocess,threading,secrets,time,os
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
import numpy as np
from measure import references
page="""<!doctype html><meta charset=utf-8><script>
const send=async r=>fetch(location.pathname,{method:'POST',body:JSON.stringify(r)});
async function run(){
 const buf=await (await fetch('input')).arrayBuffer(),data=new DataView(buf);
 const refs=new Uint8Array(await (await fetch('refs')).arrayBuffer());
 const edges=await (await fetch('edges')).json();
 const rows=[],sleep=()=>new Promise(r=>setTimeout(r,2));
 let failures=0;
 for(const hw of ['prefer-hardware','prefer-software']){
   let wait=[],err=null,fmt=null;
   const decoder=new VideoDecoder({error:e=>{err=e.name},output:f=>{
     const index=f.timestamp;
     wait.push((async()=>{
      try{
       if(!['NV12','I420','I420A'].includes(f.format)||f.displayWidth!==1920||f.displayHeight!==1080)throw Error('format');
       fmt=f.format;
       const b=new Uint8Array(f.allocationSize()),[y]=await f.copyTo(b);
       let sse=0,top=0,hi=0,p=0,signed=0,base=ph[index]*130560;
       const tiles=new Uint8Array(130560);
       for(let j=0;j<=1056;j+=32)for(let x=0;x<1920;x+=32)for(let dy=0;dy<8;dy++){
         let pos=y.offset+(j+dy)*y.stride+x;
         for(let i=0;i<8;i++,p++){
          const a=tiles[p]=b[pos+i],d=a-refs[base+p];
          sse+=d*d;if(j===0)top+=d*d;
         }
       }
       for(let i=0;i<1920;i++)hi=Math.max(hi,b[y.offset+i]);
       for(const [i,g] of edges)signed+=Math.sign(g)*(tiles[i]-tiles[i-1]);
       rows.push([index,sse,top,hi,signed]);
      }catch(e){err=e.message}
      finally{f.close()}
     })());
   }});
   const cfg={codec:'CODEC',codedWidth:1920,codedHeight:1080,hardwareAcceleration:hw};
   if(!(await VideoDecoder.isConfigSupported(cfg)).supported){await send({skip:hw});continue}
   decoder.configure(cfg);
   let pos=0;
   const ph=[];
   rows.length=0;
   for(let j=0;j<1440;j++){
     const n=data.getUint32(pos,true);ph.push(data.getUint8(pos+4));pos+=5;
     decoder.decode(new EncodedVideoChunk({type:KEYS.includes(j)?'key':'delta',timestamp:j,data:new Uint8Array(buf,pos,n)}));pos+=n;
     while(!err && (decoder.decodeQueueSize>5 || j-rows.length>16))await sleep();
     if(err)throw Error(err);
   }
   await decoder.flush();await Promise.all(wait);decoder.close();if(err)throw Error(err);
   await send({hw,fmt,rows});
 }
 await send({done:true});
}
run().catch(e=>send({error:e.message}));
</script>"""
def play(k,x):
    rows=list(map(json.loads,gzip.open(f'run{k}.jsonl.gz')))
    a=next(i for i,r in enumerate(rows) if r['kind']=='phase' and (960+r['variant'])==x)
    f=[v for r in rows[a:] if r['kind']=='frames' for v in r['batch']]
    b=Path(f'tap{k}-{x}.bin').read_bytes()
    p=0;stream=[]
    refs=references()
    for j in range(2160):
        ns,n=struct.unpack_from('<qI',b,p);p+=12
        if j>=720:
            stream.append(struct.pack('<IB',n,list(refs).index(f[j][3]))+b[p:p+n])
        p+=n
    off=stream[0].index(b'\0\0\1\x67')+4
    codec='avc1.'+stream[0][off:off+3].hex()
    mask=Path('text-edges.json')
    if not mask.exists():mask=Path('../hcodec-allp320/text-edges.json')
    contents={'':page.replace('CODEC',codec).replace('KEYS',json.dumps([j-720 for j in range(720,2160) if f[j][1]])).encode(),'edges':mask.read_bytes(),'input':b''.join(stream),
              'refs':b''.join(a.astype('u1').tobytes() for a in refs.values())}
    token='/'+secrets.token_hex(20)+'/'
    result=[]
    class H(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_GET(self):
            if not self.path.startswith(token) or self.path[len(token):] not in contents:return self.send_error(404)
            b=contents[self.path[len(token):]]
            self.send_response(200);self.send_header('Content-Type','text/html' if self.path==token else 'application/octet-stream')
            self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
        def do_POST(self):
            n=int(self.headers['Content-Length'])
            if self.path!=token or self.headers.get('Origin')!=origin or not 0<n<200000:return self.send_error(400)
            result.append(json.loads(self.rfile.read(n)))
            self.send_response(200);self.end_headers()
    chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
    with HTTPServer(('127.0.0.1',0),H) as server,tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        origin=f'http://127.0.0.1:{server.server_port}'
        server.timeout=1
        proc=subprocess.Popen([str(chrome),'--headless=new','--user-data-dir='+tmp,'--disable-extensions','--disable-sync','--disable-background-networking','--no-first-run','--incognito',origin+token],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            start=time.monotonic()
            while time.monotonic()-start<95 and proc.poll() is None:
                server.handle_request()
                if result and ('done' in result[-1] or 'error' in result[-1]):break
        finally:
            if proc.poll() is None:proc.terminate()
            proc.wait(timeout=8)
    for r in result:
        if 'rows' not in r:print(r,flush=True);continue
        r['rows'].sort()
        assert [a[0] for a in r['rows']]==list(range(1440))
        print(k,x,codec,r['hw'],r['fmt'],sum(a[1]>84971520 for a in r['rows']),sum(a[3]>200 for a in r['rows']),flush=True)
    assert result and result[-1].get('done')
    Path(f'chrome{k}-{x}.json.gz').write_bytes(gzip.compress(json.dumps(result,separators=(',',':')).encode(),mtime=0))
if __name__=='__main__':
    for arg in sys.argv[1:]:play(*map(int,arg.split('-')))
