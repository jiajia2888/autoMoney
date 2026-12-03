// Mock native callbacks only. No network access or real account posting.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
let source=fs.readFileSync(path.join(__dirname,'../.cache/client-protocol/comment-action-api-client.js'),'utf8');
const config={token:'fixture-token',video_id:'fixture-video',comment_text:'fixture comment',reply_text:'fixture reply',expires_at:Date.now()+60000};
source=source.replace(/var config = [^\n]+;/,'var config = '+JSON.stringify(config)+';');
const events=[],outputs=[],writes=[],reads=[];
const original=function(name,params,callback){assert.equal(this,bridge);if(callback)callback({jsapi_resp:{ret:0}})};
const bridge={invoke:original};
const store=()=>({currentAlias:{username:'fixture-user',nickname:'fixture'},currentRoleType:2,finderUsername:'fixture-finder'});store.$id='me';
const api={finderBasereq:{},async finderGetCommentList(payload){reads.push(payload);return {errCode:0,data:{commentInfo:[]}}},
 async finderGetCommentDetail(){return {errCode:0,data:{object:{id:config.video_id,objectNonceId:'fixture-nonce',contact:{username:'other'},sessionBuffer:'fixture-buffer'}}}},
 computeParams(request){return {req_json:JSON.stringify(request.data),url:'/cgi-bin/micromsg-bin/pc_findercomment',cgi_cmdid:4062,is_security_check:true}},
 async finderComment(payload){writes.push(payload);bridge.invoke('finderH5ExtTransfer',{cgi_cmdid:4062,is_security_check:true},()=>{});return {errCode:0,data:{BaseResponse:{Ret:0},commentId:payload.optype===0?'comment-'+writes.length:undefined}}}
};
const context=vm.createContext({window:{WXE:{onAPILoaded(fn){events.push(fn)}},WXU:{API:api,API2:{}},WeixinJSBridge:bridge},document:{readyState:'loading',addEventListener(){}},console:{log(){},warn(){},error(){}},URL,setTimeout,clearTimeout});
new vm.Script(source).runInContext(context,{timeout:2000});
events.forEach(fn=>fn({store}));
const client=context.window.__wx_api_client;client.buildFeedProfilePayload=async body=>body;client.sendResponse=(_,response)=>outputs.push(response);
const uuid=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
async function call(kind,options={}){const action={token:config.token,kind,commit:true,operation_id:uuid(1),...options};await client.handleAPICall({id:'fixture',key:'key:channels:fetch_feed_comment_list',body:{object_id:config.video_id,nonce_id:'fixture-nonce',next_marker:'__comment_action__:'+encodeURIComponent(JSON.stringify(action))}});return outputs.pop()}
(async()=>{
 assert.equal((await call('preview')).data.dry_run,true);assert.equal(writes.length,0);
 assert.equal((await call('post',{token:'bad'})).errCode,1029);assert.equal(writes.length,0);
 assert.equal((await call('post',{commit:false})).errCode,1029);assert.equal(writes.length,0);
 assert.equal((await call('delete_post',{comment_id:'someone-else'})).errCode,1029);assert.equal(writes.length,0);
 const post=await call('post');assert.equal(post.data.commentId,'comment-1');assert.equal(writes.length,1);
 await call('post');assert.equal(writes.length,1,'Same operation cannot publish twice');
 assert.equal((await call('post',{operation_id:uuid(2)})).errCode,1029);assert.equal(writes.length,1);
 const reply=await call('reply',{operation_id:uuid(3)});assert.equal(reply.data.commentId,'comment-2');assert.equal(writes[1].replyCommentId,'comment-1');assert.equal(writes[1].rootCommentId,undefined);
 await call('delete_reply',{operation_id:uuid(4),comment_id:'comment-2'});
 await call('delete_post',{operation_id:uuid(5),comment_id:'comment-1'});
 assert.equal(writes[2].optype,1);assert.equal(writes[3].optype,1);assert.equal(bridge.invoke,original);
 await client.handleAPICall({id:'ordinary',key:'key:channels:fetch_feed_comment_list',body:{object_id:config.video_id,nonce_id:'fixture-nonce'}});
 assert.equal(reads.length,1);assert.equal(writes.length,4);
 console.log(JSON.stringify({mock_only:true,passed:true,checks:['preview never publishes','target permit and explicit commit','only test-created comments deletable','no duplicate writes','reply targets returned parent ID','native bridge restored','ordinary reads unchanged']}));
})().catch(error=>{console.error(error.name+': '+error.message);process.exitCode=1});
