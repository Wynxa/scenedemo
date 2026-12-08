
import json,copy,struct,sys,math,html,hashlib,re
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'architecture'));from bdx_codec import Reader,enc
ROOT=Path(__file__).parent;SOURCE=Path(r'E:/MasterDegree/constructionRule/ER图模板.bdx');b=SOURCE.read_bytes();hl=struct.unpack('>I',b[4:8])[0];head=json.loads(b[8:8+hl]);off=8+hl;old=head['contentLen'];rr=Reader(b[off:off+old]);orig=rr.read(3);assert enc(3,orig)==b[off:off+old]
T=orig['nodes'];W,H=1760,1340;SCALE=3
P={'base':'#EAF2FA','cyan':'#86BDC7','green':'#92B78D','orange':'#D59A76','yellow':'#D7BA6B','pink':'#D993B5','line':'#926848','ink':'#19191A'}
items=[];nodes=[];seq=0
frameguid=T[2]['guid'];rootguid=T[70]['guid']
def argb(c):return 0xff000000|int(c[1:],16)
def matrix(x,y):return {'m00':1.,'m01':0.,'m02':float(x),'m10':0.,'m11':1.,'m12':float(y)}
def native(proto,x,y,w,h,kind,fill=None,text='',size=18,bold=False,stroke=None):
 global seq
 n=copy.deepcopy(T[proto]);seq+=1;n['guid']={'sessionID':3,'localID':seq};n['parentID']=frameguid;n['layer']='a'+str(seq).zfill(5);n['name']='';n['transform']=matrix(x,y);n['width']=float(w);n['height']=float(h)
 pts=[(0,0),(w,0),(w,h),(0,h)] if kind!='diamond' else [(w/2,0),(w,h/2),(w/2,h),(0,h/2)]
 n['geometries']=[{'isFill':True,'isLine':True,'isClosed':True,'blob':list(b''.join(bytes([1 if i==0 else 2])+struct.pack('<ff',a,z) for i,(a,z) in enumerate(pts))),'eFillType':1,'eLineType':1}]
 n['fillFormat'][0].update(color=argb(fill or '#FFFFFF'),transparent=not bool(fill));n['lineFormat'][0].update(color=argb(stroke or fill or P['ink']),fLineWidth=1.5 if stroke else 0.,transparent=not bool(stroke),lineArrowStart=1,lineArrowEnd=1)
 ti=copy.deepcopy(T[0]['textInfo'][0]);ti['content']=list(text.encode());ti['fontName']={'family':'Microsoft YaHei'};ti['styles']=ti['styles'][:1];ti['styles'][0].update(ffontSize=float(size),bold=bold,foreground=argb(P['ink']));ti['aliginTypes']=3;ti['vAlignTypes']=3;ti['paragraphStyles'][0]['spacing']['line']=1.1;ti['placeholders']=[];n['textInfo']=[ti];nodes.append(n);return n

def text(s,x,y,w,h=26,size=18,bold=False,align='center',family=None):
 family=family or ('Times New Roman' if s.isascii() else 'Microsoft YaHei')
 # Keep English fragments in the legend in the same serif family as entity fields.
 if not s.isascii() and re.search(r'[A-Za-z]',s) and '\n' not in s:
  parts=re.findall(r'[\x00-\x7f]+|[^\x00-\x7f]+',s);runs=[]
  for part in parts:
   fam='Times New Roman' if part.isascii() else 'Microsoft YaHei'
   path='C:/Windows/Fonts/'+('timesbd.ttf' if bold else 'times.ttf') if fam=='Times New Roman' else 'C:/Windows/Fonts/'+('msyhbd.ttc' if bold else 'msyh.ttc')
   width=ImageFont.truetype(path,size*3).getlength(part)/3;runs.append((part,fam,width))
  total=sum(r[2] for r in runs);assert total<=w
  xx=x+(w-total)/2 if align=='center' else x
  for part,fam,width in runs:text(part,xx,y,width+.1,h,size,bold,'left',fam);xx+=width
  return
 n=native(0,x,y,w,h,'text',text=s,size=size,bold=bold)
 n['textInfo'][0]['fontName']={'family':family};n['textInfo'][0]['aliginTypes']=1 if align=='left' else 3
 items.append(dict(k='text',x=x,y=y,w=w,h=h,s=s,size=size,bold=bold,family=family,align=align));return n
