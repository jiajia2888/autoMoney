const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('HxTechPages/assets/app.js', 'utf8');
test('production polling resumes after failure and ignores an old IP response', async () => {
 const code=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 const start=code.indexOf('async function loadJobs('),polling=code.slice(start,code.indexOf('async function uploadImage(',start));
 const elements={},timers=[];let fail=true;
 const ctx=vm.createContext({session:{id:4,workspace:{ip:{name:'测试'}}},jobsTimer:null,jobsRequest:0,jobsFailures:0,busy:false,generationJobs:[],
  request:async()=>{if(fail){fail=false;throw Error('temporary network failure');}return[];},
  $p:s=>elements[s]||={hidden:true,dataset:{},textContent:'',innerHTML:''},
  filterResults(){},showGenerationError(){},clearTimeout(){},setTimeout(fn,delay){timers.push({fn,delay});return timers.length;}});
 vm.runInContext(polling,ctx);
 await assert.rejects(ctx.loadJobs(),/temporary network failure/);
 assert.equal(timers[0].delay,10000);
 await timers[0].fn();
 assert.equal(timers[1].delay,5000);
 assert.equal(ctx.jobsFailures,0);
 let release;ctx.request=()=>new Promise(r=>{release=r;});
 const stale=ctx.loadJobs();ctx.session.id=5;release([{id:'old-ip'}]);await stale;
 assert.equal(timers.length,2);assert.equal(ctx.generationJobs.length,0);
});
test('backend disconnect is not reported as expired Douyin credentials', async () => {
 const ctx = vm.createContext({fetch: async () => {throw new TypeError('Failed to fetch')}, AbortSignal});
 vm.runInContext(source.slice(source.indexOf('async function api('), source.indexOf('const empty=')), ctx);
 await assert.rejects(ctx.api('/videos/1/transcript'), /本地服务未连接.*无需重新配置 Cookie/);
});
test('failed modal load leaves reading state and provides reconnection', () => {
 const fields = {};
 const ctx = vm.createContext({$: s => fields[s] ||= {}});
 vm.runInContext(source.slice(source.indexOf('function copyLoadError('), source.indexOf('async function loadCopy(')), ctx);
 ctx.copyLoadError(new Error('service disconnected'));
 assert.equal(fields['#copyState'].textContent, '暂时无法读取提取状态');
 assert.equal(fields['#copyStart'].disabled, false);
 assert.equal(fields['#copyStart'].textContent, '重新连接并读取');
});
test('platform switch clears old platform data and exposes shared monitor views', () => {
 const elements = {};
 const wx = {dataset:{platform:'wx'},classList:{toggle(){}},setAttribute(){}};
 const dy = {dataset:{platform:'dy'},classList:{toggle(){}},setAttribute(){}};
 const xhs = {dataset:{platform:'xhs'},classList:{toggle(){}},setAttribute(){}};
 const ctx = vm.createContext({state:{platform:'dy',page:4,view:'videos'},document:{querySelectorAll:()=>[wx,dy,xhs]},$:s=>elements[s] ||= {classList:{toggle(){}}},switchView(){},refresh(){}});
 const start=source.indexOf('function setPlatform(');
 vm.runInContext(source.slice(start,source.indexOf("document.querySelectorAll('[data-platform]').forEach(b=>b.onclick",start)),ctx);
 ctx.setPlatform('wx');
 assert.equal(ctx.state.platform,'wx');assert.equal(elements['#douyinWorkspace'].hidden,false);assert.equal(elements['#wechatWorkspace'].hidden,false);assert.equal(elements['#addBtn'].hidden,false);
 ctx.setPlatform('dy');assert.equal(elements['#douyinWorkspace'].hidden,false);assert.equal(elements['#wechatWorkspace'].hidden,true);
 ctx.setPlatform('xhs');assert.equal(ctx.state.platform,'xhs');assert.equal(elements['#douyinWorkspace'].hidden,false);assert.equal(elements['#wechatWorkspace'].hidden,true);assert.equal(elements['#metricFilterLabel'].textContent,'点赞 >');
});
test('WeChat upper-range counter does not render as an exact 100,002', () => {
 const elements = {'#sortFilter':{value:'likes'}};
 const ctx=vm.createContext({state:{platform:'wx',videos:[{id:1,platform_id:'x',account_id:2,title:'测试作品',likes:100002,hearts:100002,likes_exact:true,comments:1,shares:2}],accounts:[],page:1,total:1},$:s=>elements[s]||={value:'',setAttribute(){}},account:()=>({display_name:'作者'}),num:v=>Number(v).toLocaleString('en-US'),esc:String,safeCover:()=>'',safeLink:()=>'',dayKey:()=>'',date:()=>'',empty:()=>'',document:{querySelectorAll:()=>[]}});
 const start=source.indexOf('function renderVideos(');
 const helper=source.indexOf('function wechatMetric(');
 if(helper>=0)vm.runInContext(source.slice(helper,source.indexOf('function renderVideos(',helper)),ctx);
 vm.runInContext(source.slice(start,source.indexOf('function renderNotifications(',start)),ctx);
 ctx.renderVideos();
 assert.match(elements['#videoGrid'].innerHTML,/10万\+/);
 assert.doesNotMatch(elements['#videoGrid'].innerHTML,/精确大拇指/);
 assert.match(elements['#videoGrid'].innerHTML,/data-video-download="1" data-media-platform="wx"/);
});
test('authentication errors stay visible and network failures keep their own meaning', () => {
 for (const platform of ['wx','dy']) {
  for (const [message,expired] of [['登录会话已失效，请重新扫码',true],['接口网络失败或超时，请稍后重试',false],['微信连接或响应失败，暂未取得响应；请稍后重试（网络异常不代表登录失效）',false],['本地服务未连接或响应超时。请检查服务状态；这不代表登录失效，无需重新配置 Cookie 或反复扫码。',false]]) {
   const elements={};let removed=false;
   const ctx=vm.createContext({state:{platform,accounts:[{display_name:'作者',last_status:'error',last_error:message}]},$:s=>elements[s]||={classList:{remove(){removed=true}}}});
   const start=source.indexOf('function renderMonitorError(');
   vm.runInContext(source.slice(start,source.indexOf("$('#monitorErrorConnection').onclick",start)),ctx);
   ctx.renderMonitorError();
   assert.equal(elements['#monitorError'].hidden,false);
   assert.ok(elements['#monitorErrorText'].textContent.includes(message));
   assert.equal(removed,expired);
   assert.equal(elements['#monitorErrorConnection'].textContent,expired?'重新登录':'连接信息');
  }
 }
});
test('successful WeChat login closes dialog and refreshes connection', async () => {
 const fields={};let closed=false,refreshed=false;
 const ctx=vm.createContext({wxLoginID:'job',wxLoginEpoch:1,wxPollTimer:0,wxLoginMessages:{success:'成功'},state:{},clearTimeout(){},setTimeout(){throw Error('must stop polling')},$:s=>fields[s]||={open:true,removeAttribute(){},close(){closed=true;this.open=false}},api:async()=>({state:'success'}),refreshWechat:async()=>{refreshed=true},renderMonitorError(){},toast(){}});
 const start=source.indexOf('async function pollWechatLogin(');
 vm.runInContext(source.slice(start,source.indexOf("$('#wxLoginBtn').onclick",start)),ctx);
 await ctx.pollWechatLogin();assert.equal(refreshed,true);assert.equal(closed,true);
});
test('fresh verified WeChat connection is not overwritten by older authentication failure', () => {
 const elements={};let removed=false;
 const ctx=vm.createContext({state:{platform:'wx',wxConnection:{configured:true,verified_at:'2026-11-10T14:10:00+08:00'},accounts:[{display_name:'作者',last_status:'error',last_error:'视频号会话已失效，请重新扫码',last_checked_at:'2026-11-10T13:00:00+08:00'}]},$:s=>elements[s]||={classList:{remove(){removed=true}}}});
 const start=source.indexOf('function renderMonitorError(');vm.runInContext(source.slice(start,source.indexOf("$('#monitorErrorConnection').onclick",start)),ctx);
 ctx.renderMonitorError();assert.equal(removed,false);assert.equal(elements['#monitorError'].hidden,true);
});
test('batch author input splits and deduplicates with bounded requests', () => {
 const ctx=vm.createContext({});const start=source.indexOf('function parseWxAuthorQueries(');
 vm.runInContext(source.slice(start,source.indexOf('function wxAuthorExists(',start)),ctx);
 assert.deepEqual(Array.from(ctx.parseWxAuthorQueries('甲\n乙，甲;丙；丁')),['甲','乙','丙','丁']);
 assert.throws(()=>ctx.parseWxAuthorQueries(' '),/请输入/);
 assert.throws(()=>ctx.parseWxAuthorQueries(Array.from({length:21},(_,i)=>'作者'+i).join('\n')),/最多20/);
});
test('batch add saves only selected identities and retries only failures', async () => {
 const elements={};const calls=[];let fail=true,closed=false;
 const ctx=vm.createContext({state:{platform:'wx',accounts:[]},$:s=>elements[s]||={value:'60',close(){closed=true}},api:async(path,method,data)=>{calls.push(data.input);if(data.input==='b'&&fail)throw Error('接口超时');return {id:data.input,platform:'wx',platform_account_id:data.input}},refresh:async()=>{},toast(){}});
 const start=source.indexOf('let wxAuthors=');
 vm.runInContext(source.slice(start,source.indexOf("$('#wxAuthorForm').onsubmit",start)),ctx);
 vm.runInContext("setWxAuthorBusy=v=>{wxAuthorBusy=v};renderWxAuthors=()=>{};wxAuthorSelected.set('a',{username:'a',nickname:'甲'});wxAuthorSelected.set('b',{username:'b',nickname:'乙'})",ctx);
 await ctx.addWxAuthors();assert.deepEqual(calls,['a','b']);assert.equal(closed,false);assert.match(elements['#wxAuthorError'].textContent,/乙：接口超时/);
 fail=false;await ctx.addWxAuthors();assert.deepEqual(calls,['a','b','b']);assert.equal(closed,true);assert.equal(ctx.state.accounts.length,2);
});

