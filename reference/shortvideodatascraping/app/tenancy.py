"""Key identities and isolated workbench instances. Tenant data never shares a DB/session."""
from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from contextlib import contextmanager
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sqlite3
import time
import uuid
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.datastructures import Headers
from starlette.requests import Request as StarletteRequest

COOKIE = "jiliu_session"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class IdentityStore:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.path = self.directory / "tenants.sqlite3"
        self.fallback_key = self.directory / ".admin.key"
        if not os.getenv("CHANNELS_ADMIN_TOKEN") and os.getenv("CHANNELS_ALLOW_ANONYMOUS") != "1":
            try:
                with self.fallback_key.open("x", encoding="utf-8") as file:
                    file.write("jl_admin_" + secrets.token_urlsafe(32))
            except FileExistsError:
                pass
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS tenants(id TEXT PRIMARY KEY,name TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 1,created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS member_keys(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL REFERENCES tenants(id),name TEXT NOT NULL,token_hash TEXT UNIQUE NOT NULL,hint TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 1,created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,key_id TEXT NOT NULL,role TEXT NOT NULL,admin_hash TEXT NOT NULL DEFAULT '',expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS audit(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,key_id TEXT NOT NULL,action TEXT NOT NULL,target TEXT NOT NULL,created REAL NOT NULL);
            """)
            db.execute("INSERT OR IGNORE INTO tenants VALUES('default','默认工作空间',1,?)", (time.time(),))

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def admin_key(self):
        return os.getenv("CHANNELS_ADMIN_TOKEN") or (self.fallback_key.read_text(encoding="utf-8").strip() if self.fallback_key.exists() else "")

    def principal(self, tenant_id, key_id, role="member"):
        with self.connect() as db:
            tenant = db.execute("SELECT * FROM tenants WHERE id=? AND enabled=1", (tenant_id,)).fetchone()
            if not tenant:
                return None
            if role == "admin":
                return {"tenant_id": tenant_id, "tenant_name": tenant["name"], "key_id": "admin", "member_name": "系统管理员", "role": "admin"}
            member = db.execute("SELECT * FROM member_keys WHERE id=? AND tenant_id=? AND enabled=1", (key_id, tenant_id)).fetchone()
            if member:
                return {"tenant_id": tenant_id, "tenant_name": tenant["name"], "key_id": key_id, "member_name": member["name"], "role": "member"}

    def from_key(self, key):
        admin = self.admin_key()
        if admin and hmac.compare_digest(key.encode(), admin.encode()):
            return self.principal("default", "admin", "admin")
        with self.connect() as db:
            row = db.execute("SELECT tenant_id,id FROM member_keys WHERE token_hash=? AND enabled=1", (digest(key),)).fetchone()
        return self.principal(row["tenant_id"], row["id"]) if row else None

    def authenticate(self, scope):
        headers = Headers(scope=scope)
        authorization = headers.get("authorization", "")
        if authorization:
            return self.from_key(authorization[7:]) if authorization.startswith("Bearer ") else None
        token = StarletteRequest(scope).cookies.get(COOKIE)
        if token:
            with self.connect() as db:
                row = db.execute("SELECT * FROM sessions WHERE token_hash=? AND expires>?", (digest(token), time.time())).fetchone()
            if row and (row["role"] != "admin" or row["admin_hash"] == digest(self.admin_key())):
                return self.principal(row["tenant_id"], row["key_id"], row["role"])
        if not self.admin_key() and os.getenv("CHANNELS_ALLOW_ANONYMOUS") == "1":
            return self.principal("default", "admin", "admin")
        return None

    def issue_key(self, tenant_id, name):
        token, identity = "jl_" + secrets.token_urlsafe(32), str(uuid.uuid4())
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM tenants WHERE id=?", (tenant_id,)).fetchone():
                raise HTTPException(404, "租户不存在")
            db.execute("INSERT INTO member_keys VALUES(?,?,?,?,?,1,?)", (identity, tenant_id, name, digest(token), token[-6:], time.time()))
        return {"id": identity, "name": name, "key": token}

    def audit(self, principal, action, target):
        with self.connect() as db:
            db.execute("INSERT INTO audit VALUES(?,?,?,?,?,?)", (str(uuid.uuid4()), principal["tenant_id"], principal["key_id"], action, target, time.time()))


class TenantRegistry:
    def __init__(self, default_app, directory, builder):
        self.store = IdentityStore(directory)
        self.default_app, self.directory, self.builder = default_app, Path(directory), builder
        self.apps, self.contexts = {}, {}
        self.lock = asyncio.Lock()
        self.attach(default_app)

    def attach(self, app):
        for platform in ("xhs", "douyin", "kuaishou", "bilibili"):
            module = getattr(app.state, platform)
            module.scan_authorized = lambda actor: bool(self.store.principal(actor["tenant_id"], actor["key_id"], actor["role"]))
            module.scan_audit = self.store.audit

    async def get_app(self, tenant_id):
        if tenant_id == "default":
            return self.default_app
        async with self.lock:
            with self.store.connect() as db:
                if not db.execute("SELECT 1 FROM tenants WHERE id=? AND enabled=1", (tenant_id,)).fetchone():
                    raise HTTPException(401, "租户已停用，请联系管理员")
            if tenant_id not in self.apps:
                # IDs originate only from uuid4 in the admin API, never from request paths.
                if str(uuid.UUID(tenant_id)) != tenant_id:
                    raise HTTPException(404, "租户不存在")
                app = self.builder(self.directory / "tenants" / tenant_id)
                self.attach(app)
                context = app.router.lifespan_context(app)
                await context.__aenter__()
                self.apps[tenant_id], self.contexts[tenant_id] = app, context
            return self.apps[tenant_id]

    async def start(self):
        with self.store.connect() as db:
            tenants = db.execute("SELECT id FROM tenants WHERE enabled=1 AND id!='default'").fetchall()
        for tenant in tenants:
            await self.get_app(tenant["id"])

    async def close(self):
        for context in reversed(list(self.contexts.values())):
            await context.__aexit__(None, None, None)
        self.contexts.clear()
        self.apps.clear()

    async def stop(self, tenant_id):
        async with self.lock:
            desktop = getattr(self.default_app.state, "desktop_logins", None)
            if desktop:
                for attempt in desktop.attempts.values():
                    if attempt["actor"]["tenant_id"] == tenant_id:
                        desktop.fail(attempt, "failed", "租户已停用，本机登录已结束，未替换已有会话")
            context = self.contexts.pop(tenant_id, None)
            self.apps.pop(tenant_id, None)
            if context:
                await context.__aexit__(None, None, None)


class TenantMiddleware:
    def __init__(self, app, registry):
        self.app, self.registry = app, registry

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        principal = self.registry.store.authenticate(scope)
        scope["jiliu_identity"] = principal
        path = scope["path"]
        if path in ("/", "/xhs", "/douyin", "/kuaishou", "/bilibili", "/admin") and not principal:
            return await RedirectResponse("/login?next=" + quote(path, safe=""), status_code=302)(scope, receive, send)
        if path.startswith("/api/"):
            if not principal:
                return await JSONResponse({"detail": "请输入有效的登录 Key"}, 401)(scope, receive, send)
            if os.getenv("CHANNELS_ENABLE_SERVER_LOGIN") != "1" and path.endswith("/browser-login") and "/accounts/" in path:
                return await JSONResponse({"detail": "请使用网页扫码登录"}, 409)(scope, receive, send)
            if not path.startswith("/api/admin/") and principal["tenant_id"] != "default":
                try:
                    child = await self.registry.get_app(principal["tenant_id"])
                except HTTPException as exc:
                    return await JSONResponse({"detail": exc.detail}, exc.status_code)(scope, receive, send)
                return await child(scope, receive, send)
        return await self.app(scope, receive, send)


def identity(request, admin=False):
    principal = request.scope.get("jiliu_identity")
    if not principal:
        raise HTTPException(401, "请先用 Key 登录")
    if admin and principal["role"] != "admin":
        raise HTTPException(403, "仅系统管理员可以管理租户和成员 Key")
    return principal


class LoginInput(BaseModel):
    key: str = Field(min_length=1, max_length=512)


class TenantInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    member_name: str = Field(default="管理员", min_length=1, max_length=100)


class MemberInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class EnabledInput(BaseModel):
    enabled: bool


def install(app, registry):
    store = registry.store
    web = Path(__file__).parent / "web" / "tenant"
    failures = defaultdict(deque)

    @app.get("/auth/me")
    def me(request: Request):
        return identity(request)

    @app.post("/auth/login")
    def login(request: Request, body: LoginInput):
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            raise HTTPException(403, "请从当前工作台登录")
        address = request.client.host if request.client else "unknown"
        now = time.time()
        if len(failures) > 10000:
            failures.clear()
        attempts = failures[address]
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            raise HTTPException(429, "尝试过于频繁，请一分钟后重试")
        principal = store.from_key(body.key.strip())
        if not principal:
            attempts.append(now)
            raise HTTPException(401, "Key 无效或已停用，请联系管理员")
        attempts.clear()
        token = secrets.token_urlsafe(32)
        with store.connect() as db:
            db.execute("DELETE FROM sessions WHERE expires<?", (now,))
            db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)", (digest(token), principal["tenant_id"], principal["key_id"], principal["role"], digest(store.admin_key()) if principal["role"] == "admin" else "", now + 43200))
        response = JSONResponse(principal, headers={"Cache-Control": "no-store"})
        response.set_cookie(COOKIE, token, httponly=True, secure=request.url.scheme == "https", samesite="strict", max_age=43200, path="/")
        store.audit(principal, "login", "web")
        return response

    @app.post("/auth/logout")
    def logout(request: Request):
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            raise HTTPException(403, "不允许跨站退出")
        with store.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(request.cookies.get(COOKIE, "")),))
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path="/")
        return response

    @app.get("/login", include_in_schema=False)
    def login_page():
        return FileResponse(web / "login.html", headers={"Cache-Control": "no-cache"})

    @app.get("/admin", include_in_schema=False)
    def admin_page():
        return FileResponse(web / "admin.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/admin/tenants")
    def tenants(request: Request):
        identity(request, admin=True)
        with store.connect() as db:
            return [dict(row) for row in db.execute("SELECT t.*,COUNT(k.id) AS members FROM tenants t LEFT JOIN member_keys k ON k.tenant_id=t.id AND k.enabled=1 GROUP BY t.id ORDER BY t.created")]

    @app.post("/api/admin/tenants", status_code=201)
    async def create_tenant(request: Request, body: TenantInput):
        principal = identity(request, admin=True)
        tenant_id = str(uuid.uuid4())
        with store.connect() as db:
            db.execute("INSERT INTO tenants VALUES(?,?,1,?)", (tenant_id, body.name.strip(), time.time()))
        member = store.issue_key(tenant_id, body.member_name.strip())
        await registry.get_app(tenant_id)
        store.audit(principal, "create_tenant", tenant_id)
        return {"id": tenant_id, "name": body.name.strip(), "member": member}

    @app.patch("/api/admin/tenants/{tenant_id}")
    async def enable_tenant(tenant_id: str, request: Request, body: EnabledInput):
        principal = identity(request, admin=True)
        if tenant_id == "default" and not body.enabled:
            raise HTTPException(409, "默认管理员工作空间不能停用")
        with store.connect() as db:
            if db.execute("UPDATE tenants SET enabled=? WHERE id=?", (body.enabled, tenant_id)).rowcount != 1:
                raise HTTPException(404, "租户不存在")
        store.audit(principal, "enable_tenant" if body.enabled else "disable_tenant", tenant_id)
        if body.enabled:
            await registry.get_app(tenant_id)
        else:
            await registry.stop(tenant_id)
        return {"ok": True}

    @app.get("/api/admin/tenants/{tenant_id}/keys")
    def keys(tenant_id: str, request: Request):
        identity(request, admin=True)
        with store.connect() as db:
            return [dict(row) for row in db.execute("SELECT id,name,hint,enabled,created FROM member_keys WHERE tenant_id=? ORDER BY created", (tenant_id,))]

    @app.post("/api/admin/tenants/{tenant_id}/keys", status_code=201)
    def add_key(tenant_id: str, request: Request, body: MemberInput):
        principal = identity(request, admin=True)
        result = store.issue_key(tenant_id, body.name.strip())
        store.audit(principal, "issue_key", result["id"])
        return result

    @app.delete("/api/admin/keys/{key_id}")
    def revoke_key(key_id: str, request: Request):
        principal = identity(request, admin=True)
        with store.connect() as db:
            if db.execute("UPDATE member_keys SET enabled=0 WHERE id=?", (key_id,)).rowcount != 1:
                raise HTTPException(404, "成员 Key 不存在")
        store.audit(principal, "revoke_key", key_id)
        return {"ok": True}

    @app.get("/api/admin/audit")
    def audit(request: Request):
        identity(request, admin=True)
        with store.connect() as db:
            return [dict(row) for row in db.execute("SELECT a.*, COALESCE(k.name,'系统管理员') AS member_name,t.name AS tenant_name FROM audit a LEFT JOIN member_keys k ON a.key_id=k.id LEFT JOIN tenants t ON a.tenant_id=t.id ORDER BY a.created DESC LIMIT 200")]