entities={}

def panel(x,y,w,h,c):
 native(59,x,y,w,h,'rect',c);items.append(dict(k='rect',x=x,y=y,w=w,h=h,c=c))

def entity(key,name,table,x,y,fields,c):
 # Fixed-size table: Chinese name, English table name, key / field columns.
 color=P[c];rgb=tuple(int(color[i:i+2],16) for i in (1,3,5));pale='#'+''.join(f'{round(v*.24+255*.76):02X}' for v in rgb)
 n=native(59,x,y,260,132,'rect',pale,stroke=color)
 entities[key]={'node':n,'x':x,'y':y,'w':260,'h':132,'table':table,'fields':fields}
 items.append(dict(k='rect',x=x,y=y,w=260,h=132,c=pale))
 panel(x,y,260,26,color)
 text(name,x+6,y,248,26,22,True)
 text(table,x+6,y+26,248,26,18,False,family='Times New Roman')
 rows=[]
 for line in fields:
  for field in line.split(' · '):
   match=re.fullmatch(r'(PK|FK) (.+)',field)
   rows.append((match.group(1),match.group(2)) if match else ('',field))
 assert len(rows)<=4,(key,rows)
 for yy in [26,52,72,92,112,132]:panel(x,y+yy-.4,260,.8,color)
 panel(x+42,y+52,.8,80,color)
 panel(x,y,.8,132,color);panel(x+259.2,y,.8,132,color)
 for i,(marker,field) in enumerate(rows):
  if marker:text(marker,x+2,y+52+20*i,38,20,18,family='Times New Roman')
  text(field,x+50,y+52+20*i,204,20,18,align='left',family='Times New Roman')
# Four-column grid, preserving the template's entity / relationship visual grammar.
entity('video','视频资料','video_asset',40,130,['PK id'],'green')
entity('frame','视频帧','video_frame',460,130,['PK id · FK video_id','FK image_asset_id'],'green')
entity('image','图像资产','image_asset',880,130,['PK id','dataset_id'],'green')
entity('dataset','图像数据集','dataset',1300,130,['PK id'],'green')
entity('rule','安全规则','hazard_rule',40,440,['PK id · context_id','version'],'green')
entity('model','模型记录','model_registry',460,440,['PK id · version'],'cyan')
entity('task','推理任务','inference_task',880,440,['PK id · FK image_id','FK parent_task_id'],'cyan')
entity('stage','阶段记录','inference_stage_run',1300,440,['PK id · FK task_id','model_id'],'cyan')
entity('user','系统用户','sys_user',40,770,['PK user_id'],'pink')
entity('report','评估报告','evaluation_report',460,770,['PK id · task_id','creator_id'],'yellow')
entity('object','检测对象','detected_object',880,770,['PK id · FK stage_run_id','FK task_id'],'orange')
entity('relation','场景关系','scene_graph_relation',1300,770,['PK id · FK stage_run_id','FK subject_object_id','FK object_object_id'],'orange')
entity('summary','图像级汇总','hazard_image_summary',460,1100,['PK id · FK task_id'],'yellow')
entity('risk','人员风险结果','hazard_reasoning_result',880,1100,['PK id · FK stage_run_id','FK worker_object_id','context_id'],'orange')
rels=[]
def stroke(points,dashed=False):
 n=copy.deepcopy(T[3]);global seq;seq+=1;n['guid']={'sessionID':3,'localID':seq};n['parentID']=frameguid;n['layer']='b'+str(seq).zfill(5);x,y=points[0];n['transform']=matrix(x,y);n['width']=float(points[-1][0]-x);n['height']=float(points[-1][1]-y);n['textInfo']=[];n['geometries']=[{'isFill':False,'isLine':True,'isClosed':False,'blob':list(b''.join(bytes([1 if i==0 else 2])+struct.pack('<ff',a-x,z-y) for i,(a,z) in enumerate(points))),'eFillType':1,'eLineType':1}];n['lineFormat'][0].update(color=argb(P['line']),fLineWidth=1.5,lineArrowStart=1,lineArrowEnd=1,dashID=3 if dashed else 1,dashArray=[6.,5.] if dashed else [0.,0.],transparent=False);n['connLineInfo']['connlineSnapObj']=[];nodes.append(n);items.append(dict(k='line',pts=points,dash=dashed));return n