test('saved Yuanbao session hides login unless an authentication error needs recovery', async () => {
 const fields={};const ctx=vm.createContext({$:s=>fields[s]||={open:true,removeAttribute(){}},mediaPlatform:'wx',yuanbaoQRShown:false,clearTimeout(){},setTimeout(){},yuanbaoTimer:null,pollYuanbao(){}});
 vm.runInContext(source.slice(source.indexOf('async function showYuanbao('),source.indexOf('async function pollYuanbao(')),ctx);
 await ctx.showYuanbao({configured:true,state:'idle',qr_ready:false});
 assert.equal(fields['#yuanbaoLogin'].hidden,true);
});

test('discovery honors download tab and keeps server pagination', async () => {
 for(const status of ['downloaded','not_downloaded']){
  const calls=[],fields={};let rendered=false;
  const ctx=vm.createContext({state:{platform:'wx',page:2,showAll:false,downloadStatus:status,media:{}},URLSearchParams,$:s=>fields[s]||={value:s==='#sortFilter'?'likes':''},document:{querySelector:()=>({classList:{contains:()=>false}})},api:async path=>{calls.push(path);return path.startsWith('/videos?')?{items:[{id:1}],total:27}:{1:{status:'success'}}},renderVideos(){rendered=true},toast(){}});
  vm.runInContext(source.slice(source.indexOf('let videoRequest='),source.indexOf('let notificationRequest=')),ctx);
  await ctx.loadVideos();const q=new URLSearchParams(calls[0].split('?')[1]);
  assert.equal(q.get('download_status'),status);assert.equal(q.get('min_likes'),status==='downloaded'?null:'10000');assert.equal(q.get('page'),'2');assert.equal(q.has('all'),false);assert.equal(ctx.state.total,27);assert.equal(ctx.state.videos.length,1);assert.equal(rendered,true);
 }
});
test('notification date query stays platform-scoped and stale responses are ignored', async () => {
 const calls=[],pending=[],fields={'#notificationPlatformFilter':{value:'wx'}};let renders=0;
 const ctx=vm.createContext({state:{platform:'wx',notificationFrom:'2026-11-11',notificationTo:'2026-11-11'},URLSearchParams,$:s=>fields[s]||={value:''},api:path=>{calls.push(path);return new Promise(resolve=>pending.push(resolve))},renderNotifications(){renders++}});
 vm.runInContext(source.slice(source.indexOf('let notificationRequest='),source.indexOf('async function filterNotifications(')),ctx);
 const old=ctx.loadNotifications();ctx.state.notificationFrom='2026-11-10';const latest=ctx.loadNotifications();pending[1]([{id:2}]);await latest;pending[0]([{id:1}]);await old;
 assert.match(calls[0],/platform=wx/);assert.match(calls[0],/date_from=2026-11-11/);assert.match(calls[0],/date_to=2026-11-11/);assert.equal(ctx.state.notifications[0].id,2);assert.equal(renders,1);
});
test('notification platform filter uses the explicit selected platform', async () => {
 const calls=[],fields={'#notificationPlatformFilter':{value:'xhs'},'#notificationKindFilter':{value:'threshold'}};
 const ctx=vm.createContext({state:{platform:'wx',notificationFrom:'',notificationTo:'',media:{}},URLSearchParams,$:s=>fields[s]||={value:''},api:async path=>{calls.push(path);return []},renderNotifications(){}});
 vm.runInContext(source.slice(source.indexOf('let notificationRequest='),source.indexOf('async function filterNotifications(')),ctx);
 await ctx.loadNotifications();
 const q=new URLSearchParams(calls[0].split('?')[1]);assert.equal(q.get('platform'),'xhs');assert.equal(q.get('kind'),'threshold');
});
test('notification filter rejects reversed dates and reset clears applied conditions',async()=>{
 const fields={'#notificationFrom':{value:'2026-11-12'},'#notificationTo':{value:'2026-11-11'},'#notificationPlatformFilter':{value:'xhs'}};let loaded=0,warn='';
 const ctx=vm.createContext({state:{notificationFrom:'old',notificationTo:'old'},$:s=>fields[s],toast:msg=>warn=msg,loadNotifications:async()=>loaded++});
 vm.runInContext(source.slice(source.indexOf('const DATE_VALUE='),source.indexOf('function bindDateRange(')),ctx);
 vm.runInContext(source.slice(source.indexOf('async function filterNotifications('),source.indexOf('async function refresh(')),ctx);
 await ctx.filterNotifications();assert.equal(loaded,0);assert.match(warn,/起始日期不能晚于结束日期/);assert.equal(ctx.state.notificationFrom,'old');await ctx.filterNotifications(true);assert.equal(loaded,1);assert.equal(ctx.state.notificationFrom,'');assert.equal(fields['#notificationTo'].value,'');assert.equal(fields['#notificationPlatformFilter'].value,'all');
});
test('transient WeChat poll failure resumes the same QR without forcing new login',async()=>{
 const fields={};let scheduled=0;
 const ctx=vm.createContext({wxLoginID:'same-qr',wxLoginEpoch:1,wxPollTimer:0,wxPollFailures:0,wxLoginDeadline:Date.now()+60000,wxLoginMessages:{},state:{},Date,clearTimeout(){},setTimeout(fn,delay){scheduled++;return 1},$:s=>fields[s]||={open:true,removeAttribute(){}},api:async()=>{const e=Error('DNS暂时失败');e.retryable=true;throw e}});
 const start=source.indexOf('async function pollWechatLogin(');vm.runInContext(source.slice(start,source.indexOf("$('#wxLoginBtn').onclick",start)),ctx);await ctx.pollWechatLogin();assert.equal(scheduled,1);assert.equal(ctx.wxLoginID,'same-qr');assert.equal(fields['#wxRetryPoll'].hidden,true);
});
test('expired WeChat wait never auto-retries indefinitely',async()=>{
 const fields={};let scheduled=0;const ctx=vm.createContext({wxLoginID:'same-qr',wxLoginEpoch:1,wxPollTimer:0,wxPollFailures:0,wxLoginDeadline:Date.now()-1,wxLoginMessages:{},state:{},Date,clearTimeout(){},setTimeout(){scheduled++},$:s=>fields[s]||={open:true,removeAttribute(){}},api:async()=>{const e=Error('暂时失败');e.retryable=true;throw e}});const start=source.indexOf('async function pollWechatLogin(');vm.runInContext(source.slice(start,source.indexOf("$('#wxLoginBtn').onclick",start)),ctx);await ctx.pollWechatLogin();assert.equal(scheduled,0);assert.equal(fields['#wxRetryPoll'].hidden,false);
});

