
"""Separate palette edition; keep original layout, text and gray panels."""
import copy,html,json,math,struct,sys,hashlib
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from bdx_codec import Reader,enc
sys.stdout.reconfigure(encoding='utf8')
ROOT=Path(__file__).parent
SOURCE=ROOT/'系统架构图_原模板填充版.bdx'
b=SOURCE.read_bytes();source_hash=hashlib.sha256(b).hexdigest()
hl=struct.unpack('>I',b[4:8])[0];header=json.loads(b[8:8+hl]);offset=8+hl;oldlen=header['contentLen']
r=Reader(b[offset:offset+oldlen]);original=r.read(3);assert enc(3,original)==b[offset:offset+oldlen]
doc=copy.deepcopy(original);nodes=doc['nodes'];blank=[i for i,n in enumerate(nodes) if n.get('parentID')=={'sessionID':2,'localID':92}]
palette={'pink':'#FF69B4','cyan':'#00FFFF','yellow':'#FFDA00','green':'#32CD32','orange':'#FF5E0E'}
roles={
 'pink':[85,81,77,73,69,76],
 'cyan':[65,58,54,48,39,2,15,7,9,1,14,64,59,52,46,42,37],
 'yellow':[72,68,61,57,55,50,47,43,38,33,30,26,78,67,63],
 'green':[60,53,49,44,40,35,29,12,10,5,0,8,3,89],
 'orange':[32,27,22,45,17,11,6,41],
}
def argb(c):return 0xff000000|int(c[1:],16)
coloured=set()
for role,indices in roles.items():
 for i in indices:
  assert i in blank and i not in coloured;coloured.add(i)
  for f in nodes[i]['fillFormat']:f['color']=argb(palette[role])
  for l in nodes[i]['lineFormat']:l['color']=argb(palette[role])
arrow_indices=[20,31,34,28,36,217]
for i in arrow_indices:
 for f in nodes[i]['fillFormat']:f['color']=argb(palette['orange'])
 for l in nodes[i]['lineFormat']:l['color']=argb(palette['orange'])
for i,role in [(25,'pink'),(21,'orange'),(16,'green')]:
 for f in nodes[i]['fillFormat']:f['color']=argb(palette[role])
 for l in nodes[i]['lineFormat']:l['color']=argb(palette[role])
def without_colour(n):
 n=copy.deepcopy(n)
 for key in ('fillFormat','lineFormat'):
  for v in n.get(key,[]):v.pop('color',None)
 return n
assert all(without_colour(n)==without_colour(o) for n,o in zip(nodes,original['nodes']))
protected=[]
for i in blank:
 f=original['nodes'][i]['fillFormat'][0];c=f['color']&0xffffff
 if c in (0xf0f0f0,0xe6e8eb,0xe9eaee,0xffffff):
  assert nodes[i]==original['nodes'][i],i;protected.append(i)
assert all(nodes[i]==original['nodes'][i] for i in range(len(nodes)) if i not in blank)
frame=nodes[126];name='系统架构图_调色版'
raw=enc(3,doc);header['contentLen']=len(raw);hb=json.dumps(header,separators=(',',':')).encode();result=b'bdx2'+struct.pack('>I',len(hb))+hb+raw+b[offset+oldlen:]
(ROOT/(name+'.bdx')).write_bytes(result)
rr=Reader(raw);check=rr.read(3);assert rr.i==len(raw) and enc(3,check)==raw
# Exact path rendering from original geometry blobs. No regenerated boxes or arrows.
SCALE=2
FAMILY='Source Han Sans CN, Noto Sans SC, Microsoft YaHei, sans-serif'
FONTPATH='C:/Windows/Fonts/msyh.ttc';BOLDPATH='C:/Windows/Fonts/msyhbd.ttc'
fonts={}
def font(size,bold):
 key=(size,bold)
 if key not in fonts:fonts[key]=ImageFont.truetype(BOLDPATH if bold else FONTPATH,round(size*SCALE))
 return fonts[key]
