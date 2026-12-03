"""Single-use desktop login capabilities, bound to an authenticated tenant/account."""
from __future__ import annotations

import asyncio
from importlib import import_module
import hashlib
import hmac
from pathlib import Path
import secrets
import time
from typing import Literal
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from .browser_extension import origin_for
from .scan_browser import headless_login
from .tenancy import identity

PLATFORMS = ("xhs", "douyin", "kuaishou")
ACTIVE = ("pending", "running", "verifying")


def hashed(value):
    return hashlib.sha256(value.encode()).hexdigest()


class StartInput(BaseModel):
    platform: Literal["xhs", "douyin", "kuaishou"]
    account_id: str = Field(min_length=1, max_length=100)


class ClaimInput(BaseModel):
    ticket: str = Field(min_length=1, max_length=200)


class UploadInput(BaseModel):
    cookies: str = Field(min_length=1, max_length=200000)


class DesktopLogins:
    def __init__(self, registry):
        self.registry, self.attempts, self.tasks = registry, {}, set()

    def public(self, attempt):
        return {k: attempt[k] for k in ("id", "platform", "account_id", "account_name", "tenant_name", "status", "message", "expires_at")}

    def authorized(self, attempt):
        a = attempt["actor"]
        return bool(self.registry.store.principal(a["tenant_id"], a["key_id"], a["role"]))

    def fail(self, attempt, status, message):
        if attempt["status"] not in ACTIVE:
            return
        error_type = getattr(import_module("app." + attempt["platform"] + ".data"), {"xhs": "XhsError", "douyin": "DouyinError", "kuaishou": "KuaishouError"}[attempt["platform"]])
        attempt["module"].save_session(attempt["account_id"], attempt["id"], error=error_type(message, state="needs_login"), preserve_existing=True)
        attempt.update(status=status, message=message)
        attempt.pop("claim_hash", None)
        attempt.pop("upload_hash", None)

    def valid(self, attempt):
        if time.time() >= attempt["expires_at"]:
            self.fail(attempt, "expired", "本机登录已超时，请重新发起")
        elif not self.authorized(attempt):
            self.fail(attempt, "failed", "成员 Key 或租户已停用，未保存新的会话")
        if attempt["status"] not in ACTIVE:
            raise HTTPException(409, attempt["message"])

    def capability(self, value, kind):
        parts = value.split(".", 1)
        attempt = self.attempts.get(parts[0]) if len(parts) == 2 else None
        expected = attempt.get(kind + "_hash", "") if attempt else ""
        if not expected or not hmac.compare_digest(expected, hashed(parts[-1])):
            raise HTTPException(401, "本机登录凭证无效或已使用，请从网页重新发起")
        self.valid(attempt)
        return attempt

    def visible(self, request, login_id):
        actor = identity(request)
        attempt = self.attempts.get(login_id)
        if not attempt or attempt["actor"]["tenant_id"] != actor["tenant_id"]:
            raise HTTPException(404, "本机登录请求不存在")
        if attempt["status"] in ACTIVE:
            try:
                self.valid(attempt)
            except HTTPException:
                pass
        return attempt

    async def start(self, request, body):
        actor = identity(request)
        # Reap expired leases even if the originating tab was closed.
        for attempt in list(self.attempts.values()):
            if attempt["status"] in ACTIVE:
                try:
                    self.valid(attempt)
                except HTTPException:
                    pass
            elif attempt["expires_at"] < time.time() - 300:
                self.attempts.pop(attempt["id"], None)
        app = await self.registry.get_app(actor["tenant_id"])
        module = getattr(app.state, body.platform)
        account, owner = module.lease(body.account_id, 780)
        secret = secrets.token_urlsafe(32)
        attempt = {"id": owner, "platform": body.platform, "account_id": account.id, "account_name": account.name,
                   "tenant_name": actor["tenant_name"], "actor": dict(actor), "module": module,
                   "claim_hash": hashed(secret), "status": "pending", "message": "等待在本机助手中打开浏览器", "expires_at": time.time() + 600}
        self.attempts[owner] = attempt
        self.registry.store.audit(actor, "desktop_login_start", body.platform + ":" + account.id)
        uri = "jiliu-login://connect?" + urlencode({"server": origin_for(request), "ticket": owner + "." + secret})
        return {**self.public(attempt), "launch_url": uri}

    async def verify(self, attempt, state):
        module, platform = attempt["module"], attempt["platform"]
        try:
            async with module.worker.browser_factory(state, headless=headless_login(platform)) as browser:
                result = await asyncio.wait_for(browser.check(), timeout=55)
            self.valid(attempt)
            if not module.save_session(attempt["account_id"], attempt["id"], result=result):
                raise ValueError("stale lease")
            attempt.update(status="succeeded", message="本机登录已完成，服务器已核对身份并加密保存会话")
            self.registry.store.audit(attempt["actor"], "desktop_login_saved", platform + ":" + attempt["account_id"])
        except asyncio.CancelledError:
            self.fail(attempt, "failed", "服务已停止，请重新发起本机登录")
            raise
        except Exception as exc:
            if attempt["status"] not in ACTIVE:
                return
            # A valid import can still meet server-side network verification.
            # New accounts retain the encrypted import as unchecked; existing
            # account credentials are only replaced after a verified identity.
            can_import = self.authorized(attempt) and time.time() < attempt["expires_at"] and getattr(exc, "state", "") not in ("needs_login", "duplicate")
            imported = False
            duplicate = False
            if can_import:
                model = import_module("app." + platform + ".models").Account
                data = import_module("app." + platform + ".data")
                try:
                    with module.factory.begin() as db:
                        account = db.get(model, attempt["account_id"])
                        if account and account.owner == attempt["id"] and account.lease_until > time.time() and not account.secret and not account.user_id:
                            account.secret, account.session_key = module.worker.encode(state), data.session_key(state)
                            account.state, account.error = "unchecked", "本机登录信息已上传，服务器尚需验证；请点击检测"
                            module.worker.release(db, account, attempt["id"])
                            imported = True
                except IntegrityError:
                    imported, duplicate = False, True
            if imported:
                attempt.update(status="uploaded", message="登录信息已加密上传；服务器当前未能验证，账号暂不可采集，请稍后点击检测")
            else:
                state_code = getattr(exc, "state", "")
                message = str(exc) if state_code in ("needs_login", "duplicate", "verification") else "服务器未能验证本次登录，请稍后重试；已有会话已保留"
                if duplicate:
                    message = "该会话已在账号池中，请更新已有账号"
                self.fail(attempt, "failed", message)
        finally:
            attempt.pop("upload_hash", None)

    async def close(self):
        for task in list(self.tasks):
            task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)
        for attempt in self.attempts.values():
            self.fail(attempt, "failed", "服务已停止，请重新发起本机登录")