test('renderAccounts displays bound IP and view-ip action', () => {
 const fields = {};
 const ctx = vm.createContext({
  state: {
   accounts: [{id: 1, display_name: '达总说', platform: 'wx', ip_id: 10, enabled: true, interval_minutes: 60, threshold: 10000, max_items: 100, last_status: 'success'}],
   ips: [{id: 10, name: '达总IP'}]
  },
  $: s => fields[s] ||= {innerHTML: '', value: ''},
  accountStatus: () => '正常',
  esc: String,
  date: () => '刚刚',
  num: String,
  safeLink: () => '#',
  empty: () => ''
 });
 const start = source.indexOf('const ipName=');
 vm.runInContext(source.slice(start, source.indexOf('const dayKey=', start)), ctx);
 ctx.renderAccounts();
 assert.match(fields['#accountList'].innerHTML, /IP: 达总IP/);
 assert.match(fields['#accountList'].innerHTML, /data-action="view-ip" data-ip="10"/);
});
test('only undownloaded rows offer selection and completed downloads leave selection',()=>{
 for(const platform of ['wx','dy'])for(const downloaded of [false,true]){
  const elements={};const state={platform,view:'videos',downloadStatus:downloaded?'downloaded':'not_downloaded',videos:[{id:1,title:'作品',likes:10001,likes_exact:true}],accounts:[],selectedVideos:new Set([1]),media:{1:{status:downloaded?'success':'idle'}},page:1,total:1};
  const ctx=vm.createContext({state,$:s=>elements[s]||={value:s==='#sortFilter'?'likes':'',setAttribute(){}},account:()=>({display_name:'作者'}),num:String,esc:String,safeCover:()=>'',safeLink:()=>'',dayKey:()=>'',date:()=>'',empty:()=>'',document:{querySelectorAll:()=>[]}});
  const start=source.indexOf('function wechatMetric(');vm.runInContext(source.slice(start,source.indexOf('function renderNotifications(',start)),ctx);
  const selection=source.indexOf('function renderSelectionBar(');vm.runInContext(source.slice(selection,source.indexOf("document.addEventListener('click'",selection)),ctx);
  ctx.renderVideos();
  assert.equal(elements['#videoGrid'].innerHTML.includes('data-cart-video='),!downloaded);
  assert.equal(state.selectedVideos.has(1),!downloaded);
  assert.equal(elements['#selectionBar'].hidden,downloaded);
 }
});
test('view account clears unrelated rows and stale filters before loading that account',async()=>{
 const fields={};let click;
 const state={platform:'wx',selectedIP:'10',downloadStatus:'downloaded',showAll:true,page:5,videos:[{id:99,account_id:2}],total:1};
 const $=s=>fields[s]||={value:'stale',innerHTML:'other account videos',textContent:'',addEventListener(event,fn){click=fn}};
 const tabs=[{dataset:{downloadStatus:'not_downloaded'},classList:{toggle(){}},setAttribute(){}},{dataset:{downloadStatus:'downloaded'},classList:{toggle(){}},setAttribute(){}}];
 const modes=[{dataset:{mode:'all'},classList:{toggle(){}},setAttribute(){}}];
 const ctx=vm.createContext({state,$,account:()=>({id:7,display_name:'老魏说ai'}),document:{querySelectorAll:selector=>selector==='[data-mode]'?modes:tabs},switchView(){state.view='videos'},renderSelectionBar(){},toast(message){throw Error(message)},loadVideos:async()=>{
  assert.equal(state.videos.length,0,'other account rows remain visible');
  assert.equal(state.selectedIP,'');assert.equal($('#accountFilter').value,'7');assert.equal(state.page,1);assert.equal(state.showAll,false);assert.equal(state.downloadStatus,'not_downloaded');assert.equal($('#likeFilter').value,'');assert.equal($('#searchInput').value,'');
 }});
 const helper=source.indexOf('async function openAccountWorks(');if(helper>=0)vm.runInContext(source.slice(helper,source.indexOf("$('#accountList').addEventListener",helper)),ctx);
 const start=source.indexOf("$('#accountList').addEventListener");vm.runInContext(source.slice(start,source.indexOf('\n',start)),ctx);
 await click({target:{closest:()=>({dataset:{action:'view-account',id:'7'}})}});
 assert.equal(state.videos.length,0);
});
test('specific account query includes low-like and zero-like works',async()=>{
 const fields={};const calls=[];
 const ctx=vm.createContext({state:{platform:'wx',page:1,showAll:false,downloadStatus:'not_downloaded',media:{}},URLSearchParams,$:s=>fields[s]||={value:s==='#accountFilter'?'7':s==='#sortFilter'?'newest':''},document:{querySelector:()=>({classList:{contains:()=>false}})},api:async path=>{calls.push(path);return {items:[],total:0}},renderVideos(){},toast(){}});
 vm.runInContext(source.slice(source.indexOf('let videoRequest='),source.indexOf('let notificationRequest=')),ctx);await ctx.loadVideos();
 const q=new URLSearchParams(calls[0].split('?')[1]);assert.equal(q.get('account_id'),'7');assert.equal(q.has('min_likes'),false);
});
test('account-scoped list rejects rows belonging to another account',async()=>{
 const fields={};const ctx=vm.createContext({state:{platform:'wx',page:1,showAll:false,downloadStatus:'not_downloaded',media:{},videos:[],total:0},URLSearchParams,$:s=>fields[s]||={value:s==='#accountFilter'?'7':'',textContent:''},document:{querySelector:()=>({classList:{contains:()=>false}})},api:async()=>({items:[{id:99,account_id:2}],total:1}),renderVideos(){throw Error('wrong author rendered')},toast(){}});
 vm.runInContext(source.slice(source.indexOf('let videoRequest='),source.indexOf('let notificationRequest=')),ctx);
 await assert.rejects(()=>ctx.loadVideos(),/账号.*不一致/);assert.equal(ctx.state.videos.length,0);
});