def colour(v):return '#'+format(v&0xffffff,'06x')
def path_parts(blob):
 b=bytes(blob);i=0;out=[]
 while i<len(b):
  cmd=b[i];i+=1
  counts={1:2,2:2,3:4,4:6,5:0};count=counts[cmd]
  v=struct.unpack('<'+'f'*count,b[i:i+count*4]);i+=count*4;out.append((cmd,v))
 return out
def transformed(x,y,m):return (m['m00']*x+m['m01']*y+m['m02'],m['m10']*x+m['m11']*y+m['m12'])
def flatten(parts):
 out=[];last=(0.,0.)
 for cmd,v in parts:
  if cmd in (1,2):last=tuple(v);out.append(last)
  elif cmd==4:
   p0=last;c1=v[:2];c2=v[2:4];end=v[4:]
   for j in range(1,41):
    t=j/40;u=1-t;out.append(tuple(u**3*p0[k]+3*u*u*t*c1[k]+3*u*t*t*c2[k]+t**3*end[k] for k in (0,1)))
   last=tuple(end)
  elif cmd==3:
   p0=last;c=v[:2];end=v[2:]
   for j in range(1,41):
    t=j/40;u=1-t;out.append(tuple(u*u*p0[k]+2*u*t*c[k]+t*t*end[k] for k in (0,1)))
   last=tuple(end)
 return out
# Use frame-local coordinates in both exports, exactly as in screenshot 2.
w,h=math.ceil(frame['width']),math.ceil(frame['height']);im=Image.new('RGB',(w*SCALE,h*SCALE),'white');dr=ImageDraw.Draw(im)
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',f'<rect width="{w}" height="{h}" fill="white"/>']
measurements=[]
for i in sorted(blank,key=lambda j:nodes[j]['layer']):
 n=nodes[i];m=n['transform'];ww=n['width'];hh=n['height'];fill=n['fillFormat'][0];line=n['lineFormat'][0]
 svg.append(f'<g data-node="{i}" transform="matrix({m["m00"]} {m["m10"]} {m["m01"]} {m["m11"]} {m["m02"]} {m["m12"]})">')
 for geom in n['geometries']:
  parts=path_parts(geom['blob']);pts=flatten(parts)
  fc=colour(fill['color']) if geom['isFill'] and geom['isClosed'] and not fill['transparent'] else 'none'
  # The provided Boardmix screenshot displays filled rectangular cards without outlines.
  # Preserve all native fields; reproduce that display treatment in the preview only.
  lc=colour(line['color']) if geom['isLine'] and n.get('basicShapeType') not in (1,2) and not line['transparent'] and line.get('fLineWidth',0)>0 else 'none'
  lw=line.get('fLineWidth',0);radius=n.get('cornerRadius',0)
  if n.get('basicShapeType')==2 and radius:
   svg.append(f'<rect x="0" y="0" width="{ww}" height="{hh}" rx="{radius}" fill="{fc}" stroke="{lc}" stroke-width="{lw}"/>')
   x,y=transformed(0,0,m);x2,y2=transformed(ww,hh,m)
   dr.rounded_rectangle((round(x*SCALE),round(y*SCALE),round(x2*SCALE),round(y2*SCALE)),radius=round(radius*SCALE),fill=fc if fc!='none' else None,outline=lc if lc!='none' else None,width=max(1,round(lw*SCALE)))
  else:
   path=' '.join({1:'M',2:'L',3:'Q',4:'C',5:'Z'}[c]+' '.join(str(round(x,5)) for x in v) for c,v in parts)+(' Z' if geom['isClosed'] else '')
   svg.append(f'<path d="{path}" fill="{fc}" stroke="{lc}" stroke-width="{lw}"/>')
   pixels=[tuple(round(z*SCALE) for z in transformed(x,y,m)) for x,y in pts]
   if fc!='none':dr.polygon(pixels,fill=fc)
   if lc!='none':dr.line(pixels+([pixels[0]] if geom['isClosed'] else []),fill=lc,width=max(1,round(lw*SCALE)))
 ti=n.get('textInfo',[{}])[0];value=bytes(ti.get('content',[])).decode('utf8');style=ti.get('styles',[{}])[0]
 if value:
  size=style['ffontSize'];preview_bold=style.get('bold',False) and size>14;f=font(size,preview_bold);fg=colour(style['foreground']);lines=value.split('\n');lh=size*ti['paragraphStyles'][0]['spacing'].get('line',1.25)
  y=(hh-len(lines)*lh)/2 if ti['vAlignTypes']==3 else (hh-len(lines)*lh if ti['vAlignTypes']==2 else 0)
  # The brace text area begins to the right of its 24px geometric spine.
  x0=24 if n.get('basicShapeType')==23 else 0;area_w=ww-x0
  for s in lines:
   tw=dr.textlength(s,font=f)/SCALE;assert tw<=area_w+1,(i,s,tw,area_w)
   x=x0+(area_w-tw)/2 if ti['aliginTypes']==3 else (x0+area_w-tw if ti['aliginTypes']==2 else x0)
   measurements.append((i,s,tw,area_w))
   # Source Han Sans CN is the preserved native family; the bitmap uses system CJK fallback.
   svg.append(f'<text x="{x}" y="{y+size}" fill="{fg}" font-family="{FAMILY}" font-size="{size}" font-weight="{700 if preview_bold else 400}">{html.escape(s)}</text>')
   xx,yy=transformed(x,y+size*.08,m);dr.text((round(xx*SCALE),round(yy*SCALE)),s,font=f,fill=fg,anchor='lt');y+=lh
 svg.append('</g>')
