
"""18pt source text and tightly fitted Word illustration; no business changes."""
import copy,hashlib,html,json,math,struct,sys
from pathlib import Path
from PIL import Image,ImageChops,ImageDraw,ImageFont
from bdx_codec import Reader,enc
sys.stdout.reconfigure(encoding='utf8')
ROOT=Path(__file__).parent;SOURCE=ROOT/'系统架构图_需求对齐版.bdx'
b=SOURCE.read_bytes();source_hash=hashlib.sha256(b).hexdigest();hl=struct.unpack('>I',b[4:8])[0];header=json.loads(b[8:8+hl]);offset=8+hl;oldlen=header['contentLen'];r=Reader(b[offset:offset+oldlen]);original=r.read(3)
assert enc(3,original)==b[offset:offset+oldlen]
doc=copy.deepcopy(original);nodes=doc['nodes'];blank=[i for i,n in enumerate(nodes) if n.get('parentID')=={'sessionID':2,'localID':92}];title_index=124;frame=nodes[126]
TITLE='施工现场不安全行为识别系统架构';FONT_SIZE=18.0;SIDE_MARGIN=8.0
# Fixed source typography, no automatic shrinking.
for i in blank:
 for ti in nodes[i].get('textInfo',[]):
  if not ti.get('content'):continue
  old_size=ti['styles'][0]['ffontSize']
  for s in ti['styles']:s['ffontSize']=FONT_SIZE;s['bold']=old_size>14
  ti['fontName']={'family':'Microsoft YaHei'}
  ti['paragraphStyles'][0]['spacing']['line']=1.2
# The title follows the wording in the Word screenshot.
ti=nodes[title_index]['textInfo'][0];ti['content']=list(TITLE.encode('utf8'));ti['styles'][0]['bold']=True;ti['styles'][0]['ffontSize']=22.0
for ph in ti.get('placeholders',[]):ph['range']={'startRange':len(ti['content']),'endRange':len(ti['content'])}
def rectangle_geometry(n,w,h):
 n['width']=float(w);n['height']=float(h)
 n['geometries'][0]['blob']=list(b''.join(bytes([1 if j==0 else 2])+struct.pack('<ff',x,y) for j,(x,y) in enumerate([(0,0),(w,0),(w,h),(0,h)])))
# Keep the arrangement of all modules; translate the whole body toward the edges.
LEFT=min(nodes[i]['transform']['m02'] for i in blank if i!=title_index)
TITLE_HEIGHT=44.;TITLE_GAP=8.;BODY_TOP=TITLE_HEIGHT+TITLE_GAP
DY=BODY_TOP-original['nodes'][87]['transform']['m12']
for i in blank:
 if i==title_index:continue
 nodes[i]['transform']['m02']-=LEFT-SIDE_MARGIN;nodes[i]['transform']['m12']+=DY
nodes[title_index]['transform'].update(m02=SIDE_MARGIN,m12=0.)
# Preserve the reusable geometry renderer and correct physical SVG source units.
SCALE=4;FAMILY='Microsoft YaHei, Noto Sans SC, sans-serif';fonts={}
def font(size,bold):
 key=(size,bold)
 if key not in fonts:fonts[key]=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc',round(size*SCALE))
 return fonts[key]
def colour(v):return '#'+format(v&0xffffff,'06x')
def path_parts(blob):
 raw=bytes(blob);pos=0;parts=[]
 while pos<len(raw):
  c=raw[pos];pos+=1;count={1:2,2:2,3:4,4:6,5:0}[c];v=struct.unpack('<'+'f'*count,raw[pos:pos+count*4]);pos+=count*4;parts.append((c,v))
 return parts
def transformed(x,y,m):return (m['m00']*x+m['m01']*y+m['m02'],m['m10']*x+m['m11']*y+m['m12'])
def flatten(parts):
 out=[];last=(0.,0.)
 for c,v in parts:
  if c in (1,2):last=tuple(v);out.append(last)
  elif c in (3,4):
   p0=last;end=v[-2:]
   for j in range(1,41):
    t=j/40;u=1-t
    out.append(tuple(u**3*p0[k]+3*u*u*t*v[k]+3*u*t*t*v[k+2]+t**3*end[k] if c==4 else u*u*p0[k]+2*u*t*v[k]+t*t*end[k] for k in (0,1)))
   last=tuple(end)
 return out