test('cart downloaded library uses server pagination and independent IP filter',async()=>{
 const cartSource=fs.readFileSync('HxTechPages/assets/cart.js','utf8');const calls=[];
 const ctx=vm.createContext({completedRequest:0,completedPlatform:'',state:{platform:'wx',media:{}},filter:'0',page:2,mode:'downloaded',completed:[],completedTotal:0,URLSearchParams,api:async path=>{calls.push(path);return {items:[{id:3,likes:0}],total:25}},render(){}});
 vm.runInContext(cartSource.slice(cartSource.indexOf('async function loadCompleted('),cartSource.indexOf('async function sync(')),ctx);
 await ctx.loadCompleted();const q=new URLSearchParams(calls[0].split('?')[1]);assert.equal(q.get('download_status'),'downloaded');assert.equal(q.get('page'),'2');assert.equal(q.get('cart_ip_id'),'0');assert.equal(q.has('min_likes'),false);assert.equal(q.has('all'),false);assert.equal(ctx.completed[0].id,3);
});
test('platform switch during cart refresh does not repaint accounts from the old platform',async()=>{
 let release,entered;const pending=new Promise(r=>release=r),ready=new Promise(r=>entered=r);let rendered=0;const fields={};
 const ctx=vm.createContext({state:{platform:'wx'},$:s=>fields[s]||={dataset:{}},api:async path=>path.startsWith('/accounts')?[{id:7}]:{},loadNotifications:async()=>[],showWechatConnection(){},Cart:{sync:async()=>{entered();await pending}},renderAccounts(){rendered++},refreshWechat(){}});
 vm.runInContext(source.slice(source.indexOf('async function refresh('),source.indexOf('function openAccount(')),ctx);
 const task=ctx.refresh();await ready;ctx.state.platform='xhs';ctx.refresh=()=>{};release();await task;assert.equal(rendered,0);
});

