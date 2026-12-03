"""Use the logged-in website's IM SDK; never reimplement its signing or codecs.

Adapter for xhs_pc_web index.22e3e207 (observed 2026-11-10). Module IDs
are version specific: missing methods or an identity mismatch fail closed.
"""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit

from .data import SITE, XhsError

SEND_PATH = "/api/im/web/short_link/send_message"
BOOT = """() => {
  if (window.__xhsWorkbenchIM) return true;
  try {
    const chunk = window.webpackChunkxhs_pc_web;
    if (!Array.isArray(chunk)) return false;
    let req; chunk.push([['workbench-im-'+crypto.randomUUID()], {}, r=>req=r]);
    const client=req(65289).V.getInstance(), Model=req(50033).M, store=req(57727).i();
    if (!client.sdk || !client.currentUserId || !Model.createOutgoing || !store.sendMsgInner ||
        !client.sdk.getChatList || !client.sdk.getChatMessageHistory || !client.sdk.getChatInfoV3) return false;
    window.__xhsWorkbenchIM={client,Model,store}; return true;
  } catch { return false; }
}"""
READ = """async ({op,peer,page}) => {
  const {client}=window.__xhsWorkbenchIM, sdk=client.sdk;
  if(op==='list') return await sdk.getChatList({limit:100,complete:true,page});
  if(op==='info') return await sdk.getChatInfoV3({chatUserIds:peer});
  if(op==='history') return await sdk.getChatMessageHistory({chatUserId:peer,limit:50,lastId:0,startId:0});
  throw Error('Unsupported read operation');
}"""
SEND = """async job => {
  const {client,Model,store}=window.__xhsWorkbenchIM;
  if(client.currentUserId!==job.user_id) throw Error('IM identity changed');
  const bean=JSON.stringify({content:job.content,contentType:1,nickname:job.nickname,
    notFrontChain:false,notUnreadCount:false,frontChain:''});
  const model=Model.createOutgoing({myUid:job.user_id,identity:job.peer_id,isGroupChat:false,
    content:bean,type:1,msgUUID:job.id});
  const params={sender:job.user_id,receiver:job.peer_id,content:bean,contentType:1,
    nickname:job.nickname,groupChat:false,command:null,refId:'',triggerSource:1};
  if(model.senderId!==job.user_id || model.receiverId!==job.peer_id || model.chatId!==job.peer_id ||
      model.isGroupChat || JSON.parse(model.content).content!==job.content) throw Error('Invalid outgoing model');
  let calls=0,raw=null,ack=null;
  const sdk=client.sdk,original=sdk.sendMessage,available=client.isLonglinkAvailable;
  // Choose the website's HTTP fallback explicitly, avoiding its automatic WS retry.
  client.isLonglinkAvailable=async()=>false;
  sdk.sendMessage=async function(...args) {
    if(++calls!==1) throw Error('Repeated send blocked');
    raw=await original.apply(this,args);
    if(raw?.data?.chatAck) {
      const codec=client.dispatcher?.chatRrmp?.ChatACK;
      if(codec) {
        const bytes=Uint8Array.from(raw.data.chatAck,c=>c.charCodeAt(0)&255);
        ack=codec.toObject(codec.decode(bytes));
      }
    }
    return raw;
  };
  try {
    const result=await store.sendMsgInner(model,params);
    return {success:result?.success===true,code:ack?.code??raw?.code,
      msg:ack?.msg??raw?.msg??'',message_id:ack?.messageid||raw?.data?.messageId||'',
      ack_ok:ack?ack.msg==='ok'&&ack.mid===job.id:raw?.code===0&&raw?.success!==false,
      rejected:ack?ack.msg!=='ok':raw?.code!==undefined&&raw.code!==0};
  } finally { sdk.sendMessage=original; client.isLonglinkAvailable=available; }
}"""


def platform_message(value):
    """Only retain short business messages, never URLs or credential-like values."""
    text = re.sub(r"https?://\S+", "[链接省略]", str(value or ""))
    text = re.sub(r"(?i)(cookie|token|authorization|web_session)\s*[:=]\s*\S+", r"\1=[省略]", text)
    return text[:300]


