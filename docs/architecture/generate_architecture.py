
"""Generate the native Boardmix diagram and matching vector/raster previews."""
import json,struct,math,html,copy
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from bdx_codec import enc,Reader
ROOT=Path(__file__).parent
W,H=1800,1530
items=[]
BLUE='#4879BE';INK='#1E3452';MUTED='#52667E';TEAL='#287D83'
def rect(x,y,w,h,fill='#FFFFFF',stroke='#B5C9E2',lw=1.5,dash=False):items.append(dict(k='rect',x=x,y=y,w=w,h=h,fill=fill,stroke=stroke,lw=lw,dash=dash))
def text(x,y,w,h,s,size=20,color=INK,bold=False,align='center'):items.append(dict(k='text',x=x,y=y,w=w,h=h,s=s,size=size,color=color,bold=bold,align=align))
def arrow(points,color=BLUE,dash=False,head=True):items.append(dict(k='line',points=points,color=color,dash=dash,head=head))
def card(x,y,w,h,title,sub='',color=BLUE,fill='#FFFFFF',size=21):
 rect(x,y,w,h,fill,color)
 text(x+8,y+8,w-16,32 if sub else h-16,title,size,bold=True)
 if sub:text(x+10,y+43,w-20,h-49,sub,16,MUTED)
def layer(y,h,num,title,sub):
 rect(40,y,1500,h,'#F5F8FC','#B5C9E2')
 rect(40,y,150,h,'#E4EDFA',BLUE)
 text(48,y+13,134,26,num,16,BLUE,True)
 text(48,y+h/2-25,134,45,title,21,INK,True)
 text(48,y+h-45,134,30,sub,15,MUTED)
def row(y,h,cards):
 n=len(cards);gap=16;w=(1300-(n-1)*gap)/n
 for j,(a,b) in enumerate(cards):card(215+j*(w+gap),y,w,h,a,b)