svg.append('</svg>');(ROOT/(name+'.svg')).write_text('\n'.join(svg),encoding='utf8');im.save(ROOT/(name+'.png'))
# Presentation crop excludes only the original frame title/header and white margins.
crop=(132,200,1634,1546);diagram=im.crop(tuple(round(v*SCALE) for v in crop));diagram.save(ROOT/(name+'_主体.png'));diagram.resize((1202,1077),Image.Resampling.LANCZOS).save(ROOT/'调色版预览.png')

assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==source_hash
report={'palette':palette,'module_counts':{k:len(v) for k,v in roles.items()},'recoloured_arrows':len(arrow_indices),'recoloured_braces':3,'unchanged_gray_and_white_nodes':len(protected),'source_unchanged':True,'layout_text_and_font_unchanged':True,'native_roundtrip':'PASS'}
(ROOT/'调色版校验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
(ROOT/'调色版说明.md').write_text('''# 调色版说明

以原模板填充版另存生成，未覆盖原文件。文字、布局、尺寸、分组、箭头方向和灰色底板保持不变。

| 配色 | 用途 |
| --- | --- |
| `#FF69B4` 粉色 | 顶部业务应用 |
| `#00FFFF` 青色 | 后端服务、技术框架、数据接入 |
| `#FFDA00` 黄色 | 任务管理、分析结果、结果应用 |
| `#32CD32` 绿色 | 基础数据、输入资源、基础环境 |
| `#FF5E0E` 橙色 | 算法与规则模块、箭头 |

右侧括号使用对应分区的粉色、橙色和绿色。正文继续使用深色，灰色底板、灰色侧栏与白色分组底板保留。

交付：原生可编辑 BDX、SVG 矢量图、完整 PNG、主体 PNG 和缩略预览。原生文件经过二进制完整读取和重编码一致性校验；尚未在 Boardmix 应用中验证导入。PNG / SVG 延用用户参考截图的平面无边框效果。
''',encoding='utf8')
print(json.dumps(report,ensure_ascii=False));print('Exported',name)
