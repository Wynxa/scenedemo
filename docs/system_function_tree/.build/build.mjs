import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const RUNTIME='C:/Users/Lenovo/.cache/codex-runtimes/codex-primary-runtime/dependencies';
const SKILL='C:/Users/Lenovo/.codex/plugins/cache/openai-primary-runtime/presentations/26.1123.11515/skills/presentations';
const {Presentation,PresentationFile}=await import(pathToFileURL(RUNTIME+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
const workspace=path.resolve('docs/system_function_tree');
const presentation=Presentation.create({slideSize:{width:1280,height:640}});
const slide=presentation.slides.add();slide.background.fill='#FFFFFF';
const C={ink:'#151515',base:'#EAF2FA',root:'#DAE7F3',pink:'#D993B5',yellow:'#D7BA6B',cyan:'#86BDC7',orange:'#D59A76',green:'#92B78D'};
const refs=[];
function box(name,x,y,w,h,fill,r=12){return slide.shapes.add({name,geometry:'roundRect',position:{left:x,top:y,width:w,height:h},fill,line:{fill:C.ink,width:1.4,style:'solid'},borderRadius:r});}
function label(name,s,x,y,w,h,size='18pt',bold=false){const t=slide.shapes.add({name,geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});t.text=s;t.text.style={fontSize:size,typeface:'SimSun',bold,color:C.ink,alignment:'center',verticalAlignment:'middle',autoFit:'none',wrap:'none',insets:0};refs.push({id:t.id,text:s,x,y,w,h,size,bold});return t;}
function line(name,x1,y1,x2,y2){return slide.shapes.add({name,geometry:'connector',kind:'straight',position:{left:Math.min(x1,x2),top:Math.min(y1,y2),width:Math.abs(x2-x1),height:Math.abs(y2-y1)},line:{fill:C.ink,width:1.6,style:'solid'},head:{type:'none'},tail:{type:'none'}});}
box('知识构建链分组',8,136,628,496,C.base,26);box('现场推理链分组',644,136,628,496,C.base,26);
line('系统主干',640,74,640,108);line('系统分支',322,108,958,108);line('左主线',322,108,322,156);line('右主线',958,108,958,156);
box('系统标题底板',8,8,1264,66,C.root,14);label('系统标题','施工现场不安全行为识别系统',16,12,1248,58,'22pt',true);
const groups=[{x:8,cx:322,title:'知识构建链',color:C.pink},{x:644,cx:958,title:'现场推理链',color:C.yellow}];
const modules=[
{title:'规范文档解析',color:C.cyan,pale:'#E4F4F4',leaves:['文件上传','文本提取','条文划分']},
{title:'规则要素抽取',color:C.orange,pale:'#FBEBDD',leaves:['模型推理','要素识别','结果核查']},
{title:'规则组织管理',color:C.green,pale:'#EAF4E2',leaves:['规则组织','规则校验','规则发布']},
{title:'目标检测\n与场景图',color:C.cyan,pale:'#E4F4F4',leaves:['目标识别','边界框定位','关系三元组']},
{title:'高危推理\n与预警',color:C.orange,pale:'#FBEBDD',leaves:['规则匹配','人员风险研判','页面风险提示']},
{title:'结果与\n证据展示',color:C.yellow,pale:'#FCF6D9',leaves:['四栏大屏','对象关系展示','现场证据核查']}
];
for(let g=0;g<2;g++){
const group=groups[g];box(group.title+'标题底板',group.cx-170,156,340,62,group.color,14);label(group.title+'标题',group.title,group.cx-164,160,328,54,'22pt',true);
const xs=[group.x+12,group.x+220,group.x+428];line(group.title+'干线',group.cx,218,group.cx,242);line(group.title+'横支',xs[0]+94,242,xs[2]+94,242);
for(let m=0;m<3;m++){
const item=modules[g*3+m],x=xs[m],cx=x+94;line(item.title+'上连线',cx,242,cx,266);
box(item.title+'模块底板',x-4,266,196,84,item.color,12);label(item.title+'模块名',item.title,x,270,188,76,'22pt',true);
line(item.title+'叶干线',cx,350,cx,376);
const lw=58.6666667,gap=6,leafXs=[x,x+lw+gap,x+2*(lw+gap)];line(item.title+'叶横支',leafXs[0]+lw/2,376,leafXs[2]+lw/2,376);
for(let j=0;j<3;j++){
const lx=leafXs[j];line(item.leaves[j]+'连线',lx+lw/2,376,lx+lw/2,402);
box(item.leaves[j]+'底板',lx,402,lw,214,item.pale,10);label(item.leaves[j],Array.from(item.leaves[j]).join('\n'),lx+2,410,lw-4,198,'18pt',false);
}
}
}
slide.speakerNotes.text='系统按知识构建链和现场推理链组织六项核心功能，分别展示具体功能需求。';
await fs.writeFile(workspace+'/.build/texts.json',JSON.stringify(refs,null,2));
const image=await presentation.export({slide,format:'png',scale:2});await fs.writeFile(workspace+'/.build/preview.png',new Uint8Array(await image.arrayBuffer()));
await (await PresentationFile.exportPptx(presentation)).save(workspace+'/.build/candidate.pptx');
const {finalizePresentation}=await import(pathToFileURL(SKILL+'/container_tools/artifact_tool_utils.mjs').href);
const result=await finalizePresentation({workspaceDir:workspace,candidatePath:workspace+'/.build/candidate.pptx',finalPath:workspace+'/output/系统功能需求树图.pptx',pythonExecutable:RUNTIME+'/python/python.exe',integrityValidatorPath:SKILL+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:SKILL+'/container_tools/inspect_presentation_layout_geometry.py',layoutArgs:['--expected-slide-size-emu','12192000,6096000','--validate-heading-fit'],explicitTotalSlideCount:1,requiredNativeTableOwnerSlides:[],requiredNativeChartOwnerSlides:[],fontPolicy:{basis:'design',families:['SimSun']},verifyArtifactToolImport:true,receiptPath:workspace+'/.build/validation-final.json'});
console.log(JSON.stringify(result));