rect(0,0,W,H,'#FFFFFF','#FFFFFF')
text(40,20,1500,54,'施工现场不安全行为识别与风险推理系统',36,INK,True,'left')
text(42,80,1500,30,'系统架构  /  SceneDemo   ·   依据当前代码与本地算法配置整理   ·   2026.11',18,MUTED,align='left')
layer(130,116,'01','用户接入层','Browser / B/S')
row(154,68,[('图像输入','单张图像 / 图像数据集'),('视频输入','上传视频 / 抽帧采样'),('规范文档输入','PDF / DOCX / TXT / MD'),('浏览器访问','工作台 / 智慧监控大屏')])
layer(282,132,'02','前端展示层','Vue 3 + Vite')
row(306,84,[('检测与推理','检测任务 / 场景图 / 视频链路'),('结果与报告','目标框 / 关系图 / 风险结果'),('规则管理','规则来源 / 危险规则库'),('模型与看板','模型注册 / 对比 / 统计大屏')])
text(216,391,1300,20,'Vue Router  ·  Pinia  ·  Element Plus  ·  Axios  ·  ECharts',15,MUTED)
arrow([(870,246),(870,280)])
arrow([(870,414),(870,452)])
text(900,417,560,28,'REST / JSON  ·  JWT 鉴权  ·  Socket.IO 进度通知',15,BLUE)
layer(454,166,'03','后端服务层','Flask :5000')
row(480,90,[('资源与业务 API','认证 / 数据集 / 图像 / 视频'),('任务与结果编排','任务状态 / 分阶段结果入库'),('规则来源与发布','解析 / 抽取 / 编译 / 校验'),('模型与报告服务','注册 / 激活 / 报告导出')])
rect(215,582,1300,24,'#EAF0F8','#EAF0F8')
text(215,582,1300,24,'图像链路：有界后台线程池（默认 1 worker）     视频链路：后台线程逐帧执行     模型实例缓存复用',15,MUTED)
arrow([(870,620),(870,654)])
layer(656,422,'04','算法与规则层','PyTorch / CPU、GPU')
# Two explicit lanes.
text(217,670,1280,27,'A  视觉推理主链路    ·    算法适配器在 Flask 进程内加载模型',18,BLUE,True,'left')
xs=[220,552,884,1216];bw=294
for x,a,b in [(xs[0],'图像 / 视频采样帧','OpenCV 抽帧 → 图像资产'),(xs[1],'分层目标检测','STW PPE + YOLO / NMS'),(xs[2],'场景图生成','HTCL：对象 → 关系三元组'),(xs[3],'风险推理','上下文策略 + BERT 双编码器')]:card(x,710,bw,92,a,b)
for a,b in zip(xs,xs[1:]):arrow([(a+bw,756),(b-3,756)])
text(220,812,1284,30,'输出：检测对象 / 边界框 → 主体–谓词–客体关系 → 工人级风险、置信度与图像级汇总 → 展示与报告',17,MUTED)
text(217,866,1280,28,'B  规范知识转规则链路    ·    Candidate-Path 为独立 HTTP 服务（默认 :5100）',18,TEAL,True,'left')
rx=[220,485,750,1015,1280];rw=230
for x,a,b in [(rx[0],'文档解析与分条','扫描页可选 Qwen OCR'),(rx[1],'规范要素抽取','Candidate-Path NER'),(rx[2],'规则编译与校验','PPE / 视觉谓词映射'),(rx[3],'人工编辑与发布','草稿 / 版本快照 / 回滚'),(rx[4],'生效策略 JSON','active / context policies')]:card(x,912,rw,94,a,b,TEAL,'#F5FBFA',20)
for a,b in zip(rx,rx[1:]):arrow([(a+rw,959),(b-3,959)],TEAL)
arrow([(1395,912),(1395,858),(1488,858),(1488,804)],TEAL)
text(1186,850,200,25,'运行时读取规则',15,TEAL)
text(220,1031,1284,26,'规则发布更新当前上下文策略；风险推理同时读取模型权重、风险原型库和规则配置。',17,MUTED)
# Support layers.
arrow([(870,1078),(870,1112)],BLUE,False,False)
text(898,1081,560,27,'SQLAlchemy 持久化 / 本地文件读写',15,BLUE)
layer(1114,148,'05','数据资源层','结构化数据 + 文件')
row(1140,94,[('关系数据库','MySQL / SQLAlchemy\n用户、资产、任务、阶段结果、报告'),('媒体与结果文件','uploads / 视频帧 / 可视化图\n报告导出文件'),('模型资源','checkpoints / resources\n检测、场景图、推理及 NER 权重'),('规则与知识资源','生效策略 / 草稿 / 历史版本\n视觉词表、上下文目录、风险原型')])
layer(1298,120,'06','运行支撑层','本地运行 / 容器部署')
row(1323,70,[('基础运行环境','Python / Node.js / CPU 或 CUDA'),('访问与静态服务','Vite 开发代理 / Nginx 部署'),('异步扩展配置','Redis + Celery（容器方案）')])
# Cross-cutting columns reflect template sidebars.
rect(1570,130,190,490,'#F2F6FC',BLUE)
text(1582,152,166,44,'通用支撑',25,INK,True)
for j,(a,b) in enumerate([('身份与访问','登录 / JWT / 路由守卫'),('任务可追溯','阶段状态 / 错误记录'),('模型与配置','运行参数 / 权重路径'),('规则版本','快照 / 哈希 / 回滚')]):
 text(1582,222+j*91,166,28,a,20,INK,True);text(1580,253+j*91,170,42,b,15,MUTED)
rect(1570,656,190,762,'#F7F9FC','#B5C9E2')
text(1582,674,166,42,'实现边界',24,INK,True)
for j,(a,b) in enumerate([('视频处理','抽帧后逐帧推理\n按帧查看结果'),('模型训练','训练任务为演示占位\n注册与推理已实现'),('外部模型','Qwen 为可选辅助\n用于 OCR 与补全'),('任务调度','主推理使用线程池\nCelery 为扩展配置'),('部署关系','三段视觉算法\n在后端进程内调用')]):
 text(1582,748+j*125,166,30,a,20,INK,True);text(1580,787+j*125,170,52,b,16,MUTED)
