
import copy,json,struct,sys,math,html,hashlib
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'architecture'))
from bdx_codec import Reader,enc
ROOT=Path(__file__).parent;SOURCE=Path(r'D:/Download/智能仓储业务流程.bdx');b=SOURCE.read_bytes();hlen=struct.unpack('>I',b[4:8])[0];hdr=json.loads(b[8:8+hlen]);off=8+hlen;oldlen=hdr['contentLen'];rr=Reader(b[off:off+oldlen]);original=rr.read(3);assert enc(3,original)==b[off:off+oldlen]
doc=copy.deepcopy(original);ns=doc['nodes'];FRAME=77;rootid={'sessionID':1,'localID':123};computer={'sessionID':1,'localID':64}
selected=[i for i,n in enumerate(ns) if n.get('parentID') in (rootid,computer)]
labels={9:'规范维护\n人员',10:'现场分析\n人员',11:'业务操作平台',7:'规范接入与规则维护',8:'创建分析任务 / 查询结果',
50:'规范与规则资源管理',52:'分析任务与状态管理',53:'推理模型资源',55:'规范解析与接入服务',70:'要素抽取与规则管理',68:'现场图像 / 视频接入\n视频抽帧与任务编排',64:'模型配置与调用',
84:'规范文档\n上传',78:'文本解析\n条文划分',76:'规则要素\n抽取与核查',62:'规则原型组织\n校验与发布',59:'目标检测\n类别与检测框',61:'关系表示\n对象对应关系',58:'对象—关系—对象\n结构化场景表示',81:'语义对齐\n高危行为推理',56:'风险预警\n结果可视化',
49:'规则版本与发布记录',47:'规范条文与规则来源',66:'规则查看与版本回滚（按需）',45:'任务、媒体与推理记录',75:'任务结果查询',63:'媒体与关系证据'}
P={'cyan':'#86BDC7','orange':'#D59A76','green':'#92B78D','yellow':'#D7BA6B','pink':'#D993B5','base':'#EAF2FA','line':'#A86945'}
def col(s):return 0xff000000|int(s[1:],16)
def fill(i,c):
 for f in ns[i].get('fillFormat',[]):f['color']=col(c)
 for l in ns[i].get('lineFormat',[]):l['color']=col(c)
for i,s in labels.items():
 t=ns[i]['textInfo'][0];t['content']=list(s.encode());t['fontName']={'family':'Microsoft YaHei'};t['hintFlag']=True
 for st in t['styles']:st.update(ffontSize=18.,bold=i in (9,10,11),background=0)
 t['styles']=t['styles'][:1];t['paragraphStyles'][0]['spacing']['line']=1.2
 for p in t.get('placeholders',[]):p['range']={'startRange':len(t['content']),'endRange':len(t['content'])}
for i in [50,52,53,55,70,68,64,84,78]:fill(i,P['cyan'])
for i in [76,59,61,58,81]:fill(i,P['orange'])
for i in [62,49,47,66,45]:fill(i,P['green'])
fill(56,P['pink']);ns[FRAME]['fillFormat'][0]['color']=col(P['base'])
for i in [63,75]:
 ns[i]['fillFormat'][0].update(color=col(P['yellow']),transparent=False)
 t=ns[i]['textInfo'][0];t['aliginTypes']=3;t['vAlignTypes']=3
for i in selected:
 n=ns[i]
 if n.get('objectType')==12 or i in [0,1,6,73]:
  for l in n['lineFormat']:l.update(color=col(P['line']),fLineWidth=2.)
 if i in [0,1,6,73]:n['fillFormat'][0].update(color=col(P['line']),transparent=False)
 if n.get('parentID')==computer:
  for f in n.get('fillFormat',[]):
   if not f['transparent']:f['color']=col(P['cyan'])

# Regular grid: three support cards, two horizontal processing lanes, aligned records.
def box(i,x,y,w,h,text=None):
 n=ns[i];n['transform']={'m00':1.,'m01':0.,'m02':float(x),'m10':0.,'m11':1.,'m12':float(y)};n['width']=float(w);n['height']=float(h)
 n['geometries']=[{'isFill':True,'isLine':True,'isClosed':True,'blob':list(b''.join(bytes([1 if j==0 else 2])+struct.pack('<ff',px,py) for j,(px,py) in enumerate([(0,0),(w,0),(w,h),(0,h)]))),'eFillType':1,'eLineType':1}]
 if text is not None:
  ti=n['textInfo'][0];ti['content']=list(text.encode());ti['placeholders']=[];ti['aliginTypes']=3;ti['vAlignTypes']=3