def relation(a,z,name,cx,cy,p1,p2,card1='1',card2='N',dashed=False,tag1=None,tag2=None):
 dw,dh=104,64;n=native(61,cx-dw/2,cy-dh/2,dw,dh,'diamond',P['yellow'] if dashed else P['cyan'],text=name);items.append(dict(k='diamond',x=cx-dw/2,y=cy-dh/2,w=dw,h=dh,c=P['yellow'] if dashed else P['cyan']));items.append(dict(k='text',x=cx-52,y=cy-32,w=104,h=64,s=name,size=18,bold=False))
 for pts in [p1,p2]:
  q=stroke(pts,dashed);q['connLineInfo']['connlineSnapObj']=[entities[a]['node']['guid'],n['guid']] if pts is p1 else [n['guid'],entities[z]['node']['guid']]
 for val,where in [(card1,tag1),(card2,tag2)]:
  if where:text(val,where[0],where[1],54,24,18)
 rels.append({'from':a,'to':z,'relation':name.replace('\n',''),'cardinality':[card1,card2],'kind':'business_reference' if dashed else 'foreign_key'})
# Top resource strip.
relation('video','frame','包含',380,196,[(300,196),(328,196)],[(432,196),(460,196)],tag1=(300,164),tag2=(432,164))
relation('image','frame','对应',800,196,[(880,196),(852,196)],[(748,196),(720,196)],'0..1','N',tag1=(818,158),tag2=(714,162))
relation('dataset','image','归属',1220,196,[(1300,196),(1272,196)],[(1168,196),(1140,196)],'0..1','N',True,(1234,158),(1125,158))
relation('image','task','分析',1010,350,[(1010,262),(1010,318)],[(1010,382),(1010,440)],'0..1','N',tag1=(1020,278),tag2=(1020,405))
relation('task','stage','包含',1220,506,[(1140,506),(1168,506)],[(1272,506),(1300,506)],tag1=(1138,472),tag2=(1264,472))
# Stage output relations in dedicated inter-row channels.
relation('stage','object','产生',1150,655,[(1430,572),(1430,655),(1202,655)],[(1098,655),(1010,655),(1010,770)],tag1=(1440,598),tag2=(1020,735))
relation('stage','relation','记录',1430,690,[(1430,572),(1430,658)],[(1430,722),(1430,770)],tag1=(1440,625),tag2=(1440,735))
relation('stage','risk','输出',1650,855,[(1560,506),(1650,506),(1650,823)],[(1650,887),(1650,1166),(1140,1166)],tag1=(1656,542),tag2=(1150,1176))
relation('object','relation','主体',1220,799,[(1140,799),(1168,799)],[(1272,799),(1300,799)],'0..1','N',tag1=(1136,770),tag2=(1266,770))
relation('object','relation','客体',1220,873,[(1140,873),(1168,873)],[(1272,873),(1300,873)],'0..1','N',tag1=(1136,898),tag2=(1266,898))
relation('object','risk','工人',1010,1000,[(1010,902),(1010,968)],[(1010,1032),(1010,1100)],'0..1','N',tag1=(1020,930),tag2=(1020,1060))
relation('task','summary','汇总',790,1000,[(920,572),(920,610),(790,610),(790,968)],[(790,1032),(790,1166),(720,1166)],tag1=(850,580),tag2=(726,1176))
# Existing integer reference fields, distinguished from declared foreign keys.
relation('model','stage','引用',680,300,[(590,440),(590,300),(628,300)],[(732,300),(1440,300),(1440,440)],'0..1','N',True,(600,404),(1450,404))
relation('task','report','生成',680,700,[(880,506),(750,506),(750,630),(680,630),(680,668)],[(680,732),(590,732),(590,770)],'0..1','N',True,(800,474),(600,738))
relation('user','report','创建',380,836,[(300,836),(328,836)],[(432,836),(460,836)],'0..1','N',True,(300,802),(430,802))
relation('rule','risk','上下文\n关联',170,1010,[(40,506),(24,506),(24,1010),(118,1010)],[(222,1010),(330,1010),(330,1260),(1010,1260),(1010,1232)],'N','N',True,(4,600),(1020,1234))
# Tight horizontal crop with an 8pt margin around the outermost relationship.
for node in nodes:node['transform']['m02']-=16
for it in items:
 if it['k']=='line':it['pts']=[(x-16,y) for x,y in it['pts']]
 else:it['x']-=16
