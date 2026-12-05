import React from 'react';
import {AbsoluteFill, Composition, interpolate, registerRoot, spring, useCurrentFrame} from 'remotion';

type Scene = {index:number; animation_id:string; heading:string; labels:string[]; text:string; start:number; end:number};
type Props = {title:string; duration:number; scenes:Scene[]; ip_name:string};
const ink='#f1f5fc', muted='#8c9eb5', accent='#b9f66b', blue='#70b8ff';
const panel:React.CSSProperties={background:'#142338',border:'1px solid #2c415c',borderRadius:22,padding:'26px 20px',textAlign:'center',fontSize:29,fontWeight:700,overflowWrap:'anywhere'};
const Arrow=()=> <div style={{color:accent,fontSize:50,textAlign:'center',lineHeight:1}}>↓</div>;

const Diagram:React.FC<{scene:Scene;frame:number}>=({scene,frame})=>{
 const p=spring({frame,fps:30,config:{damping:18}});
 const labels=scene.labels;
 const box=(text:string,i:number,color=ink)=><div key={i} style={{...panel,color,padding:labels.length>3?'18px 16px':panel.padding,fontSize:labels.length>3?26:29,opacity:interpolate(frame,[i*5,i*5+12],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp'}),transform:`translateY(${(1-p)*25}px)`}}>{text}</div>;
 if(scene.animation_id==='amplify') return <div style={{display:'flex',flexDirection:'column',gap:22}}>
   <div style={{...panel,color:accent,fontSize:33,borderColor:accent}}>放大效应</div><Arrow/>
   <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:18}}>{labels.map((x,i)=><div key={i} style={{transform:`scale(${0.85+p*0.15})`}}>{box(x,i,i%2?blue:accent)}</div>)}</div>
 </div>;
 if(scene.animation_id==='channels') return <div style={{display:'flex',flexDirection:'column',gap:22}}>
   <div style={{fontSize:22,color:muted,textAlign:'center',letterSpacing:4}}>渠道拆解</div>
   <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:24}}>{labels.map((x,i)=><div key={i} style={{borderTop:`5px solid ${i%2?blue:accent}`,paddingTop:24}}>{box(x,i,i%2?blue:accent)}<div style={{display:'flex',justifyContent:'center',gap:9,marginTop:20}}>{[0,1,2,3].map(n=><div key={n} style={{width:14,height:14,borderRadius:7,background:i%2?blue:accent,opacity:.4+.6*Math.sin((frame+n*8)/25)**2}}/>)}</div></div>)}</div>
 </div>;
 if(scene.animation_id==='compare') return <div>
   <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:20}}>{labels.slice(0,2).map((x,i)=><div key={i} style={{...panel,minHeight:175,display:'flex',alignItems:'center',justifyContent:'center',borderColor:i?accent:blue,color:i?accent:blue,transform:`translateX(${(1-p)*(i?50:-50)}px)`}}>{x}</div>)}</div>
   <div style={{fontSize:24,color:muted,textAlign:'center',marginTop:24}}>分开看清，才能判断</div>
   {labels.slice(2).map((x,i)=><div key={i} style={{fontSize:28,textAlign:'center',marginTop:22}}>{x}</div>)}
 </div>;
 if(scene.animation_id==='flow') return <div style={{display:'flex',flexDirection:'column',gap:9}}>{labels.map((x,i)=><React.Fragment key={i}>{i>0&&<Arrow/>}{box(x,i,i===labels.length-1?accent:ink)}</React.Fragment>)}</div>;
 if(scene.animation_id==='checklist') return <div style={{display:'flex',flexDirection:'column',gap:18}}>{labels.map((x,i)=><div key={i} style={{...panel,textAlign:'left',display:'flex',gap:20,alignItems:'center',opacity:frame>i*7?1:0}}><span style={{color:accent,fontSize:25,fontFamily:'monospace'}}>0{i+1}</span>{x}</div>)}</div>;
 return <div style={{display:'flex',flexDirection:'column',gap:22}}>{labels.map((x,i)=>box(x,i,i===0?accent:ink))}</div>;
};