# Role and platform shapes keep their original paths and dimensions.
for i,x,y in [(9,80,70),(10,1360,70),(11,696,64)]:ns[i]['transform']['m02']=float(x);ns[i]['transform']['m12']=float(y)
box(50,40,250,460,84,'规范解析与规则管理服务\n规范资源、文档解析、要素抽取\n规则组织、校验与版本维护')
box(52,530,250,460,84,'现场感知与高危行为推理服务\n目标检测、关系表示、场景图\n模型资源配置与推理调用')
box(53,1020,250,460,84,'任务编排与结果查询服务\n图像视频接入、抽帧与状态管理\n任务结果与关联证据查询')
# Convert the literal separators above to paragraph breaks.
for i in (50,52,53):
 ti=ns[i]['textInfo'][0];ti['content']=list(bytes(ti['content']).decode().replace('\\n','\n').encode())
for i,x in zip([84,78,76,62],[40,430,820,1210]):box(i,x,400,270,76)
for i,x in zip([49,47,66],[40,530,1020]):box(i,x,540,460,60)
for i,x in zip([59,61,58,81,56],[40,345,650,955,1260]):box(i,x,710,220,80)
for i,x in zip([45,75,63],[40,530,1020]):box(i,x,900,460,60)
box(FRAME,0,0,1520,1040);ns[FRAME]['parentID']={'sessionID':0,'localID':1};ns[FRAME]['fillFormat'][0]['color']=col(P['base'])
base_keep=[9,10,11,50,52,53,84,78,76,62,49,47,66,59,61,58,81,56,45,75,63,FRAME,74]+[i for i in selected if ns[i].get('parentID')==computer]
keep=set(base_keep);new_connections=[];new_labels=[]
def connect(pts,a,z,dashed=False,head=True):
 n=copy.deepcopy(ns[43]);idx=len(ns);n['guid']={'sessionID':3,'localID':2000+idx};n['layer']='y'+str(idx).zfill(4);x,y=pts[0];n['transform']={'m00':1.,'m01':0.,'m02':float(x),'m10':0.,'m11':1.,'m12':float(y)};n['width']=pts[-1][0]-x;n['height']=pts[-1][1]-y
 n['geometries']=[{'isFill':False,'isLine':True,'isClosed':False,'blob':list(b''.join(bytes([1 if j==0 else 2])+struct.pack('<ff',px-x,py-y) for j,(px,py) in enumerate(pts))),'eFillType':1,'eLineType':1}];n['textInfo']=[];n['connLineInfo']['connlineSnapObj']=[ns[a]['guid'],ns[z]['guid']];n['lineFormat'][0].update(color=col(P['line']),lineArrowStart=1,lineArrowEnd=3 if head else 1,dashID=3 if dashed else 1,dashArray=[6.,6.] if dashed else [0.,0.]);ns.append(n);keep.add(idx);new_connections.append(idx);return idx

def label(text,x,y,w,h=30,size=18,bold=False):
 n=copy.deepcopy(ns[63]);idx=len(ns);n['guid']={'sessionID':3,'localID':3000+idx};n['layer']='z'+str(idx).zfill(4);n['fillFormat'][0].update(color=col(P['base']),transparent=False);n['lineFormat'][0]['transparent']=True;ns.append(n);box(idx,x,y,w,h,text);n['textInfo'][0]['styles'][0].update(ffontSize=float(size),bold=bold);n['textInfo'][0]['aliginTypes']=1 if text.startswith(('知识构建链','现场推理链','结果记录与证据查询')) else 3;keep.add(idx);new_labels.append(idx);return idx
