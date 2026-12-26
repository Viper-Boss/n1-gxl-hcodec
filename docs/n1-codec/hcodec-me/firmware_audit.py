"""Read a local GXL binary and print numeric provenance only. No disassembly."""
import hashlib, json, struct, sys
from pathlib import Path

def audit(path):
    data=Path(path).read_bytes()
    digest=hashlib.sha256(data).hexdigest()
    if digest!="edc596f81d0ff334595ed84172c5cce92769d0572999f1f735c0ef6269a909f6":
        raise ValueError("different firmware")
    words=struct.unpack('<6144I',data)
    # Literal matches are not proof of a firmware register access or its absence.
    return dict(sha256=digest,bytes=len(data),nonzero_words=sum(w!=0 for w in words),
                literal_low16={hex(i):sum((w&65535)==i for w in words)
                               for i in (0x1f51,0x1f6a,0x1f72)})
if __name__=="__main__":
    print(json.dumps(audit(sys.argv[1]),indent=2))