class IMBrowser:
    def __init__(self, browser, user_id):
        self.browser, self.user_id = browser, user_id
        self.armed = self.seen = self.allowed = False
        self.dry_run = True
        self.before_submit = None
        self.request_seen = asyncio.Event()
        self.route_error = None

    async def guard_request(self, route):
        req, url = route.request, urlsplit(route.request.url)
        if req.method in ("GET", "HEAD", "OPTIONS"):
            return await route.fallback()
        if url.hostname == "edith.xiaohongshu.com" and url.path == SEND_PATH and req.method == "POST" and self.armed and not self.seen:
            self.seen = True
            try:
                payload = req.post_data_json
                if not isinstance(payload, dict) or set(payload) != {"message"} or not isinstance(payload["message"], str) or not payload["message"]:
                    raise XhsError("私信请求格式已变化，已阻止发送")
                if self.dry_run:
                    return await route.abort()
                self.before_submit()
                self.allowed = True
                return await route.continue_()
            except Exception as exc:
                self.route_error = exc
                await route.abort()
            finally:
                self.request_seen.set()
            return
        await route.abort()

    async def open(self):
        # Keep this guard until browser close: late SDK retries must remain blocked.
        await self.browser.page.route("**/*", self.guard_request)
        await self.browser.context.route_web_socket("**/*", lambda socket: socket.close())
        await self.browser.goto(SITE + "/chat")
        await self.browser.guard(require_login=True)
        if (await self.browser.identity())["user_id"] != self.user_id:
            raise XhsError("登录身份与所选私信账号不同，请重新登录", state="needs_login")
        try:
            await self.browser.page.wait_for_function(BOOT, timeout=20000)
        except Exception as exc:
            raise XhsError("网页版私信组件未就绪或版本已变化，请检查登录后重试") from exc
        actual = await self.browser.page.evaluate("() => window.__xhsWorkbenchIM.client.currentUserId")
        if actual != self.user_id:
            raise XhsError("私信组件登录身份不一致，已停止操作", state="needs_login")

    async def read(self, op, peer="", page=0):
        result = await self.browser.page.evaluate(READ, {"op": op, "peer": peer, "page": page})
        if not isinstance(result, dict) or result.get("code") != 0 or result.get("success") is False:
            raise XhsError("读取私信失败：" + platform_message((result or {}).get("msg", "未收到有效回执")))
        return result.get("data")

    async def recipient(self, peer, *, sending=False):
        data = await self.read("info", peer)
        info = data.get(peer) if isinstance(data, dict) else None
        if not isinstance(info, dict) or str(info.get("id", "")) != peer:
            raise XhsError("未找到指定私信用户，请核对主页链接或用户 ID")
        if sending and (info.get("isBlock") or info.get("isAbnormal")):
            raise XhsError("当前无法向该用户发送私信，请在小红书检查对方状态或私信限制")
        return {"peer_id": peer, "nickname": str(info.get("nickname") or peer), "avatar": str(info.get("avatar") or "")}

    async def sync(self, peer=""):
        if peer:
            info = await self.recipient(peer)
            messages = await self.read("history", peer)
            if not isinstance(messages, list):
                raise XhsError("私信历史返回格式已变化，未覆盖本地记录")
            return {"conversations": [info], "messages": messages, "complete": len(messages) < 50,
                "scope": "history", "reason": "本次读取最近 50 条；已同步记录会持续保留"}
        chats, complete = [], False
        for page in range(5):
            data = await self.read("list", page=page)
            if not isinstance(data, dict) or not isinstance(data.get("chats"), list):
                raise XhsError("会话列表返回格式已变化，未覆盖本地记录")
            batch = data["chats"]
            chats.extend(batch)
            total = data.get("total")
            if not batch or (isinstance(total, (int, float)) and len(chats) >= total):
                complete = True
                break
        return {"conversations": chats, "messages": [], "complete": complete,
            "scope": "conversations", "reason": "已读取会话列表" if complete else "本次最多读取 500 个会话，可继续同步"}

    async def send(self, job, before_submit, *, dry_run=False):
        info = await self.recipient(job["peer_id"], sending=True)
        self.dry_run, self.before_submit, self.armed = dry_run, before_submit, True
        result = await self.browser.page.evaluate(SEND, job)
        self.armed = False
        if self.route_error:
            raise self.route_error
        if not self.seen:
            raise XhsError("私信组件未生成发送请求，未提交消息")
        if dry_run:
            return {"blocked": True, "peer_id": job["peer_id"], "nickname": info["nickname"], "request_path": SEND_PATH}
        if result.get("rejected"):
            error = XhsError(f"小红书拒绝私信（{result.get('code')}）：{platform_message(result.get('msg'))}")
            error.rejected = True
            raise error
        if not result.get("success") or not result.get("ack_ok") or not result.get("message_id"):
            raise XhsError("未收到包含消息 ID 的成功回执，请到小红书核实")
        return {"message_id": str(result["message_id"]), "peer_id": job["peer_id"], "nickname": info["nickname"]}
