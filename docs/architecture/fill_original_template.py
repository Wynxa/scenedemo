
"""Fill the ORIGINAL BDX blank template. Geometry and visual styles are immutable."""
import copy,html,json,math,struct,sys
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from bdx_codec import Reader,enc
sys.stdout.reconfigure(encoding='utf8')
ROOT=Path(__file__).parent
SOURCE=Path(r'E:/MasterDegree/constructionRule/架构图.bdx')
b=SOURCE.read_bytes();headerlen=struct.unpack('>I',b[4:8])[0];header=json.loads(b[8:8+headerlen]);offset=8+headerlen
r=Reader(b[offset:offset+header['contentLen']]);original=r.read(3)
assert enc(3,original)==b[offset:offset+header['contentLen']]
doc=copy.deepcopy(original);nodes=doc['nodes']
# Keys are original node indices, not newly created boxes.
labels={
124:'施工现场不安全行为识别系统架构',
# Top application row; original pink rectangles.
85:'检测任务管理',81:'场景图推理',77:'视频链路分析',73:'规则与模型管理',69:'风险评估报告',76:'智慧监控大屏',25:'应\n用',
# Original service row.
24:'后端服务体系',65:'资源管理 API',58:'任务编排 API',54:'推理调用 API',48:'规则管理 API',39:'报告统计 API',
# Original cross-cutting sidebars and central brace.
82:'数\n据\n与\n模\n型\n管\n理',86:'身\n份\n与\n访\n问\n控\n制',21:'业\n务\n处\n理',
# Original central data-asset region: results above analysis and input.
18:'数据与结果',23:'任务\n管理',19:'结果\n应用',
72:'任务状态',68:'阶段进度',61:'异常记录',57:'父子任务',
55:'目标标注',50:'关系展示',47:'风险统计',43:'报告数据',
13:'分析\n结果',38:'检测对象',33:'目标边界框',30:'关系三元组',26:'场景图结构',78:'工人级风险',67:'图像级汇总',63:'任务阶段',
62:'基础\n数据',60:'图像资产',53:'视频与帧',49:'规范条文',44:'模型权重',40:'风险原型',35:'视觉词表',29:'上下文规则',
# Original lower-left 3x2 and lower-right 4x2 processing groups.
56:'数据接入',64:'图像上传',59:'视频采样',52:'文档解析',46:'数据集管理',42:'资产入库',37:'格式校验',
51:'算法与规则',32:'分层目标检测',27:'场景图生成',22:'风险语义推理',45:'规范要素抽取',17:'规则编译',11:'规则校验',6:'规则发布',41:'版本回滚',
# Original support stack, source row, infrastructure and bottom strip.
2:'PyTorch',15:'Transformers',7:'OpenCV',9:'Flask',1:'MySQL',14:'Vue 3 / Vite',
80:'资源',12:'施工图像 / 现场视频',10:'安全规范 / 模型权重 / 风险原型',
4:'基础',5:'网络通信',0:'CPU / GPU',8:'本地文件系统',3:'操作系统环境',
89:'软硬件运行环境',16:'基\n础\n支\n撑',
}
blank=[i for i,n in enumerate(nodes) if n.get('parentID')=={'sessionID':2,'localID':92}]
assert all(i in blank for i in labels)
for i,value in labels.items():
 ti=nodes[i]['textInfo'][0];ti['content']=list(value.encode('utf8'));ti['hintFlag']=True
 for ph in ti.get('placeholders',[]):ph['range']={'startRange':len(ti['content']),'endRange':len(ti['content'])}
# Enforce the user's requirement: no changes outside text content and its metadata.
def without_content(n):
 n=copy.deepcopy(n)
 for ti in n.get('textInfo',[]):
  ti.pop('content',None);ti.pop('hintFlag',None)
  for p in ti.get('placeholders',[]):p.pop('range',None)
 return n
assert len(nodes)==len(original['nodes'])
assert all(without_content(a)==without_content(z) for a,z in zip(nodes,original['nodes']))
for i in range(len(nodes)):
 if i not in labels:assert nodes[i]==original['nodes'][i]
# Focus the viewport on the filled original frame, preserving all frames and nodes.
frame=nodes[126];m=frame['transform'];doc['templateFViewPort']={'x':m['m02'],'y':m['m12'],'w':frame['width'],'h':frame['height']}
raw=enc(3,doc);header['contentLen']=len(raw);hb=json.dumps(header,separators=(',',':')).encode();suffix=b[offset+original_header_len:] if False else b[offset+json.loads(b[8:8+headerlen])['contentLen']:]
result=b'bdx2'+struct.pack('>I',len(hb))+hb+raw+suffix
name='系统架构图_原模板填充版'
(ROOT/(name+'.bdx')).write_bytes(result)
check=Reader(raw);decoded=check.read(3);assert check.i==len(raw) and enc(3,decoded)==raw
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
crop=(132,200,1634,1546);diagram=im.crop(tuple(round(v*SCALE) for v in crop));diagram.save(ROOT/(name+'_主体.png'));diagram.resize((1202,1077),Image.Resampling.LANCZOS).save(ROOT/'原模板填充预览.png')
(ROOT/'template-label-map.json').write_text(json.dumps({str(i):s for i,s in labels.items()},ensure_ascii=False,indent=2),encoding='utf8')
report={'original_nodes':len(nodes),'blank_template_nodes':len(blank),'filled_text_nodes':len(labels),'modified_geometry_nodes':0,'modified_colour_nodes':0,'modified_font_style_nodes':0,'modified_arrow_nodes':0,'native_roundtrip':'PASS','source_unchanged':SOURCE.read_bytes()==b,'bottom_up_order':['软硬件运行环境','基础设施与输入资源','技术框架','数据接入和算法与规则','基础数据与分析结果','后端服务体系','业务应用']}
(ROOT/'template-preservation-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(report,ensure_ascii=False));print('Exported',name,'BDX, SVG and PNG')
