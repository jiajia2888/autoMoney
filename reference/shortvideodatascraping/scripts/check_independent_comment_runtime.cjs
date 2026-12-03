// Local SDK boundary check using saved real envelopes. No network transport or
// native bridge is provided; this does not establish independent server access.
const fs = require('node:fs');
const vm = require('node:vm');
const crypto = require('node:crypto');

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const bytes = fs.readFileSync(input.source);
const sha256 = crypto.createHash('sha256').update(bytes).digest('hex');
if (sha256 !== '258a87f5bf3c83a30745f61ba517f01d6aad3bc2506db07f4ad88ce78f21e44c') throw Error('Official SDK hash changed');
const source = bytes.toString('utf8');
function extract(start, end) {
  const a = source.indexOf(start), b = source.indexOf(end, a);
  if (a < 0 || b < 0) throw Error('Official SDK markers changed');
  return source.slice(a, b);
}
const service = extract('class ExtTransferService{', '__decorateClass([retry()],ExtTransferService.prototype');
const method = extract('async finderComment(t){', 'async finderGetRelatedList(t){');
const mapping = source.match(/\{name:"FinderComment",pc:\{url:"([^"]+)",cmdid:(\d+),security:SecurityCheckType.ALWAYS\}\}/);
if (!mapping || !source.includes('e[e.JSAPI_TRANSFER_FAILED=-70002]') || !source.includes('e[e.ALWAYS=2]')) throw Error('Comment mapping changed');
const camel = value => Array.isArray(value) ? value.map(camel) : value && typeof value === 'object' ? Object.fromEntries(Object.entries(value).map(([k,v])=>[k.replace(/_([a-z])/g, (_,c)=>c.toUpperCase()),camel(v)])) : value;
const canonical = value => JSON.stringify(value, function(k,v) { return v && !Array.isArray(v) && typeof v === 'object' ? Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b))) : v; });

(async () => {
  const cases = [];
  for (const item of input.envelopes) {
    const envelope = item.envelope;
    if (envelope.cgi_cmdid !== 4062 || envelope.h5AuthToken !== '' || envelope.scope !== 'finderLive' || !envelope.is_security_check) throw Error('Unexpected live envelope');
    const context = vm.createContext({payloadJSON:JSON.stringify(camel(JSON.parse(envelope.req_json))), configuration:[{name:'FinderComment', pc:{url:mapping[1],cmdid:Number(mapping[2]),security:2}}]});
    new vm.Script(`
      const payload=JSON.parse(payloadJSON);
      let nativeAccessAttempts=0;
      const window={};
      Object.defineProperty(window,'WeixinJSBridge',{get(){nativeAccessAttempts++;return undefined;}});
      const computed=fn=>({get value(){return fn();}});
      const envSupport={value:{CLIENT_AUTH:true,SEPARATE_API:true}};
      const userAgent={currentEnv:'independent-runtime'};
      const logger$j={error(){},debug(){}};
      const merlin={catch(){},reportPerf(){},createPerfTransaction(){return {report(){}}}};
      const LogicError=Error,RequestError=Error,FinderExtRequestError=Error;
      const LiveStoreLogTag={FRIEND_LIKE:0},PERF_REPORT_SAMPLE_RATE=0;
      const SecurityCheckType={ALWAYS:2,ONCE:1};
      const JstransferErr={JSAPI_UNKNOWN:-70000,JSAPI_LOGIN_FAILED:-70001,JSAPI_TRANSFER_FAILED:-70002,JSAPI_JSONPARSE_FAILED:-70003};
      const isTransferResp=()=>false,stringifyError=()=> 'native bridge unavailable';
      const storage={getSession(){return false;},setSession(){}};
      const dayjs=()=>({format(){return '';}});
      const BASE_URL='',ROUTES=[],getCurrentHref=()=>'',getUrlParam=()=>undefined;
      const hump2Underline=e=>/^[A-Z]/.test(e)?e:e.replace(/([A-Z])/g,'_$1').toLowerCase();
      const jsonToUnderline=e=>e instanceof Array?e.map(jsonToUnderline):e instanceof Object?Object.fromEntries(Object.entries(e).map(([k,v])=>[hump2Underline(k),jsonToUnderline(v)])):e;
      const bindReadyEvent$1=fn=>fn();
      const navigator={userAgent:'independent-runtime'};
      ${service}
      class CommentClient extends ExtTransferService { finderBasereq={}; ${method} }
      globalThis.run=async()=>{
        const client=new CommentClient(configuration);
        const computed=client.computeParams({name:'FinderComment',data:payload});
        const response=await client.finderComment(payload);
        return {computed,response,nativeAccessAttempts};
      };
    `).runInContext(context, {timeout:2000});
    const result = await context.run();
    const businessMatches = canonical(JSON.parse(result.computed.req_json)) === canonical(JSON.parse(envelope.req_json));
    cases.push({operation:item.operation,business_envelope_reproduced:businessMatches,command_id:result.computed.cgi_cmdid,security_check:result.computed.is_security_check,native_bridge_present:false,native_access_attempts:result.nativeAccessAttempts,sdk_error_code:result.response.errCode,sdk_error_name:result.response.errMsg});
    if (!businessMatches || result.response.errCode !== -70002 || result.nativeAccessAttempts !== 1) throw Error('Unexpected SDK boundary result');
  }
  console.log(JSON.stringify({evidence:'Local SDK boundary check with real saved business parameters; no native implementation, no network requests or server authentication test',source_sha256:sha256,server_request_sent:false,native_transport_implemented:false,clientless_verified:false,cases},null,2));
})().catch(()=>{console.error('Independent runtime check failed; inspect locally without logging live payloads');process.exitCode=1;});