test('download tab preserves IP account filters and ignores late previous tab response',async()=>{
 const fields={'#accountFilter':{value:'7'},'#ipFilter':{value:'3'},'#sortFilter':{value:'published'},'#likeFilter':{value:'100'},'#searchInput':{value:'课程'},'#publishedFrom':{value:'2026-11-01'},'#publishedTo':{value:'2026-11-15'},'#cohortFilter':{value:'baseline'}};
 const modes=['all','downloaded','hits','exact'].map(mode=>({dataset:{mode},classList:{active:mode==='all',toggle(k,v){this.active=v},contains(){return this.active}}}));
 const pending=[],calls=[];let renders=0;
 const ctx=vm.createContext({state:{platform:'wx',page:3,showAll:false,selectedIP:'3',downloadStatus:'not_downloaded',media:{},videoFrom:'2026-11-01',videoTo:'2026-11-15'},URLSearchParams,$:s=>fields[s]||={value:''},document:{querySelectorAll:()=>modes,querySelector:s=>modes.find(b=>s.includes('"'+b.dataset.mode+'"'))},api:path=>{calls.push(path);return path.startsWith('/videos?')?new Promise(resolve=>pending.push(resolve)):Promise.resolve({2:{status:'success'}})},renderVideos(){renders++},toast(){}});
 vm.runInContext(source.slice(source.indexOf('let videoRequest='),source.indexOf('let notificationRequest=')),ctx);
 vm.runInContext(source.slice(source.indexOf('function selectVideoMode('),source.indexOf('function commitVideoDates(')),ctx);
 const before=JSON.stringify(fields),old=ctx.loadVideos(),latest=ctx.selectVideoMode('downloaded');
 assert.equal(JSON.stringify(fields),before);assert.equal(ctx.state.page,1);assert.equal(ctx.state.selectedIP,'3');
 const q=new URLSearchParams(calls[1].split('?')[1]);
 for(const [k,v] of Object.entries({download_status:'downloaded',account_id:'7',ip_id:'3',sort:'published',min_likes:'100',q:'课程',published_from:'2026-11-01',published_to:'2026-11-15',cohort:'baseline'}))assert.equal(q.get(k),v);
 assert.equal(q.has('over_date_from'),false);assert.equal(q.has('over_date_to'),false);
 pending[1]({items:[{id:2,account_id:7}],total:1});await latest;pending[0]({items:[{id:1,account_id:7}],total:1});await old;
 assert.equal(ctx.state.videos[0].id,2);assert.equal(renders,1);
 const back=ctx.selectVideoMode('all');pending[2]({items:[],total:0});await back;
 assert.equal(ctx.state.downloadStatus,'not_downloaded');assert.equal(JSON.stringify(fields),before);assert.equal(modes[0].classList.active,true);
});

test('scene results show latest success, preserve active jobs and fold older results',()=>{
 const scene=fs.readFileSync('HxTechPages/assets/scene-production.js','utf8');const ctx=vm.createContext({});
 vm.runInContext(scene.slice(scene.indexOf(' function groupResults('),scene.indexOf(' function resultCard(')),ctx);
 const input=[{id:'old',state:'success',created_at:'2026-11-14'},{id:'new',state:'success',created_at:'2026-11-15'},{id:'pending',state:'composing',created_at:'2026-11-16'},{id:'failed',state:'failed',created_at:'2026-11-17'}];
 const groups=ctx.groupResults(input);
 assert.equal(groups.latest.id,'new');assert.equal(groups.active[0].id,'pending');assert.deepEqual(Array.from(groups.history,j=>j.id),['failed','old']);assert.equal(input[0].id,'old');
 const afterDelete=ctx.groupResults(input.filter(j=>j.id!=='new'));assert.equal(afterDelete.latest.id,'old');
 const empty=ctx.groupResults([]);assert.equal(empty.latest,undefined);assert.equal(empty.history.length,0);
});

