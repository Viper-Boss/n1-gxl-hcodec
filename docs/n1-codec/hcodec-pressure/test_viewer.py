"""Run the actual viewer decision code in Node with synthetic receiver counters."""
import subprocess
import sys
from pathlib import Path

source = (Path(sys.argv[1]) / 'viewer.html').read_text()
decision = source[source.index("  if(targetBuffer>0"):source.index("  if(await post('record'")]
test = """
const assert = require('node:assert/strict')
function policy(targetBuffer, receiver) {
 const tx = {receiver}
 let previous = null, calm = 0
 return function (row) {
""" + decision + """
   return receiver.jitterBufferTarget
 }
}
const base = {framesReceived:10, framesDecoded:10, totalDecodeTime:0.01,
              framesDropped:0, freezeCount:0}
for(const change of [{framesDropped:1},{freezeCount:1},{framesReceived:11},
                     {framesDecoded:11,framesReceived:11,totalDecodeTime:0.023}]) {
 const update = policy(12, {jitterBufferTarget:12})
 assert.equal(update(base),12)
 let r = {...base,...change}
 assert.equal(update(r),32)
 for(let n=1;n<=5;n++) {
   r = {...r,framesReceived:r.framesReceived+1,framesDecoded:r.framesDecoded+1,
        totalDecodeTime:r.totalDecodeTime+0.002}
   assert.equal(update(r), n===5 ? 12 : 32)
 }
}
const disabled = policy(0, {jitterBufferTarget:0})
disabled(base)
assert.equal(disabled({...base,framesDropped:1}),0)
assert.equal(policy(12,{})(base),undefined)
console.log("PASS viewer drop, freeze, stall, decode, recovery and disabled paths")
"""
subprocess.run(['node','-e',test],check=True)
