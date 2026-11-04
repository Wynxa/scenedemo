
"""Align the accepted pale-blue template with the six functional requirements."""
import copy,html,json,math,struct,sys,hashlib
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from bdx_codec import Reader,enc
sys.stdout.reconfigure(encoding='utf8')
ROOT=Path(__file__).parent;SOURCE=ROOT/'系统架构图_浅蓝紧凑版.bdx'
b=SOURCE.read_bytes();source_hash=hashlib.sha256(b).hexdigest();hl=struct.unpack('>I',b[4:8])[0];header=json.loads(b[8:8+hl]);offset=8+hl;oldlen=header['contentLen']
r=Reader(b[offset:offset+oldlen]);original=r.read(3);assert enc(3,original)==b[offset:offset+oldlen]
doc=copy.deepcopy(original);nodes=doc['nodes'];blank=[i for i,n in enumerate(nodes) if n.get('parentID')=={'sessionID':2,'localID':92}]
labels={
85:'规范文档解析',81:'规则要素抽取',77:'规则组织与管理',73:'目标检测与场景图',69:'高危推理与预警',76:'可视化与证据追溯',
18:'数据与证据',19:'展示\n追溯',55:'目标可视化',50:'场景图展示',47:'风险预警',43:'证据追溯',63:'推理记录',
52:'规范文档解析',45:'规则要素抽取',22:'高危行为推理',17:'规则组织编译',39:'结果与报告 API',
}
for i,value in labels.items():
 assert i in blank
 ti=nodes[i]['textInfo'][0];ti['content']=list(value.encode('utf8'));ti['hintFlag']=True
 for p in ti.get('placeholders',[]):p['range']={'startRange':len(ti['content']),'endRange':len(ti['content'])}
def without_text(n):
 n=copy.deepcopy(n)
 for ti in n.get('textInfo',[]):
  ti.pop('content',None);ti.pop('hintFlag',None)
  for p in ti.get('placeholders',[]):p.pop('range',None)
 return n
assert all(without_text(n)==without_text(o) for n,o in zip(nodes,original['nodes']))
assert all(nodes[i]==original['nodes'][i] for i in range(len(nodes)) if i not in labels)
frame=nodes[126];name='系统架构图_需求对齐版';raw=enc(3,doc);header['contentLen']=len(raw);hb=json.dumps(header,separators=(',',':')).encode();result=b'bdx2'+struct.pack('>I',len(hb))+hb+raw+b[offset+oldlen:]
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
crop=(132,200,1634,1506);diagram=im.crop(tuple(round(v*SCALE) for v in crop));diagram.save(ROOT/(name+'_主体.png'));diagram.resize((1202,1045),Image.Resampling.LANCZOS).save(ROOT/'需求对齐版预览.png')



assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==source_hash
requirement_mapping=[
 {'id':'R1','requirement':'施工安全规范文档解析','application':'规范文档解析','application_node':85,'processing_nodes':[52]},
 {'id':'R2','requirement':'施工安全规则要素抽取','application':'规则要素抽取','application_node':81,'processing_nodes':[45]},
 {'id':'R3','requirement':'施工安全规则组织与管理','application':'规则组织与管理','application_node':77,'processing_nodes':[17,11,6,41]},
 {'id':'R4','requirement':'施工现场目标检测与场景图生成','application':'目标检测与场景图','application_node':73,'processing_nodes':[32,27]},
 {'id':'R5','requirement':'高危行为推理与预警','application':'高危推理与预警','application_node':69,'processing_nodes':[22,47]},
 {'id':'R6','requirement':'推理结果可视化与证据追溯','application':'可视化与证据追溯','application_node':76,'processing_nodes':[55,50,43]},
]
for requirement in requirement_mapping:
 assert bytes(nodes[requirement['application_node']]['textInfo'][0]['content']).decode('utf8')==requirement['application']
report={'requirements':requirement_mapping,'changed_labels':labels,'geometry_palette_font_and_arrows_unchanged':True,'source_unchanged':True,'native_roundtrip':'PASS','scope':'需求对齐的功能架构；完整规则版本与条文追溯仍待完善，非全功能实现声明'}
(ROOT/'需求对齐版校验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print('已调整',len(labels),'处文字；六个顶层模块逐项对应 R1–R6。配色、布局和字体样式未变。')