label('施工安全知识构建与现场推理业务流程',40,10,1440,40,22,True)
label('规范接入与规则维护',200,94,400,24)
label('创建分析任务 / 查询结果',920,94,400,24)
label('知识构建链',40,352,240,30,20,True)
label('现场推理链：图像 / 视频采样帧输入',40,660,500,30,20,True)
label('结果记录与证据查询',40,858,220,30,20,True)
# Role submission and a shared support-service bus.
connect([(153,130),(696,130)],9,11)
connect([(1360,130),(825,130)],10,11)
connect([(760,220),(760,232),(270,232)],11,50,head=False)
connect([(760,232),(1250,232)],11,53,head=False)
for i,x in [(50,270),(52,760),(53,1250)]:connect([(x,232),(x,250)],11,i)
# Knowledge processing and optional maintenance use aligned, horizontal arrows.
for a,z in zip([84,78,76],[78,76,62]):connect([(ns[a]['transform']['m02']+270,438),(ns[z]['transform']['m02'],438)],a,z)
connect([(1345,476),(1345,510),(270,510),(270,540)],62,49)
connect([(500,570),(530,570)],49,47)
connect([(990,570),(1020,570)],47,66)
# Dedicated dependency channel, entirely outside maintenance cards.
connect([(1480,438),(1500,438),(1500,638),(1065,638),(1065,710)],62,81)
label('生效规则原型供推理调用',1120,608,330,30)
# Scene inference is independent of a new rule-construction run.
for a,z in zip([59,61,58,81],[61,58,81,56]):connect([(ns[a]['transform']['m02']+220,750),(ns[z]['transform']['m02'],750)],a,z)
# Recording and query paths occupy their own channels above/below the record row.
connect([(1370,790),(1370,830),(270,830),(270,900)],56,45,True)
connect([(530,930),(500,930)],75,45)
connect([(270,960),(270,1010),(1250,1010),(1250,960)],45,63,True)
label('保存分析结果',780,804,220,26)
label('关联读取媒体与关系证据',570,984,380,26)
doc['nodes']=[n for i,n in enumerate(ns) if i in keep];doc['templateFViewPort']={'x':0.,'y':0.,'w':1520.,'h':1040.}
name='施工安全业务流程_规整版';raw=enc(3,doc);hdr['contentLen']=len(raw);hb=json.dumps(hdr,separators=(',',':')).encode();(ROOT/(name+'.bdx')).write_bytes(b'bdx2'+struct.pack('>I',len(hb))+hb+raw+b[off+oldlen:]);r=Reader(raw);dd=r.read(3);assert r.i==len(raw) and enc(3,dd)==raw
# Render all original paths, including nested computer icon and open actor paths.
SCALE=3;W=math.ceil(ns[FRAME]['width']);H=math.ceil(ns[FRAME]['height']);im=Image.new('RGB',(W*SCALE,H*SCALE),P['base']);dr=ImageDraw.Draw(im);svg=[];fonts={};fit=[]
def font(size,bold):
 key=(size,bold)
 if key not in fonts:fonts[key]=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc',round(size*SCALE))
 return fonts[key]
def colour(v):return '#'+format(v&0xffffff,'06x')
def parse(blob):
 raw=bytes(blob);i=0;out=[]
 while i<len(raw):
  c=raw[i];i+=1;cnt={1:2,2:2,3:4,4:6,5:0}[c];v=struct.unpack('<'+'f'*cnt,raw[i:i+cnt*4]);i+=cnt*4;out.append((c,v))
 return out
def flattened(parts):
 paths=[];curr=[];last=(0,0)
 for c,v in parts:
  if c==1:
   if curr:paths.append(curr)
   curr=[tuple(v)];last=tuple(v)
  elif c==2:last=tuple(v);curr.append(last)
  elif c in (3,4):
   p0=last;end=v[-2:]
   for j in range(1,41):
    t=j/40;u=1-t;curr.append(tuple(u**3*p0[k]+3*u*u*t*v[k]+3*u*t*t*v[k+2]+t**3*end[k] if c==4 else u*u*p0[k]+2*u*t*v[k]+t*t*end[k] for k in (0,1)))
   last=tuple(end)
 if curr:paths.append(curr)
 return paths