const SemanticIP:React.FC<Props>=(d)=>{
 const frame=useCurrentFrame(),t=frame/30;
 const scene=d.scenes.find(s=>t>=s.start&&t<s.end)||d.scenes[d.scenes.length-1];
 if(!scene)return <AbsoluteFill style={{background:'#0b1423'}}/>;
 const local=frame-Math.floor(scene.start*30);
 const subtitleParts=scene.text.match(/[^，。！？；：,!?;:]+[，。！？；：,!?;:]?/g)||[scene.text];
 const lines=subtitleParts.flatMap(s=>s.match(/.{1,19}/gu)||[]);
 const weights=lines.map(s=>s.length), sum=weights.reduce((a,b)=>a+b,0);
 const ratio=Math.min(.999,Math.max(0,(t-scene.start)/(scene.end-scene.start)));
 let accum=0,sub=lines[lines.length-1];
 for(let i=0;i<lines.length;i++){accum+=weights[i]/sum;if(ratio<accum){sub=lines[i];break;}}
 return <AbsoluteFill style={{background:'radial-gradient(ellipse at 80% 10%,#1b3045 0%,#0b1423 65%)',fontFamily:'Microsoft YaHei, sans-serif',color:ink}}>
   <AbsoluteFill style={{backgroundImage:'linear-gradient(#ffffff06 1px,transparent 1px),linear-gradient(90deg,#ffffff06 1px,transparent 1px)',backgroundSize:'48px 48px'}}/>
   <div style={{position:'absolute',top:55,left:48,color:accent,fontSize:19,letterSpacing:5}}>增长逻辑 / TALK & EXPLAIN</div>
   <div style={{position:'absolute',top:110,left:48,right:48,fontSize:d.title.length>24?27:35,fontWeight:800,lineHeight:1.45,maxHeight:125,overflow:'hidden'}}>{d.title}</div>
   <div style={{position:'absolute',top:245,left:48,right:48,display:'flex',gap:15,alignItems:'center'}}><span style={{fontFamily:'monospace',fontSize:20,color:accent}}>{String(scene.index+1).padStart(2,'0')}</span><div style={{height:1,background:'#31455c',flex:1}}/><span style={{fontSize:16,color:muted}}>语义图解</span></div>
   <div key={scene.index} style={{position:'absolute',top:300,left:48,right:48,opacity:Math.min(1,local/10)}}>
     <div style={{fontSize:38,fontWeight:800,lineHeight:1.45,marginBottom:32}}>{scene.heading}</div>
     <Diagram scene={scene} frame={local}/>
   </div>
   <div style={{position:'absolute',left:40,right:40,top:925,minHeight:70,display:'flex',alignItems:'center',justifyContent:'center',fontSize:30,lineHeight:1.5,textAlign:'center',fontWeight:700,textShadow:'0 2px 8px black'}}>{sub}</div>
   <div style={{position:'absolute',left:48,top:1080,width:350,color:muted,fontSize:23,lineHeight:1.8}}><div style={{color:ink,fontSize:26,whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>{d.ip_name}</div>观点拆解 · 看懂增长</div>
   <div style={{position:'absolute',bottom:34,left:48,color:muted,fontSize:16}}>AI辅助制作</div>
   <div style={{position:'absolute',bottom:0,height:5,width:`${Math.min(100,t/d.duration*100)}%`,background:accent}}/>
 </AbsoluteFill>;
};
const Root=()=> <Composition id="SemanticIP" component={SemanticIP} width={720} height={1280} fps={30} durationInFrames={30} defaultProps={{title:'',duration:1,scenes:[],ip_name:''}} calculateMetadata={({props})=>({durationInFrames:Math.ceil(props.duration*30)})}/>;
registerRoot(Root);
