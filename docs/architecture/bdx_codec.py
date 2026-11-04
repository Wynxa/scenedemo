
import json,struct
from pathlib import Path
ROOT=Path(__file__).parent
S=json.loads((ROOT/'schema.json').read_text(encoding='utf8'))
class Reader:
 def __init__(self,b):self.b=b;self.i=0
 def u(self):
  n=s=0
  while True:
   x=self.b[self.i];self.i+=1;n|=(x&127)<<s;s+=7
   if x<128:return n
 def read(self,t):
  if t==-1:return bool(self.u())
  if t==-2:x=self.b[self.i];self.i+=1;return x
  if t==-3:n=self.u();return(n>>1)^-(n&1)
  if t==-4:return self.u()
  if t==-5:
   x=self.b[self.i];self.i+=1
   if not x:return 0.0
   v=x|int.from_bytes(self.b[self.i:self.i+3],'little')<<8;self.i+=3
   v=((v>>9)|(v<<23))&0xffffffff
   return struct.unpack('<f',struct.pack('<I',v))[0]
  if t==-6:
   j=self.b.index(0,self.i);v=self.b[self.i:j].decode('utf8');self.i=j+1;return v
  d=S[t]
  if d['kind']==0:return self.u()
  out={}; fields={f['value']:f for f in d['fields']}
  for idx in range(len(fields)+1 if d['kind']==1 else 10000):
   tag=idx+1 if d['kind']==1 else self.u()
   if d['kind']==1 and idx==len(fields):break
   if not tag:break
   f=fields[tag]
   out[f['name']]=[self.read(f['type']) for _ in range(self.u())] if f['array'] else self.read(f['type'])
  return out

def uint(n):
 a=bytearray()
 while n>127:a.append((n&127)|128);n>>=7
 a.append(n);return bytes(a)
def enc(t,v):
 if t in (-1,-4,-2):return uint(int(v)) if t!=-2 else bytes([v])
 if t==-3:return uint((v<<1) if v>=0 else (-v*2-1))
 if t==-5:
  if v==0:return b'\0'
  n=struct.unpack('<I',struct.pack('<f',v))[0];n=((n<<9)|(n>>23))&0xffffffff;return n.to_bytes(4,'little')
 if t==-6:return v.encode('utf8')+b'\0'
 d=S[t]
 if d['kind']==0:return uint(v)
 a=b''
 for f in d['fields']:
  if f['name'] not in v:continue
  a+=uint(f['value']) if d['kind']==2 else b'';x=v[f['name']]
  a+=(uint(len(x))+b''.join(enc(f['type'],z) for z in x)) if f['array'] else enc(f['type'],x)
 return a+(b'\0' if d['kind']==2 else b'')
if __name__=='__main__':
 b=Path(r'E:/MasterDegree/constructionRule/架构图.bdx').read_bytes();r=Reader(b[60:113887]);d=r.read(3)
 print('consumed',r.i,'nodes',len(d['nodes']))
 (ROOT/'template.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
 assert enc(3,d)==b[60:113887],'Roundtrip differs'
 for i,n in enumerate(d['nodes']):
  texts=[bytes(t.get('content',[])).decode('utf8',errors='replace') for t in n.get('textInfo',[])]
  print(i,n.get('objectType'),n.get('width'),n.get('height'),n.get('transform'),repr('|'.join(texts)))
