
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
# Reverse only the outer left connector to express a user's input to the platform.
ns[7]['lineFormat'][0].update(lineArrowStart=3,lineArrowEnd=1)
# Move the existing frame-input arrow from relation recognition to target detection.
ns[0]['transform']['m02']+=ns[59]['transform']['m02']+ns[59]['width']/2-1246.57861328125
rerouted=[37]
def setline(n,pts,start_i,end_i,dashed=False):
 x,y=pts[0];n['transform']={'m00':1.,'m01':0.,'m02':float(x),'m10':0.,'m11':1.,'m12':float(y)};n['width']=pts[-1][0]-x;n['height']=pts[-1][1]-y
 n['geometries']=[{'isFill':False,'isLine':True,'isClosed':False,'blob':list(b''.join(bytes([1 if j==0 else 2])+struct.pack('<ff',px-x,py-y) for j,(px,py) in enumerate(pts))),'eFillType':1,'eLineType':1}]
 n['textInfo']=[];n['connLineInfo']['connlineSnapObj']=[ns[start_i]['guid'],ns[end_i]['guid']]
 n['lineFormat'][0].update(color=col(P['line']),lineArrowStart=1,lineArrowEnd=3,dashID=3 if dashed else 1,dashArray=[6.,6.] if dashed else [0.,0.])
# Published rules feed inference instead of forcing every image through rule creation.
setline(ns[37],[(865.8,765.1),(865.8,795.),(1631.2,795.),(1631.2,765.1)],62,81)
added=[]
def connect(pts,a,z,dashed=False):
 n=copy.deepcopy(ns[43]);idx=len(ns);n['guid']={'sessionID':3,'localID':1000+len(added)};n['layer']='z'+str(len(added)).zfill(3);setline(n,pts,a,z,dashed);ns.append(n);added.append(idx);return idx
connect([(126.1,693.8),(164.,693.8),(164.,716.6),(213.3,716.6)],9,84)
connect([(1631.2,604.3),(1631.2,668.2)],64,81)
connect([(1900.9,716.6),(1945.,716.6),(1945.,693.8),(1988.1,693.8)],56,10)
connect([(865.8,765.1),(865.8,811.),(770.1,811.),(770.1,829.)],62,49)
connect([(770.1,904.6),(770.1,968.6)],49,47)
connect([(770.1,1044.2),(770.1,1108.2)],47,66)
connect([(1822.5,765.1),(1822.5,1220.),(387.4,1220.),(387.4,1183.8)],56,45,True)
connect([(561.4,1146.),(576.,1146.),(576.,1068.),(1038.,1068.),(1038.,994.6),(1091.4,994.6)],45,63,True)
# Additional title uses existing text-node styling; no existing business box moves.
idx=len(ns);n=copy.deepcopy(ns[63]);n['guid']={'sessionID':3,'localID':1100};n['layer']='zz';n['name']='';n['transform']['m02']=650.;n['transform']['m12']=12.;n['width']=800.;n['height']=44.;n['geometries'][0]['blob']=list(b''.join(bytes([1 if j==0 else 2])+struct.pack('<ff',x,y) for j,(x,y) in enumerate([(0,0),(800,0),(800,44),(0,44)])));n['fillFormat'][0]['transparent']=True;n['textInfo'][0]['content']=list('施工安全知识构建与现场推理业务流程'.encode());n['textInfo'][0]['styles'][0].update(ffontSize=22.,bold=True);n['textInfo'][0]['placeholders']=[];ns.append(n);title_index=idx
# A native text label for the only changed dependency line.
idx=len(ns);n=copy.deepcopy(ns[63]);n['guid']={'sessionID':3,'localID':1101};n['layer']='zy';n['transform']['m02']=1080.;n['transform']['m12']=778.;n['width']=320.;n['height']=30.;n['fillFormat'][0].update(color=col(P['base']),transparent=False);n['textInfo'][0]['content']=list('生效规则原型供推理调用'.encode());n['textInfo'][0]['placeholders']=[];ns.append(n);rule_label=idx
# Geometry for the label rectangle matches its text box.
ns[rule_label]['geometries'][0]['blob']=list(b''.join(bytes([1 if j==0 else 2])+struct.pack('<ff',x,y) for j,(x,y) in enumerate([(0,0),(320,0),(320,30),(0,30)])))
keep=set(selected+[FRAME,74]+added+[title_index,rule_label]);doc['nodes']=[n for i,n in enumerate(ns) if i in keep];doc['templateFViewPort']={'x':ns[FRAME]['transform']['m02'],'y':ns[FRAME]['transform']['m12'],'w':ns[FRAME]['width'],'h':ns[FRAME]['height']}
name='施工安全业务流程_模板填充版';raw=enc(3,doc);hdr['contentLen']=len(raw);hb=json.dumps(hdr,separators=(',',':')).encode();(ROOT/(name+'.bdx')).write_bytes(b'bdx2'+struct.pack('>I',len(hb))+hb+raw+b[off+oldlen:]);r=Reader(raw);dd=r.read(3);assert r.i==len(raw) and enc(3,dd)==raw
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
   if lc!='none':dr.line(pp+([pp[0]] if g['isClosed'] else []),fill=lc,width=max(1,round(lw*SCALE)))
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
   tw=dr.textlength(s,font=f)/SCALE;assert tw<=ww+1,(i,s,tw,ww);fit.append([i,s,sz]);x=x0+(ww-tw)/2;xx,yy=tx(x,y+sz*.08)
   svg.append(f'<text x="{x}" y="{y+sz}" font-size="{sz}" font-family="Microsoft YaHei,sans-serif" font-weight="{700 if st.get("bold") else 400}" fill="#19191a">{html.escape(s)}</text>');dr.text((round(xx*SCALE),round(yy*SCALE)),s,font=f,fill='#19191a',anchor='lt');y+=lh
 svg.append('</g>')
for i in sorted([i for i in keep if i not in (FRAME,74) and ns[i].get('parentID')!=computer],key=lambda j:ns[j].get('layer','')):render(i)
(ROOT/(name+'.svg')).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" viewBox="0 0 {W} {H}"><rect width="{W}" height="{H}" fill="{P["base"]}"/>'+''.join(svg)+'</svg>',encoding='utf8');im.save(ROOT/(name+'.png'),dpi=(216,216));im.resize((1675,round(1675*H/W)),Image.Resampling.LANCZOS).save(ROOT/'业务流程预览.png')
report={'source_nodes':len(original['nodes']),'retained_diagram_nodes':len(keep)-len(added)-2,'new_connectors':len(added),'new_text_labels':2,'rerouted_original_connectors':rerouted,'moved_existing_input_arrow':[0],'original_process_box_positions_unchanged':all(ns[i]['transform']==original['nodes'][i]['transform'] and ns[i]['geometries']==original['nodes'][i]['geometries'] for i in labels if ns[i]['objectType']==6),'native_roundtrip':'PASS','source_unchanged':SOURCE.read_bytes()==b,'palette':P}
(ROOT/'业务流程校验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False))