def install(app, registry):
    manager = DesktopLogins(registry)
    app.state.desktop_logins = manager

    @app.get("/client-helper/download", include_in_schema=False)
    def download():
        path = Path(__file__).resolve().parents[1] / "runtime" / "login-helper" / "JiliuLogin.exe"
        if not path.is_file():
            raise HTTPException(503, "本机助手正在准备，请稍后下载")
        return FileResponse(path, media_type="application/octet-stream", filename="JiliuLogin.exe")

    @app.post("/client-helper/attempts")
    async def start(request: Request, body: StartInput):
        check_origin(request)
        return await manager.start(request, body)

    @app.get("/client-helper/attempts/{login_id}")
    async def status(request: Request, login_id: str):
        return manager.public(manager.visible(request, login_id))

    @app.post("/client-helper/attempts/{login_id}/cancel")
    async def cancel(request: Request, login_id: str):
        check_origin(request)
        attempt = manager.visible(request, login_id)
        manager.fail(attempt, "cancelled", "已取消本机登录，已有会话已保留")
        return manager.public(attempt)

    @app.post("/client-helper/connect")
    async def connect(body: ClaimInput):
        attempt = manager.capability(body.ticket, "claim")
        attempt.pop("claim_hash", None)
        token = secrets.token_urlsafe(32)
        attempt.update(upload_hash=hashed(token), result_hash=hashed(token), status="running", message="本机助手已连接，请在打开的浏览器中完成登录和验证")
        return {**manager.public(attempt), "upload_token": attempt["id"] + "." + token}

    def client_attempt(request):
        return manager.capability(request.headers.get("authorization", "").removeprefix("Bearer "), "upload")

    @app.get("/client-helper/result")
    async def client_status(request: Request):
        token = request.headers.get("authorization", "").removeprefix("Bearer ").split(".", 1)
        attempt = manager.attempts.get(token[0]) if len(token) == 2 else None
        if not attempt or not hmac.compare_digest(attempt.get("result_hash", ""), hashed(token[-1])) or time.time() > attempt["expires_at"] + 300 or not manager.authorized(attempt):
            raise HTTPException(401, "本机登录已结束，请回到网页查看结果")
        if attempt["status"] in ACTIVE:
            try:
                manager.valid(attempt)
            except HTTPException:
                pass
        return manager.public(attempt)

    @app.post("/client-helper/upload")
    async def upload(request: Request, body: UploadInput):
        attempt = client_attempt(request)
        if attempt["status"] != "running":
            raise HTTPException(409, "登录信息已提交，请等待服务器检测")
        data = import_module("app." + attempt["platform"] + ".data")
        try:
            state = data.storage_state(body.cookies)
        except (ValueError, TypeError, OverflowError):
            raise HTTPException(422, "未找到该平台有效的登录 Cookie，请在本机完成登录") from None
        attempt.update(status="verifying", message="登录信息已上传，服务器正在核对账号身份…")
        task = asyncio.create_task(manager.verify(attempt, state))
        manager.tasks.add(task)
        task.add_done_callback(manager.tasks.discard)
        return manager.public(attempt)

    @app.post("/client-helper/abort")
    async def abort(request: Request):
        attempt = client_attempt(request)
        if attempt["status"] == "running":
            manager.fail(attempt, "cancelled", "本机助手已关闭，本次登录已取消；已有会话已保留")
        return manager.public(attempt)

    return manager


def check_origin(request):
    if request.headers.get("x-requested-with") != "channels-console":
        raise HTTPException(403, "缺少工作台请求标识")
    origin = request.headers.get("origin")
    if origin and origin != origin_for(request):
        raise HTTPException(403, "请从当前工作台发起本机登录")