text(42,1445,1716,30,'箭头表示数据流或调用方向；数据与基础运行环境为上层提供支撑。规则发布经生效 JSON 文件桥接至风险推理。',17,MUTED,align='left')
text(42,1483,1716,26,'依据：frontend/src/router · backend/app/api、services、models · backend/algorithms · 当前 algorithm_runtime.json · docker-compose.yml',14,MUTED,align='left')

# Fit labels once before every output, keeping native and previews identical.
measure=ImageDraw.Draw(Image.new('RGB',(1,1)))
for it in items:
 if it['k']!='text':continue
 while True:
  f=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc' if it['bold'] else 'C:/Windows/Fonts/msyh.ttc',it['size']*2)
  width=max(measure.textlength(t,font=f)/2 for t in it['s'].split('\n'))
  if width<=it['w']+1:break
  it['size']-=1
  assert it['size']>=12,it['s']
# Render shared scene to native BDX and SVG, plus 2x raster preview.
def argb(s):return 0xff000000|int(s[1:],16)
base=json.loads((ROOT/'template.json').read_text(encoding='utf8'))
proto=base['nodes'][100];nodes=[]
def node(it,index):
 n={k:copy.deepcopy(proto[k]) for k in ['fillFormat','lineFormat','phaseType','basicShapeType','cornerRadius']}
 n.update(guid={'sessionID':3,'localID':index+1},parentID={'sessionID':0,'localID':1},name='',objectType=6,layer='a'+str(index).zfill(6))
 k=it['k'];x=it.get('x',0);y=it.get('y',0);w=it.get('w',1);h=it.get('h',1)
 if k=='line':
  pts=it['points'];x=min(p[0] for p in pts);y=min(p[1] for p in pts);w=max(p[0] for p in pts)-x;h=max(p[1] for p in pts)-y
  blob=b''.join(bytes([1 if j==0 else 2])+struct.pack('<ff',px-x,py-y) for j,(px,py) in enumerate(pts))
  n['objectType']=12;n['connLineInfo']={'connLineType':1,'isfree':True,'connlineSnapObj':[],'textAngleType':1,'textBoxType':1,'isShowJumpLine':False,'arrowThicknessFactor':1.0}
 else:
  blob=b''.join(bytes([1 if j==0 else 2])+struct.pack('<ff',px,py) for j,(px,py) in enumerate([(0,0),(w,0),(w,h),(0,h)]))
 n['transform']={'m00':1.,'m01':0.,'m02':float(x),'m10':0.,'m11':1.,'m12':float(y)};n['width']=float(w);n['height']=float(h)
 n['geometries']=[{'isFill':k=='rect','isLine':k!='text','isClosed':k!='line','blob':list(blob),'eFillType':1,'eLineType':1}]
 f=n['fillFormat'][0];f.update(color=argb(it.get('fill','#FFFFFF')),transparent=k!='rect')
 l=n['lineFormat'][0];l.update(color=argb(it.get('stroke',it.get('color',BLUE))),transparent=k=='text',alpha=0 if k=='text' else 255,fLineWidth=it.get('lw',2.),lineArrowEnd=3 if k=='line' and it['head'] else 1)
 if it.get('dash'):l['dashArray']=[6.,4.]
 if k=='text':
  n['objectType']=5
  ti=copy.deepcopy(proto['textInfo'][0]);ti['content']=list(it['s'].encode('utf8'));ti['styles']=ti['styles'][:1];ti['styles'][0].update(foreground=argb(it['color']),bold=it['bold'],ffontSize=float(it['size']));ti['fontName']={'family':'Microsoft YaHei'};ti['aliginTypes']=1 if it['align']=='left' else 3;ti['placeholders']=[];ti['paragraphStyles'][0]['spacing']['line']=1.25;n['textInfo']=[ti]
 return n
