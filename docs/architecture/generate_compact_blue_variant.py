
"""Muted palette, pale-blue panels, and localized whitespace reduction."""
import copy,html,json,math,struct,sys,hashlib
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from bdx_codec import Reader,enc
sys.stdout.reconfigure(encoding='utf8')
ROOT=Path(__file__).parent;SOURCE=ROOT/'系统架构图_调色版.bdx'
b=SOURCE.read_bytes();source_hash=hashlib.sha256(b).hexdigest();hl=struct.unpack('>I',b[4:8])[0];header=json.loads(b[8:8+hl]);offset=8+hl;oldlen=header['contentLen']
r=Reader(b[offset:offset+oldlen]);original=r.read(3);assert enc(3,original)==b[offset:offset+oldlen]
doc=copy.deepcopy(original);nodes=doc['nodes'];blank=[i for i,n in enumerate(nodes) if n.get('parentID')=={'sessionID':2,'localID':92}]
palette={'pink':'#D993B5','cyan':'#86BDC7','yellow':'#D7BA6B','green':'#92B78D','orange':'#D59A76'}
old_palette={'pink':'#FF69B4','cyan':'#00FFFF','yellow':'#FFDA00','green':'#32CD32','orange':'#FF5E0E'}
def argb(c):return 0xff000000|int(c[1:],16)
replace={argb(old_palette[k]):argb(v) for k,v in palette.items()}
base_changed=[]
for i in blank:
 n=nodes[i]
 for key in ('fillFormat','lineFormat'):
  for fmt in n.get(key,[]):
   if fmt['color'] in replace:fmt['color']=replace[fmt['color']]
 for fmt in n.get('fillFormat',[]):
  if fmt['color']&0xffffff in (0xf0f0f0,0xe6e8eb,0xe9eaee):
   fmt['color']=argb('#DAE7F3' if i in (82,86) else '#EAF2FA');base_changed.append(i)
# A darker muted orange strengthens direction without neon saturation.
for i,c in [(20,'#A86945'),(31,'#A86945'),(34,'#A86945'),(28,'#A86945'),(36,'#A86945'),(217,'#A86945'),(25,'#B36B91'),(21,'#A86945'),(16,'#64885E')]:
 for key in ('fillFormat','lineFormat'):
  for fmt in nodes[i].get(key,[]):fmt['color']=argb(c)
# Keep all positions in X and preserve original card dimensions.
def move(i,dy):nodes[i]['transform']['m12']+=dy
def resize_height(i,new_height):
 n=nodes[i];scale=new_height/n['height'];n['height']=new_height
 for g in n.get('geometries',[]):
  raw=bytearray(g['blob']);p=0
  while p<len(raw):
   cmd=raw[p];p+=1;count={1:2,2:2,3:4,4:6,5:0}[cmd]
   for j in range(1,count,2):
    at=p+j*4;y=struct.unpack_from('<f',raw,at)[0];struct.pack_into('<f',raw,at,y*scale)
   p+=count*4
  g['blob']=list(raw)
# First marked gap: lift all three white data rows by 20px.
data_rows=[23,19,72,68,61,57,55,50,47,43,66,70,13,38,33,30,26,78,67,63,91,62,60,53,49,44,40,35,29,74]
for i in data_rows:move(i,-20)
resize_height(90,nodes[90]['height']-20)
# Other marked gaps: lift first/second card rows by 20px relative to their titles.
for i in (88,84):
 move(i,-20);resize_height(i,nodes[i]['height']-20)
for i in (56,51):move(i,-20)
processing_cards=[64,59,52,46,42,37,32,27,22,45,17,11,6,41]
for i in processing_cards:move(i,-40)
# Carry the 40px reduction through the lower stack and supporting sidebars.
for i in blank:
 if original['nodes'][i]['transform']['m12']>=1110:move(i,-40)
for i in (82,86,21):resize_height(i,nodes[i]['height']-40)
frame=nodes[126];resize_height(126,frame['height']-40);doc['templateFViewPort']['h']-=40
# Check meaning and grouping stay untouched. All cards retain their original width/height.
for n,o in zip(nodes,original['nodes']):
 assert n.get('textInfo')==o.get('textInfo')
 assert n.get('parentID')==o.get('parentID')
 assert n.get('width')==o.get('width')
 for k in ('m00','m01','m02','m10','m11'):
  if 'transform'in n:assert n['transform'][k]==o['transform'][k]
for i in processing_cards+data_rows:
 assert nodes[i]['width']==original['nodes'][i]['width'] and nodes[i]['height']==original['nodes'][i]['height']
assert all(nodes[i]==original['nodes'][i] for i in range(len(nodes)) if i not in blank and i!=126)
name='系统架构图_浅蓝紧凑版';raw=enc(3,doc);header['contentLen']=len(raw);hb=json.dumps(header,separators=(',',':')).encode();result=b'bdx2'+struct.pack('>I',len(hb))+hb+raw+b[offset+oldlen:]
(ROOT/(name+'.bdx')).write_bytes(result);rr=Reader(raw);dd=rr.read(3);assert rr.i==len(raw) and enc(3,dd)==raw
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
crop=(132,200,1634,1506);diagram=im.crop(tuple(round(v*SCALE) for v in crop));diagram.save(ROOT/(name+'_主体.png'));diagram.resize((1202,1045),Image.Resampling.LANCZOS).save(ROOT/'浅蓝紧凑版预览.png')


assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==source_hash
report={'palette':palette,'panel':'#EAF2FA','sidebars':'#DAE7F3','arrows':'#A86945','title_gap_reduction_px':20,'processing_title_gap_reduction_px':20,'overall_height_reduction_px':40,'text_and_grouping_unchanged':True,'source_unchanged':True,'native_roundtrip':'PASS'}
(ROOT/'浅蓝紧凑版校验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
(ROOT/'浅蓝紧凑版说明.md').write_text('''# 浅蓝紧凑版

基于调色版另存，原版保留。

- 灰色分区底板改为浅蓝 `#EAF2FA`，侧栏改为稍深的浅蓝 `#DAE7F3`；白色分组底板保留。
- 色块从高饱和荧光色调整为低饱和的粉、青、黄、绿、橙色，深色文字保留。
- 箭头改为较深的柔和橙色 `#A86945`，括号随分区调整。
- “数据与结果”标题到首排卡片之间留白减少 20 个原始画布像素。
- “数据接入”和“算法与规则”标题到首排卡片之间留白各减少 20 个原始画布像素。
- 分区底板与侧栏随内容收紧，底部支撑区整体上移，图总高度减少 40 个原始画布像素。
- 卡片宽高、横向排布、文字、分组关系和自底向上的层次保留。

导出原生 BDX、完整 PNG、主体 PNG、SVG 和缩略预览。原生文件通过解码与重新编码一致性检查，尚未在 Boardmix UI 中验证导入。
''',encoding='utf8')
print(json.dumps(report,ensure_ascii=False))