test('material navigation is global and exposes unbound ownership',()=>{
 const html=fs.readFileSync('HxTechPages/index.html','utf8');
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 assert.match(html,/data-prod-tab="copies"><span>▤<\/span>文案库<\/button>/);
 assert.match(html,/data-prod-tab="images"><span>▧<\/span>图片库<\/button>/);
 assert.match(html,/data-prod-tab="resources"><span>♫<\/span>声音库<\/button>/);
 assert.doesNotMatch(html,/data-prod-tab="copies"[^>]*>[^<]*IP文案池/);
 assert.match(production,/id="prodMaterialScope"/);
 assert.match(production,/未绑定 IP/);
 assert.match(production,/\/library\/copies/);
 assert.match(production,/\/library\/assets/);
 assert.match(production,/data-do="deleteIP"/);
 assert.match(production,/request\(`\/ips\/\$\{id\}`,'DELETE'\)/);
 assert.match(production,/都会保留，并改为“未绑定 IP”/);
 const css=fs.readFileSync('HxTechPages/assets/production.css','utf8');
 assert.match(production,/class="copy-library-card/);
 assert.match(production,/class="copy-detail-text"/);
 assert.doesNotMatch(production,/class="pool-filters"/);
 assert.doesNotMatch(production,/id="prodCopyIntake"/);
 assert.doesNotMatch(production,/data-copy-full=/);
 assert.doesNotMatch(production,/class="copy-owner /);
 assert.doesNotMatch(production,/class="copy-owner-control"/);
 assert.match(production,/data-copy-rel=/);
 assert.match(production,/button\.setAttribute\('aria-busy','true'\)/);
 assert.match(production,/源文案 #/);
 assert.doesNotMatch(css,/\.copy-library-card\.is-expanded \.copy-library-excerpt/);
 assert.match(production,/data-do="openVoiceBinding"/);
 assert.match(production,/id="prodVoiceBindingDialog"/);
 assert.match(production,/data-do="syncVoiceBinding"/);
 assert.match(production,/data-bind-superdir-voice=/);
 assert.match(production,/不同 IP 的声音不会混用/);
 assert.match(production,/await session\.save\(\);saved\(\);renderVoiceBinding\(\)/);
 assert.match(css,/#prodVoiceBindingDialog/);
 assert.match(production,/data-do="startVoiceClone"/);
 assert.match(production,/id="prodVoiceCloneFile"[^>]*accept="audio\/\*,video\/\*/);
 assert.match(production,/预计消耗 10 点算力/);
 assert.match(production,/不会分离背景音乐/);
 assert.match(production,/\/voice-clones/);
 assert.match(production,/data\.set\('request_id',requestID\)/);
 assert.match(production,/localStorage\.setItem\(storageKey,requestID\)/);
 assert.match(production,/remote_id===job\.remote_id/);
 assert.match(production,/for\(let attempt=0;attempt<8&&!voice;attempt\+\+\)/);
 assert.match(production,/任务已保留，重新打开关联窗口会继续同步/);
 assert.match(css,/\.prod-voice-clone-form/);
});

test('production remembers the last selected slice per IP',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 const values=new Map();
 const ctx=vm.createContext({session:{id:7},localStorage:{getItem:key=>values.get(key)||null,setItem:(key,value)=>values.set(key,value)}});
 const start=production.indexOf('const sliceMemoryKey=');
 vm.runInContext(production.slice(start,production.indexOf('const sceneSelections=',start)),ctx);
 ctx.rememberSliceVideo(3027);
 assert.equal(ctx.rememberedSliceVideo(7),3027);
 ctx.session.id=8;
 assert.equal(ctx.rememberedSliceVideo(8),0);
 ctx.rememberSliceVideo(99);
 assert.equal(ctx.rememberedSliceVideo(8),99);
 assert.equal(ctx.rememberedSliceVideo(7),3027);
 ctx.rememberDirectVideo(108);
 assert.equal(ctx.rememberedDirectVideo(8),108);
 assert.equal(ctx.rememberedDirectVideo(7),0);
});
test('video digital person shares the photo compose card and only offers local uploads',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 // 视频数字人 = 图片数字人同一张卡片：第1步换成视频，第2-4步（声音/文案/配对）共用。
 assert.match(production,/\$p\('#prodMake'\)\.hidden=!\['make','direct','slices'\]\.includes\(tab\)/);
 assert.match(production,/\$p\('#prodSlices'\)\.hidden=tab!=='slices'/);
 assert.match(production,/视频生数字人/);
 const picker=production.slice(production.indexOf(' async function openVideoPicker('),production.indexOf(' async function generateVideoPairs('));
 assert.match(picker,/g\.ip_id===session\.id/);
 assert.match(picker,/v\.platform==='local'/);
 assert.doesNotMatch(picker,/importFromCart|购物车/);
 const gen=production.slice(production.indexOf(' async function generateVideoPairs('),production.indexOf(' async function generatePairs('));
 assert.match(gen,/direct:true/);
 assert.match(gen,/i\+=10/); // 每批最多10条
});
test('视频二创 is one page and step 4 reuses the video compose card with AI clips',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 assert.doesNotMatch(production,/<span>STEP 04<\/span><h3>文案裂变/);
 assert.doesNotMatch(production,/<span>STEP 05<\/span><h3>数字人合成/);
 assert.match(production,/\[data-workflow-panel\]'\)\.forEach\(el=>el\.hidden=false\)/);
 assert.match(production,/function sceneMake\(\)\{return workflow==='slices';\}/);
 assert.match(production,/id="prodSliceCompose"/);
 const gen=production.slice(production.indexOf(' async function generateClipPairs('),production.indexOf(' async function generateVideoPairs('));
 assert.match(gen,/clip_id:p\.image_id/);
 assert.match(gen,/direct:false/);
 assert.match(gen,/video_id:clips\.video/);
 assert.match(gen,/i\+=10/);
 const PB=require('../HxTechPages/assets/photo-batch.js');
 const st=PB.load('1:2','','c');st.ip=1;
 PB.add(st,'abc123');PB.add(st,'def456');
 assert.deepStrictEqual(st.images,['abc123','def456']);
 PB.toggle(st,[{id:7,title:'t'}],PB.id(st,'abc123'),7);
 assert.deepStrictEqual(PB.plan(st.images,[{id:7}],st.mode,st.custom),[{image_id:'def456',copy_id:7}]);
 assert.match(PB.stripHTML(st),/scene-videos\/abc123\/poster/);
 // STEP 03 出片 → 事件 → STEP 04 自动加入，且只加一次（记住已见过的）。
 const scene=fs.readFileSync('HxTechPages/assets/scene.js','utf8');
 assert.match(scene,/new CustomEvent\('scene:videos-ready'/);
 assert.match(production,/addEventListener\('scene:videos-ready'/);
 const fill=production.slice(production.indexOf(' async function autoFillClips('),production.indexOf(' async function openClipPicker('));
 assert.match(fill,/known\.has\(c\.id\)/);
 assert.match(fill,/PhotoBatch\.MAX_IMAGES/);
 const html=fs.readFileSync('HxTechPages/index.html','utf8');
 assert.match(html,/\/assets\/production\.js\?v=20261124-superdirpick2/);
});
test('selected copy cards can be removed from the batch without deleting the copy',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 assert.match(production,/data-remove-batch-copy="\$\{copies\[c\.index-1\]\.id\}"/);
 const h=production.slice(production.indexOf("closest('[data-remove-batch-copy]')"),production.indexOf("closest('[data-save-batch-copy]')"));
 assert.match(h,/dirty\)await saveBatchCopy\(id\)/);
 assert.match(h,/batchCopies\.delete\(id\);batchSummary\(\)/);
 assert.doesNotMatch(h,/DELETE|\/delete/);
});
test('batch copy-pool button reaches the picker dialog',()=>{
 const batch=fs.readFileSync('HxTechPages/assets/batch.js','utf8');
 const button={disabled:false,dataset:{pb:'pickPool'}};
 const ctx=vm.createContext({
  ctx:{},copyOrigin:'all',pool:[{id:6,title:'文案',body:'正文'}],
  selectedClips:()=>[{id:'direct-1'}],state:()=>({}),filterCopiesByOrigin:(items)=>items,
  toast(){},window:{},document:{createElement(){throw Error('reached-dialog')}},
 });
 const start=batch.indexOf(' function onClick('),end=batch.indexOf(' function onChange(',start);
 vm.runInContext(batch.slice(start,end),ctx);
 const event={target:{closest:selector=>selector==='[data-pb]'?button:null},preventDefault(){}};
 assert.throws(()=>ctx.onClick(event),/reached-dialog/);
});
test('copy library cards show created time and can delete via library API',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 const css=fs.readFileSync('HxTechPages/assets/production.css','utf8');
 const html=fs.readFileSync('HxTechPages/index.html','utf8');
 assert.match(production,/function copyListTime\(/);
 assert.match(production,/data-copy-delete="\$\{c\.id\}"/);
 assert.match(production,/request\(`\/library\/copies\/\$\{c\.id\}`,'DELETE'\)/);
 assert.match(production,/batchCopies\.delete\(c\.id\)/);
 assert.match(css,/\.copy-delete-link/);
 assert.match(html,/production\.js\?v=20261124-superdirpick2/);
 const ctx=vm.createContext({esc:s=>s,isVariantCopy:()=>false,platLabel:()=>'视频号',batchCopies:new Map(),detailCopyId:0,session:{id:1}});
 const start=production.indexOf(' function copyListExcerpt('),end=production.indexOf(' function renderCopyDetail(',start);
 vm.runInContext(production.slice(start,end),ctx);
 const card=ctx.libraryCopyCard({id:9,ip_id:1,title:'标题',body:'正文内容',category:'未分类',platform:'wechat',created_at:'2026-11-19T15:38:00+08:00',derived_count:0});
 assert.match(card,/data-copy-delete="9"/);
 assert.match(card,/<time datetime="2026-11-19T15:38:00\+08:00">/);
});
test('material library collapses the production header to one toolbar row',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 const css=fs.readFileSync('HxTechPages/assets/production.css','utf8');
 const html=fs.readFileSync('HxTechPages/index.html','utf8');
 const app=fs.readFileSync('HxTechPages/assets/app.js','utf8');
 assert.match(production,/classList\.toggle\('prod-material'/);
 assert.match(production,/compact\?\(superdirState\.enabled\?'🛡️ 守护开'/);
 assert.match(css,/body\.prod-material #view-production \.prod-bar\{[^}]*flex-wrap:nowrap/);
 assert.match(css,/body\.prod-material #pageDesc\{display:none\}|body\.prod-material \.heading \.eyebrow,body\.prod-material \.date-label,body\.prod-material #pageDesc\{display:none\}/);
 assert.match(app,/classList\.remove\('prod-material','prod-view'\)/);
 assert.match(html,/production\.css\?v=20261124-superdirpick2/);
 assert.match(html,/production\.js\?v=20261124-superdirpick2/);
});
test('copy library left cards stay compact with truncated excerpts',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 const css=fs.readFileSync('HxTechPages/assets/production.css','utf8');
 const html=fs.readFileSync('HxTechPages/index.html','utf8');
 const ctx=vm.createContext({esc:s=>s,isVariantCopy:()=>false,platLabel:()=>'视频号',batchCopies:new Map(),detailCopyId:0,session:{id:1}});
 const start=production.indexOf(' function copyListExcerpt('),end=production.indexOf(' function renderCopyDetail(',start);
 vm.runInContext(production.slice(start,end),ctx);
 assert.equal(ctx.copyListExcerpt('短句'),'短句');
 const long='口播正文'.repeat(20);
 assert.equal(ctx.copyListExcerpt(long),`${long.slice(0,42)}…`);
 assert.equal(ctx.copyListExcerpt(long,10),`${long.slice(0,10)}…`);
 const card=ctx.libraryCopyCard({id:1,ip_id:1,title:'标题',body:'正文\n换行   再写一段很长很长很长的内容用来确认摘要会被截断并且不会把整篇塞进左侧列表里',category:'未分类',platform:'wechat',derived_count:0});
 const excerpt=card.match(/class="copy-library-excerpt">([^<]*)</)[1];
 assert.equal(excerpt,'正文 换行 再写一段很长很长很长的内容用来确认摘要会被截断并且不会把整篇塞进左侧列表…');
 assert.doesNotMatch(excerpt,/\n/);
 assert.match(css,/#prodPool \.copy-library-card\{[^}]*padding:5px 8px/);
 assert.match(css,/#prodPoolList\{[^}]*gap:4px/);
 assert.match(css,/\.scene-video-progress\{[^}]*overflow:hidden/);
 assert.match(css,/\.scene-video-progress progress\{[^}]*-webkit-appearance:none/);
 assert.match(html,/production\.css\?v=20261124-superdirpick2/);
 assert.match(html,/scene\.js\?v=20261124-enginewait2/);
});
test('wash fission editor gives the source text most of the panel height',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 const css=fs.readFileSync('HxTechPages/assets/production.css','utf8');
 assert.match(production,/id="wbSourceText" rows="14"/);
 assert.match(production,/bench\.dataset\.detailTab=value/);
 assert.match(production,/class="wb-controls"/);
 assert.doesNotMatch(production,/class="wb-head"/);
 assert.match(css,/#copyDetailEditor\{[^}]*display:flex/);
 assert.match(css,/#prodPool #copyDetailEditor \.wb-source-box\{[^}]*flex:1 1 0/);
 assert.match(css,/#prodPool #copyDetailEditor #wbSourceText\{[^}]*resize:none/);
 assert.match(css,/#prodPool \.pool-right\[data-detail-tab=edit\]\{[^}]*grid-template-rows:32px 52px 30px minmax\(0,1fr\)/);
});
test('unbound variant copy is used directly while ordinary copy still asks to bind',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 const ctx=vm.createContext({
  session:{id:3},wbState:{copyId:0},batchCopies:new Map(),
  isVariantCopy:c=>c.category==='文案裂变'||c.category==='AI洗稿',
  esc:String,platBadge:()=>'',
 });
 const start=production.indexOf(' function copyDetailActions('),end=production.indexOf(' function libraryCopyCard(',start);
 vm.runInContext(production.slice(start,end),ctx);
 const variant=ctx.copyDetailActions({id:3,ip_id:0,title:'裂变稿',body:'正文',category:'文案裂变'});
 const ordinary=ctx.copyDetailActions({id:8,ip_id:0,title:'原稿',body:'正文',category:'未分类'});
 assert.match(variant,/▶ 使用文案/);
 assert.doesNotMatch(variant,/绑定并使用/);
 assert.match(ordinary,/绑定并使用/);
});
test('edited selected copy is saved before generation and failed save remains dirty',async()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8'),calls=[],copy={title:'文案',body:'修改后的内容',category:'分类',dirty:true},button={};let fail=true;
 const ctx=vm.createContext({batchCopies:new Map([[9,copy]]),batchKeys:new Map([['old','key']]),rememberCopies:()=>{},session:{id:1},PRODUCTION_SCRIPT_MAX_LENGTH:5000,root:{_copies:[{id:9,body:'原文'}]},$p:()=>button,request:async(...args)=>{calls.push(args);if(fail)throw Error('保存失败')}});
 vm.runInContext(production.slice(production.indexOf(' async function saveBatchCopy('),production.indexOf(" root.addEventListener('input',e=>{const id=Number(e.target.dataset.editBatchCopy)")),ctx);
 await assert.rejects(()=>ctx.saveBatchCopies(),/保存失败/);assert.equal(copy.dirty,true);
 fail=false;await ctx.saveBatchCopies();assert.equal(calls[1][0],'/ips/1/copies/9');assert.equal(calls[1][2].body,'修改后的内容');assert.equal(calls[1][2].category,'分类');assert.equal(copy.dirty,false);assert.equal(ctx.batchKeys.size,0);assert.equal(button.textContent,'已保存');
});
test('single date range: one group per page, auto-apply, inclusive hint and validation',()=>{
 const html=fs.readFileSync('HxTechPages/index.html','utf8');
 assert.equal((html.match(/class="date-filter date-range"/g)||[]).length,2);
 assert.doesNotMatch(html,/overDateFrom|overDateTo|发现过万日期<input|id="notificationFilter"/);
 assert.match(html,/app\.js\?v=20261121-datepresets1/);assert.match(html,/app\.css\?v=20261121-datepresets1/);
 assert.doesNotMatch(source,/over_date_from|over_date_to|\$\('#publishedFrom'\)\.value\)q\.set/);
 const ctx=vm.createContext({});
 vm.runInContext(source.slice(source.indexOf('const DATE_VALUE='),source.indexOf('function bindDateRange(')),ctx);
 assert.equal(ctx.cleanDate('2026-11-01'),'2026-11-01');assert.equal(ctx.cleanDate('old'),'');assert.equal(ctx.cleanDate(undefined),'');
 const mk=v=>({value:v,validity:{badInput:false}}),hint={textContent:'',classList:{on:false,toggle(k,v){this.on=v}}},clear={hidden:true};
 let from=mk('2026-11-01'),to=mk('2026-11-15');
 assert.equal(ctx.syncDateRange(from,to,hint,clear),'');assert.equal(hint.textContent,'共 15 天（含结束日）');assert.equal(clear.hidden,false);assert.equal(to.min,'2026-11-01');assert.equal(from.max,'2026-11-15');
 from=mk('2026-11-16');assert.match(ctx.syncDateRange(from,to,hint,clear),/起始日期不能晚于结束日期/);assert.equal(hint.classList.on,true);
 from=mk('');to=mk('');assert.equal(ctx.syncDateRange(from,to,hint,clear),'');assert.equal(hint.textContent,'不限');assert.equal(clear.hidden,true);
 from={value:'',validity:{badInput:true}};assert.match(ctx.dateRangeError(from,to),/未填完整/);
 const pCtx=vm.createContext({Date});
 vm.runInContext(source.slice(source.indexOf('function presetFromDate('),source.indexOf('function syncDatePresetButtons(')),pCtx);
 assert.equal(pCtx.presetFromDate('all'),'');
 assert.match(pCtx.presetFromDate('3m'),/^\d{4}-\d{2}-\d{2}$/);
 assert.match(pCtx.presetFromDate('6m'),/^\d{4}-\d{2}-\d{2}$/);
 assert.match(pCtx.presetFromDate('1y'),/^\d{4}-\d{2}-\d{2}$/);
 assert.ok(pCtx.presetFromDate('1y')<pCtx.presetFromDate('6m')&&pCtx.presetFromDate('6m')<pCtx.presetFromDate('3m'));
});
test('video remix pipeline lists only videos the user added, never auto-importing downloads',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 const load=production.slice(production.indexOf(' async function loadSlices('),production.indexOf(' async function loadSlices(')+600);
 assert.match(load,/if\(tab!=='direct'\)q\.set\('scope','pipeline'\)/);
 assert.match(production,/slices\/upload\?auto_slice=\$\{tab==='direct'\?'0':'1'\}\$\{tab==='direct'\?'':'&pipeline=1'\}/);
 assert.match(production,/pickPipelineVideo:async\(\)=>openPipelinePicker\(\)/);
 assert.match(production,/\/pipeline-videos`,'POST',\{video_id:id\}/);
 assert.match(production,/removePipelineVideo:/);
 assert.doesNotMatch(production,/nav \[data-view=cart\]'\)\?\.click\(\);toast\('在购物车将片源关联当前 IP/);
});
test('video digital-human step 1 can pick 超级编导 video avatars and reuses them on generate',()=>{
 const production=fs.readFileSync('HxTechPages/assets/production.js','utf8');
 assert.match(production,/data-do="pickSuperdirVideo">☁ 从超级编导选视频<\/button>/);
 assert.match(production,/pickSuperdirVideo:async\(\)=>openSuperdirPicker\(\)/);
 assert.match(production,/\/production\/ips\/\$\{ip\}\/superdir-videos/);
 assert.match(production,/\/production\/ips\/\$\{session\.id\}\/superdir-batches/);
 assert.match(production,/不上传视频、不重新建模/);
 const gen=production.slice(production.indexOf('async function generateVideoPairs('),production.indexOf('async function generatePairs('));
 assert.match(gen,/PhotoBatch\.isSd\(video\)\)\{groups\.delete\(video\)/);
 assert.ok(gen.indexOf('superdir-batches')<gen.indexOf('pipeline-batches'));
});
test('scene bar generate waits for the background engine check instead of reporting not ready',()=>{
 const scene=fs.readFileSync('HxTechPages/assets/scene.js','utf8');
 const open=scene.slice(scene.indexOf(' async function open('),scene.indexOf(' // Inline bar under'));
 assert.match(open,/if\(operation&&!opts\.autoStart\)throw/);
 const auto=open.slice(open.indexOf('if(opts.autoStart){'));
 assert.ok(auto.indexOf('await settle()')<auto.indexOf('await run('));
 assert.match(auto,/await run\(async\(\)=>\{await check\(\);if\(ready\)\{attempted=true;await startJob\(\);\}\}\)/);
 assert.match(auto,/未开始生成（未扣费）/);
 assert.match(scene,/已取消，未提交、未扣费/);
});