im=Image.new('RGB',(1500*SCALE,1450*SCALE),'white');dr=ImageDraw.Draw(im);groups=[];measurements=[]
def render(i):
 n=nodes[i];m=n['transform'];ww=n['width'];hh=n['height'];fill=n['fillFormat'][0];line=n['lineFormat'][0]
 out=[f'<g data-node="{i}" transform="matrix({m["m00"]} {m["m10"]} {m["m01"]} {m["m11"]} {m["m02"]} {m["m12"]})">']
 for g in n['geometries']:
  pts=flatten(path_parts(g['blob']));fc=colour(fill['color']) if g['isFill'] and g['isClosed'] and not fill['transparent'] else 'none';lc=colour(line['color']) if g['isLine'] and n.get('basicShapeType') not in (1,2) and not line['transparent'] and line.get('fLineWidth',0)>0 else 'none';lw=line.get('fLineWidth',0);radius=n.get('cornerRadius',0)
  if n.get('basicShapeType')==2 and radius:
   out.append(f'<rect width="{ww}" height="{hh}" rx="{radius}" fill="{fc}" stroke="{lc}" stroke-width="{lw}"/>');x,y=transformed(0,0,m);x2,y2=transformed(ww,hh,m)
   dr.rounded_rectangle((round(x*SCALE),round(y*SCALE),round(x2*SCALE),round(y2*SCALE)),radius=round(radius*SCALE),fill=fc if fc!='none' else None,outline=lc if lc!='none' else None,width=max(1,round(lw*SCALE)))
  else:
   parts=path_parts(g['blob']);path=' '.join({1:'M',2:'L',3:'Q',4:'C',5:'Z'}[c]+' '.join(str(round(z,5)) for z in v) for c,v in parts)+(' Z' if g['isClosed'] else '')
   out.append(f'<path d="{path}" fill="{fc}" stroke="{lc}" stroke-width="{lw}"/>');pp=[tuple(round(z*SCALE) for z in transformed(x,y,m)) for x,y in pts]
   if fc!='none':dr.polygon(pp,fill=fc)
   if lc!='none':dr.line(pp+([pp[0]] if g['isClosed'] else []),fill=lc,width=max(1,round(lw*SCALE)))
 ti=n.get('textInfo',[{}])[0];s=bytes(ti.get('content',[])).decode('utf8');st=ti.get('styles',[{}])[0]
 if s:
  size=st['ffontSize'];f=font(size,st.get('bold',False));fg=colour(st['foreground']);lines=s.split('\n');lh=size*ti['paragraphStyles'][0]['spacing'].get('line',1.2)
  assert len(lines)*lh<=hh+1,(i,'height',len(lines)*lh,hh)
  y=(hh-len(lines)*lh)/2 if ti['vAlignTypes']==3 else (hh-len(lines)*lh if ti['vAlignTypes']==2 else 0)
  x0=24 if n.get('basicShapeType')==23 else 0;aw=ww-x0
  for s in lines:
   tw=dr.textlength(s,font=f)/SCALE;assert tw<=aw+1,(i,s,tw,aw)
   x=x0+(aw-tw)/2 if ti['aliginTypes']==3 else (x0+aw-tw if ti['aliginTypes']==2 else x0)
   measurements.append({'node':i,'text':s,'font_pt':size,'text_width':tw,'available_width':aw})
   out.append(f'<text x="{x}" y="{y+size}" fill="{fg}" font-family="{FAMILY}" font-size="{size}" font-weight="{700 if st.get("bold") else 400}">{html.escape(s)}</text>');xx,yy=transformed(x,y+size*.08,m);dr.text((round(xx*SCALE),round(yy*SCALE)),s,font=f,fill=fg,anchor='lt');y+=lh
 out.append('</g>');return '\n'.join(out)
for i in sorted([j for j in blank if j!=title_index],key=lambda j:nodes[j]['layer']):groups.append(render(i))
# Fit the frame to visible content rather than retaining the old export margins.
bb=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox();assert bb is not None
W=math.ceil(bb[2]/SCALE)+int(SIDE_MARGIN);H=math.ceil(bb[3]/SCALE)+4
im=im.crop((0,0,W*SCALE,H*SCALE));dr=ImageDraw.Draw(im)
rectangle_geometry(nodes[title_index],W-2*SIDE_MARGIN,TITLE_HEIGHT);rectangle_geometry(frame,W,H)
header_svg=render(title_index)
doc['templateFViewPort'].update(w=float(W),h=float(H))
# Confirm the functional labels and all pre-existing module geometry remain intact.
for i in blank:
 if i==title_index:continue
 a=nodes[i];o=original['nodes'][i]
 assert a['width']==o['width'] and a['height']==o['height'] and a['geometries']==o['geometries']
 assert a['fillFormat']==o['fillFormat'] and a['lineFormat']==o['lineFormat']
 for ta,to in zip(a['textInfo'],o['textInfo']):assert ta['content']==to['content']
assert all(nodes[i]==original['nodes'][i] for i in range(len(nodes)) if i not in blank and i!=126)
name='系统架构图_18pt紧裁版';raw=enc(3,doc);header['contentLen']=len(raw);hb=json.dumps(header,separators=(',',':')).encode();result=b'bdx2'+struct.pack('>I',len(hb))+hb+raw+b[offset+oldlen:];(ROOT/(name+'.bdx')).write_bytes(result)
rr=Reader(raw);dd=rr.read(3);assert rr.i==len(raw) and enc(3,dd)==raw
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" viewBox="0 0 {W} {H}">',f'<rect width="{W}" height="{H}" fill="white"/>',header_svg]+groups+['</svg>']
(ROOT/(name+'.svg')).write_text('\n'.join(svg),encoding='utf8');im.save(ROOT/(name+'.png'),dpi=(288,288));im.resize((1200,round(1200*H/W)),Image.Resampling.LANCZOS).save(ROOT/'18pt紧裁版预览.png')
# A second tight export omits the title bar only, without horizontal padding.
body=im.crop((0,round(BODY_TOP*SCALE),W*SCALE,H*SCALE));body.save(ROOT/(name+'_无标题.png'),dpi=(288,288))
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==source_hash
report={'source_font_pt':18,'title_font_pt':22,'title':TITLE,'title_bar_height':TITLE_HEIGHT,'title_to_body_gap':TITLE_GAP,'bottom_padding':4,'left_padding_pt':SIDE_MARGIN,'right_padding_pt':SIDE_MARGIN,'canvas':[W,H],'png_size':list(im.size),'native_roundtrip':'PASS','source_unchanged':True,'module_geometry_and_palette_unchanged':True,'all_text_fits':True,'word_note':'18pt为图源字号；插入Word后随整图缩放，最终纸面字号需以实际插入宽度核对。'}
(ROOT/'18pt紧裁版校验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False))