for e in entities.values():e['x']-=16
W,H=1694,1328
# Compact only the whitespace and table widths; preserve all font sizes.
def remap(v,old,new):
 for i in range(len(old)-1):
  if v<=old[i+1]:return new[i]+(v-old[i])*(new[i+1]-new[i])/(old[i+1]-old[i])
 return new[-1]+v-old[-1]
def mx(x):return remap(x+16,[4,24,40,300,460,720,880,1140,1300,1560,1650,1702],[0,8,24,264,388,628,752,992,1116,1356,1434,1486])
def my(y):return remap(y,[0,56,130,262,300,350,440,572,770,902,1100,1232,1260,1292],[0,48,76,208,248,280,324,456,582,714,840,972,1000,1024])
for n in nodes:
 ox=n['transform']['m02'];oy=n['transform']['m12'];ow=n['width'];oh=n['height']
 nx=mx(ox);ny=my(oy);nw=mx(ox+ow)-nx;nh=my(oy+oh)-ny
 is_diamond=n['objectType']==6 and any(t.get('content') for t in n.get('textInfo',[]))
 if n['objectType']==5 or is_diamond:
  nh=max(nh,oh);ny=my(oy+oh/2)-nh/2
 for g in n.get('geometries',[]):
  blob=bytes(g['blob']);out=bytearray();i=0
  while i<len(blob):
   cmd=blob[i];i+=1;assert cmd in (1,2)
   px,py=struct.unpack_from('<ff',blob,i);i+=8
   out+=bytes([cmd])+struct.pack('<ff',mx(ox+px)-nx,my(oy+py)-ny)
  g['blob']=list(out)
 if is_diamond:
  n['geometries'][0]['blob']=list(b''.join(bytes([1 if i==0 else 2])+struct.pack('<ff',a,z) for i,(a,z) in enumerate([(nw/2,0),(nw,nh/2),(nw/2,nh),(0,nh/2)])))
 if n['objectType']==12:n['layer']='0'+n['layer']
 n['transform']=matrix(nx,ny);n['width']=float(nw);n['height']=float(nh)
for it in items:
 if it['k']=='line':it['pts']=[(mx(x),my(y)) for x,y in it['pts']]
 else:
  x,y,w,h=[it[a] for a in ('x','y','w','h')];it.update(x=mx(x),y=my(y),w=mx(x+w)-mx(x),h=my(y+h)-my(y))
  if it['k'] in ('text','diamond'):it['h']=max(it['h'],h);it['y']=my(y+h/2)-it['h']/2
for e in entities.values():
 x,y,w,h=[e[a] for a in ('x','y','w','h')];e.update(x=mx(x),y=my(y),w=mx(x+w)-mx(x),h=my(y+h)-my(y))
W,H=1494,1056
text('系统核心业务实体关系图',8,8,W-16,36,22,True)
text('矩形：实体    菱形：关系    实线：已声明外键    虚线：业务字段关联    PK：主键    FK：外键',8,1020,W-16,28,18)
# No arrowheads: this is an entity relationship diagram, not a business flowchart.
frame=copy.deepcopy(T[2]);frame['transform']=matrix(0,0);frame['width']=float(W);frame['height']=float(H);frame['name']='系统核心业务实体关系图';frame['fillFormat'][0]['color']=argb(P['base']);frame['geometries'][0]['blob']=list(b''.join(bytes([1 if i==0 else 2])+struct.pack('<ff',a,z) for i,(a,z) in enumerate([(0,0),(W,0),(W,H),(0,H)])));frame['textInfo']=[];root=copy.deepcopy(T[70]);root['name']='系统核心业务实体关系图';doc={'nodes':[frame]+nodes+[root],'docSessionID':3,'templateFViewPort':{'x':0.,'y':0.,'w':float(W),'h':float(H)}}
raw=enc(3,doc);head['contentLen']=len(raw);hb=json.dumps(head,separators=(',',':')).encode();name='系统核心业务ER图_表格式紧凑版';(ROOT/(name+'.bdx')).write_bytes(b'bdx2'+struct.pack('>I',len(hb))+hb+raw+b[off+old:]);rr=Reader(raw);dd=rr.read(3);assert rr.i==len(raw) and enc(3,dd)==raw
# Render lines first so entity fields and relation labels stay unobstructed.
im=Image.new('RGB',(W*SCALE,H*SCALE),P['base']);dr=ImageDraw.Draw(im);svg=[];fonts={}
def font(size,bold,family):
 key=(size,bold,family)
 if key not in fonts:
  path=('C:/Windows/Fonts/timesbd.ttf' if bold else 'C:/Windows/Fonts/times.ttf') if family=='Times New Roman' else ('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc')
  fonts[key]=ImageFont.truetype(path,round(size*SCALE))
 return fonts[key]