for i,it in enumerate(items):nodes.append(node(it,i))
nodes.append({'guid':{'sessionID':0,'localID':1},'name':'系统架构','objectType':2,'phaseType':1})
doc={'nodes':nodes,'docSessionID':3,'templateFViewPort':{'x':0.,'y':0.,'w':float(W),'h':float(H)}}
raw=enc(3,doc);template=Path(r'E:/MasterDegree/constructionRule/架构图.bdx').read_bytes();schema=template[113887:141095]
header=json.dumps({'version':91,'contentLen':len(raw),'schemaLen':len(schema)},separators=(',',':')).encode()
bdx=b'bdx2'+struct.pack('>I',len(header))+header+raw+schema+struct.pack('>I',0)
out=ROOT/'系统架构图_完善版.bdx';out.write_bytes(bdx)
r=Reader(raw);decoded=r.read(3);assert r.i==len(raw) and enc(3,decoded)==raw
assert len({tuple(n['guid'].values()) for n in nodes})==len(nodes)
(ROOT/'diagram-scene.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf8')
# Pixel and vector render use exactly the same geometry and labels.
scale=2;im=Image.new('RGB',(W*scale,H*scale),'white');draw=ImageDraw.Draw(im);svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">']
font_cache={}
for it in items:
 k=it['k']
 if k=='rect':
  x,y,w,h=[it[a] for a in ['x','y','w','h']];draw.rectangle([round(x*scale),round(y*scale),round((x+w)*scale),round((y+h)*scale)],fill=it['fill'],outline=it['stroke'],width=round(it['lw']*scale));svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{it["fill"]}" stroke="{it["stroke"]}" stroke-width="{it["lw"]}"/>')
 elif k=='line':
  pts=it['points'];c=it['color'];draw.line([(round(x*scale),round(y*scale)) for x,y in pts],fill=c,width=4)
  svg.append('<polyline points="'+' '.join(f'{x},{y}' for x,y in pts)+f'" fill="none" stroke="{c}" stroke-width="2"/>')
  if it['head']:
   x,y=pts[-1];px,py=pts[-2];a=math.atan2(y-py,x-px);q=[(x,y),(x-10*math.cos(a)+5*math.sin(a),y-10*math.sin(a)-5*math.cos(a)),(x-10*math.cos(a)-5*math.sin(a),y-10*math.sin(a)+5*math.cos(a))];draw.polygon([(round(x*scale),round(y*scale)) for x,y in q],fill=c);svg.append('<polygon points="'+' '.join(f'{x},{y}' for x,y in q)+f'" fill="{c}"/>')
 else:
  size=it['size'];key=(size,it['bold']);font=font_cache.setdefault(key,ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc' if it['bold'] else 'C:/Windows/Fonts/msyh.ttc',round(size*scale)))
  lines=it['s'].split('\n');lineh=size*1.25;y=it['y']+(it['h']-len(lines)*lineh)/2
  for s in lines:
   tw=draw.textlength(s,font=font)/scale
   assert tw<=it['w']+3,(s,tw,it['w'])
   x=it['x'] if it['align']=='left' else it['x']+(it['w']-tw)/2
   draw.text((round(x*scale),round((y+size*.08)*scale)),s,font=font,fill=it['color'],anchor='lt')
   svg.append(f'<text x="{x}" y="{y+size}" font-family="Microsoft YaHei,Source Han Sans CN,sans-serif" font-size="{size}" fill="{it["color"]}" font-weight="{700 if it["bold"] else 400}">{html.escape(s)}</text>');y+=lineh
svg.append('</svg>');(ROOT/'系统架构图_完善版.svg').write_text('\n'.join(svg),encoding='utf8');im.save(ROOT/'系统架构图_完善版.png');im.resize((1440,1224),Image.Resampling.LANCZOS).save(ROOT/'preview.png')
print('Generated',len(nodes),'native editable nodes;',len(bdx),'BDX bytes; native decode/encode validation passed.')