def render(i):
 n=ns[i];m=copy.deepcopy(n['transform'])
 if n.get('parentID')==computer:m['m02']+=ns[11]['transform']['m02'];m['m12']+=ns[11]['transform']['m12']
 def tx(x,y):return (m['m00']*x+m['m01']*y+m['m02'],m['m10']*x+m['m11']*y+m['m12'])
 svg.append(f'<g transform="matrix({m["m00"]} {m["m10"]} {m["m01"]} {m["m11"]} {m["m02"]} {m["m12"]})">')
 for g in n.get('geometries',[]):
  parts=parse(g['blob']);paths=flattened(parts);f=n['fillFormat'][0];l=n['lineFormat'][0];fc=colour(f['color']) if g['isFill'] and g['isClosed'] and not f['transparent'] else 'none';lc=colour(l['color']) if g['isLine'] and not l['transparent'] and l['alpha'] and l.get('fLineWidth',0)>0 else 'none';lw=l.get('fLineWidth',0)
  p=' '.join({1:'M',2:'L',3:'Q',4:'C',5:'Z'}[c]+' '.join(str(round(z,4)) for z in v) for c,v in parts)+(' Z' if g['isClosed'] else '')
  svg.append(f'<path d="{p}" fill="{fc}" stroke="{lc}" stroke-width="{lw}"'+(' stroke-dasharray="6 6"' if l.get('dashID')==3 else '')+'/>')
  for path in paths:
   pp=[tuple(round(v*SCALE) for v in tx(x,y)) for x,y in path]
   if fc!='none':dr.polygon(pp,fill=fc)
   if lc!='none':
    stroke=pp+([pp[0]] if g['isClosed'] else [])
    if l.get('dashID')==3:
     for (ax,ay),(bx,by) in zip(stroke,stroke[1:]):
      length=math.hypot(bx-ax,by-ay)
      if not length:continue
      for start in range(0,math.ceil(length),12*SCALE):
       end=min(start+6*SCALE,length);dr.line([(ax+(bx-ax)*start/length,ay+(by-ay)*start/length),(ax+(bx-ax)*end/length,ay+(by-ay)*end/length)],fill=lc,width=max(1,round(lw*SCALE)))
    else:dr.line(stroke,fill=lc,width=max(1,round(lw*SCALE)))
  if n['objectType']==12:
   for reverse,style in [(False,l.get('lineArrowEnd')),(True,l.get('lineArrowStart'))]:
    if style==1:continue
    points=list(reversed(paths[0])) if reverse else paths[-1];x,y=points[-1];px,py=points[-2];a=math.atan2(y-py,x-px);q=[(x,y),(x-10*math.cos(a)+5*math.sin(a),y-10*math.sin(a)-5*math.cos(a)),(x-10*math.cos(a)-5*math.sin(a),y-10*math.sin(a)+5*math.cos(a))];svg.append('<polygon points="'+' '.join(f'{x},{y}' for x,y in q)+f'" fill="{lc}"/>');dr.polygon([tuple(round(v*SCALE) for v in tx(x,y)) for x,y in q],fill=lc)
 if i==11:
  for j in sorted([j for j in selected if ns[j].get('parentID')==computer],key=lambda j:ns[j]['layer']):render(j)
 for ti in n.get('textInfo',[]):
  text=bytes(ti.get('content',[])).decode('utf8')
  if not text:continue
  st=ti['styles'][0];sz=st['ffontSize'];f=font(sz,st.get('bold',False));lines=text.split('\n');lh=sz*1.2;ww=n['width'];hh=n['height'];x0=0;y0=0
  if i in (9,10,11):y0=hh+8;hh=lh*len(lines)
  if n['objectType']==12:
   # Place labels beside upper horizontal runs, not in signed connector bounds.
   if i==7:x0=-750;y0=-32;ww=600;hh=lh
   if i==8:x0=-760;y0=-525;ww=600;hh=lh
  y=y0+(hh-lh*len(lines))/2
  for s in lines:
   tw=dr.textlength(s,font=f)/SCALE;assert tw<=ww+1,(i,s,tw,ww);fit.append([i,s,sz]);x=x0 if ti.get('aliginTypes')==1 else x0+(ww-tw)/2;xx,yy=tx(x,y+sz*.08)
   svg.append(f'<text x="{x}" y="{y+sz}" font-size="{sz}" font-family="Microsoft YaHei,sans-serif" font-weight="{700 if st.get("bold") else 400}" fill="#19191a">{html.escape(s)}</text>');dr.text((round(xx*SCALE),round(yy*SCALE)),s,font=f,fill='#19191a',anchor='lt');y+=lh
 svg.append('</g>')
for i in sorted([i for i in keep if i not in (FRAME,74) and ns[i].get('parentID')!=computer],key=lambda j:ns[j].get('layer','')):render(i)
(ROOT/(name+'.svg')).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" viewBox="0 0 {W} {H}"><rect width="{W}" height="{H}" fill="{P["base"]}"/>'+''.join(svg)+'</svg>',encoding='utf8');im.save(ROOT/(name+'.png'),dpi=(216,216));im.resize((1675,round(1675*H/W)),Image.Resampling.LANCZOS).save(ROOT/'业务流程_规整版预览.png')

report={'layout':'aligned support cards, knowledge lane, scene lane, records/query row','source_unchanged':SOURCE.read_bytes()==b,'native_roundtrip':'PASS','body_font_pt':18,'title_font_pt':22,'lane_heading_font_pt':20,'palette':P}
(ROOT/'规整版校验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False))