for it in sorted(items,key=lambda it:0 if it['k']=='line' else 1):
 k=it['k']
 if k=='line':
  pts=it['pts'];svg.append('<polyline points="'+' '.join(f'{x},{y}' for x,y in pts)+f'" fill="none" stroke="{P["line"]}" stroke-width="1.5"'+(' stroke-dasharray="6 5"' if it['dash'] else '')+'/>')
  for (x,y),(xx,yy) in zip(pts,pts[1:]):
   length=math.hypot(xx-x,yy-y)
   if not length:continue
   for start in ([0] if not it['dash'] else range(0,math.ceil(length),11)):
    end=length if not it['dash'] else min(length,start+6);dr.line([(round((x+(xx-x)*start/length)*SCALE),round((y+(yy-y)*start/length)*SCALE)),(round((x+(xx-x)*end/length)*SCALE),round((y+(yy-y)*end/length)*SCALE))],fill=P['line'],width=round(1.5*SCALE))
 elif k in ('rect','diamond'):
  x,y,w,h=[it[a] for a in ('x','y','w','h')]
  if k=='rect':dr.rectangle([x*SCALE,y*SCALE,(x+w)*SCALE,(y+h)*SCALE],fill=it['c']);svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{it["c"]}"/>')
  else:
   pts=[(x+w/2,y),(x+w,y+h/2),(x+w/2,y+h),(x,y+h/2)];dr.polygon([(round(a*SCALE),round(z*SCALE)) for a,z in pts],fill=it['c']);svg.append('<polygon points="'+' '.join(f'{a},{z}' for a,z in pts)+f'" fill="{it["c"]}"/>')
 else:
  x,y,w,h=[it[a] for a in ('x','y','w','h')];size=it['size'];family=it.get('family','Times New Roman' if it['s'].isascii() else 'Microsoft YaHei');f=font(size,it['bold'],family);lines=it['s'].split('\n');lh=size*1.1;assert lh*len(lines)<=h+1,(it['s'],'height');y+=(h-lh*len(lines))/2
  for s in lines:
   tw=dr.textlength(s,font=f)/SCALE;assert tw<=w+1,(s,tw,w);xx=x if it.get('align')=='left' else x+(w-tw)/2;dr.text((round(xx*SCALE),round((y+size*.08)*SCALE)),s,font=f,fill=P['ink'],anchor='lt');svg.append(f'<text x="{xx}" y="{y+size}" font-family="{family}" font-size="{size}" font-weight="{700 if it["bold"] else 400}" fill="{P["ink"]}">{html.escape(s)}</text>');y+=lh
(ROOT/(name+'.svg')).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" viewBox="0 0 {W} {H}"><rect width="{W}" height="{H}" fill="{P["base"]}"/>'+''.join(svg)+'</svg>',encoding='utf8');im.save(ROOT/(name+'.png'),dpi=(216,216));im.resize((1584,round(H*1584/W)),Image.Resampling.LANCZOS).save(ROOT/'ER图_表格式紧凑版预览.png')
(ROOT/'ER实体关系清单_表格式紧凑版.json').write_text(json.dumps({'entities':{k:{a:v for a,v in e.items() if a!='node'} for k,e in entities.items()},'relations':rels,'native_roundtrip':'PASS','source_unchanged':SOURCE.read_bytes()==b,'english_font':'Times New Roman','entity_format':'table: name / table name / key and field columns'},ensure_ascii=False,indent=2),encoding='utf8');print('Generated',len(entities),'entities and',len(rels),'relations. Native roundtrip passed.')
