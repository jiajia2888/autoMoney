"""Windows desktop login helper. Only the isolated, user-opened session is uploaded."""
from __future__ import annotations

import asyncio
from importlib import import_module
import json
import os
from pathlib import Path
import queue
import shutil
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx

VERSION = "1.0.0"
NAMES = {"xhs": "小红书", "douyin": "抖音", "kuaishou": "快手"}


def server_address(value):
    p = urlsplit(value.strip())
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ("", "/"):
        raise ValueError("请输入完整工作台地址，例如 http://服务器地址:端口")
    _ = p.port
    return value.strip().rstrip("/")


def launch_arguments(value):
    p = urlsplit(value)
    q = parse_qs(p.query, strict_parsing=True)
    if p.scheme != "jiliu-login" or p.netloc != "connect" or p.path or p.fragment or set(q) != {"server", "ticket"} or any(len(v) != 1 for v in q.values()):
        raise ValueError("唤起参数无效，请从工作台重新点击本机辅助登录")
    server = server_address(q["server"][0])
    ticket = q["ticket"][0]
    if len(ticket) > 200 or len(ticket.split(".")) != 2:
        raise ValueError("登录请求无效")
    return server, ticket


def install_protocol():
    if os.name != "nt" or not getattr(sys, "frozen", False):
        raise ValueError("请使用下载的 Windows EXE 启用网页唤起")
    import winreg
    directory = Path(os.environ["LOCALAPPDATA"]) / "Jiliu" / "LoginHelper"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "JiliuLogin.exe"
    if Path(sys.executable).resolve() != target.resolve():
        shutil.copy2(sys.executable, target)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\jiliu-login") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:Jiliu Desktop Login")
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\jiliu-login\shell\open\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, '"' + str(target) + '" "%1"')
    return target


def browser_executable():
    roots = [os.getenv("PROGRAMFILES", ""), os.getenv("PROGRAMFILES(X86)", ""), os.getenv("LOCALAPPDATA", "")]
    for relative in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
        for root in roots:
            path = Path(root) / relative
            if root and path.is_file():
                return str(path)
    raise ValueError("未找到 Microsoft Edge 或 Google Chrome，请先安装其中一个浏览器")


def response_data(response):
    try:
        data = response.json()
    except ValueError:
        raise ValueError("工作台未返回有效响应，请检查服务器地址") from None
    if not response.is_success:
        message = data.get("detail")
        raise ValueError(message if isinstance(message, str) else "请求未完成，请回到网页重新发起")
    return data


async def login_session(server, ticket, emit, stop, browser_factory=None):
    # No persistent user profile, no profile scraping, no credential files.
    async with httpx.AsyncClient(base_url=server, timeout=25, follow_redirects=False, trust_env=False) as client:
        attempt = response_data(await client.post("/client-helper/connect", json={"ticket": ticket}))
        platform = attempt["platform"]
        if platform not in NAMES:
            raise ValueError("该平台请使用网页扫码登录")
        emit("target", attempt["tenant_name"] + " · " + attempt["account_name"] + " · " + NAMES[platform])
        headers = {"Authorization": "Bearer " + attempt["upload_token"]}
        submitted = False
        try:
            if browser_factory is None:
                os.environ[platform.upper() + "_BROWSER_EXECUTABLE"] = browser_executable()
                browser_factory = import_module("app." + platform + ".browser").Browser
            async with browser_factory(headless=False) as browser:
                await browser.open_login()
                emit("waiting", "在打开的浏览器中扫码登录。遇到安全验证，请直接在浏览器中完成。")
                last_check = 0
                while time.time() < attempt["expires_at"]:
                    if stop.is_set() or not browser.login_alive():
                        raise ValueError("本次本机登录已关闭，请回到网页取消或重新发起")
                    if time.monotonic() - last_check > 5:
                        status = response_data(await client.get("/client-helper/result", headers=headers))
                        if status["status"] not in ("running", "pending"):
                            raise ValueError(status["message"])
                        last_check = time.monotonic()
                    try:
                        # A visitor can have cookies while current-user is still empty.
                        await browser.identity()
                    except ValueError:
                        await asyncio.sleep(1)
                        continue
                    except Exception as exc:
                        if getattr(exc, "state", "") not in ("needs_login", "verification"):
                            raise ValueError("无法读取平台登录状态，请关闭助手后重新发起") from None
                        await asyncio.sleep(1)
                        continue
                    state = await browser.context.storage_state()
                    emit("uploading", "本机登录已确认，正在上传并等待服务器核对…")
                    response_data(await client.post("/client-helper/upload", headers=headers, json={"cookies": json.dumps(state, ensure_ascii=False)}))
                    submitted = True
                    break
                else:
                    raise ValueError("本次登录已超时，请回到网页重新发起")
        finally:
            if not submitted:
                try:
                    await client.post("/client-helper/abort", headers=headers)
                except Exception:
                    pass
        # Close the isolated browser as soon as its session was submitted.
        while time.time() < attempt["expires_at"] + 60:
            if stop.is_set():
                return
            result = response_data(await client.get("/client-helper/result", headers=headers))
            if result["status"] not in ("pending", "running", "verifying"):
                emit("done" if result["status"] == "succeeded" else "warning", result["message"])
                return
            await asyncio.sleep(2)
        raise ValueError("服务器仍在检测，请回到工作台查看账号状态")


def main():
    if "--version" in sys.argv:
        print(VERSION)
        return
    if "--self-test" in sys.argv:
        # Exercise packaged dynamic imports and the bundled Playwright driver.
        for p in NAMES:
            import_module("app." + p + ".browser")
        import tkinter
        root = tkinter.Tk(); root.withdraw(); root.update(); root.destroy()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=browser_executable())
            page = browser.new_page(); page.set_content("<title>Jiliu packaged helper</title>")
            assert page.title() == "Jiliu packaged helper"
            browser.close()
        if "--self-test-output" in sys.argv:
            Path(sys.argv[sys.argv.index("--self-test-output") + 1]).write_text(json.dumps({"version": VERSION, "imports": True, "browser": True, "gui": True}), encoding="utf-8")
        return
    import tkinter as tk
    from tkinter import ttk
    events, stop = queue.Queue(), threading.Event()
    root = tk.Tk(); root.title("集流 · 本机登录助手"); root.geometry("620x440"); root.minsize(570, 400)
    root.configure(bg="#f4f7f1")
    style = ttk.Style(root); style.theme_use("clam")
    style.configure("TFrame", background="#f4f7f1"); style.configure("TLabel", background="#f4f7f1", foreground="#173a35", font=("Microsoft YaHei UI", 10))
    style.configure("Title.TLabel", font=("Microsoft YaHei UI", 20, "bold")); style.configure("TButton", padding=(18, 10), font=("Microsoft YaHei UI", 10))
    frame = ttk.Frame(root, padding=32); frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="JILIU · LOCAL LOGIN", foreground="#608579").pack(anchor="w")
    title = ttk.Label(frame, text="连接你的本机浏览器", style="Title.TLabel"); title.pack(anchor="w", pady=(18, 14))
    message = tk.StringVar(value="首次使用，启用网页唤起。之后可从账号池直接打开本机助手。")
    ttk.Label(frame, textvariable=message, wraplength=535, justify="left").pack(anchor="w", pady=(0, 16))
    content = ttk.Frame(frame); content.pack(fill="both", expand=True)
    footer = ttk.Frame(frame); footer.pack(fill="x", pady=(18, 0))
    target = tk.StringVar(); ttk.Label(content, textvariable=target, wraplength=530).pack(anchor="w", pady=8)
    args = next((a for a in sys.argv[1:] if a.startswith("jiliu-login:")), "")

    def begin(server, ticket):
        for w in footer.winfo_children(): w.destroy()
        title.configure(text="正在连接本机浏览器")
        message.set("请稍候，助手正在连接指定工作台。")
        ttk.Button(footer, text="关闭助手", command=root.destroy).pack(side="right")
        def run():
            try: asyncio.run(login_session(server, ticket, lambda k,v: events.put((k,v)), stop))
            except Exception as exc:
                # Never show exception URLs, request bodies or browser call logs.
                text = str(exc) if isinstance(exc, ValueError) else "连接失败，请检查工作台地址和网络后重新发起"
                events.put(("warning", text))
        threading.Thread(target=run).start()

    def uri_start():
        try:
            server, ticket = launch_arguments(args)
        except ValueError as exc:
            message.set(str(exc)); return
        title.configure(text="在这台电脑完成平台登录")
        message.set("助手将打开独立浏览器供你登录和验证，并将此会话上传到下方工作台。")
        target.set("工作台：" + server)
        ttk.Button(footer, text="打开浏览器，开始登录", command=lambda: begin(server,ticket)).pack(side="right")

    def manual():
        for w in content.winfo_children(): w.destroy()
        for w in footer.winfo_children(): w.destroy()
        title.configure(text="连接工作台")
        message.set("填写工作台地址和你的成员 Key。Key 仅用于本次连接，不会保存到电脑。")
        server_var, key_var = tk.StringVar(), tk.StringVar()
        ttk.Label(content,text="工作台地址").pack(anchor="w"); ttk.Entry(content,textvariable=server_var).pack(fill="x",pady=(3,10))
        ttk.Label(content,text="成员 Key").pack(anchor="w"); ttk.Entry(content,textvariable=key_var,show="●").pack(fill="x",pady=3)
        def connect():
            try:
                server = server_address(server_var.get())
                key = key_var.get().strip()
                with httpx.Client(base_url=server,headers={"Authorization":"Bearer "+key},timeout=15,follow_redirects=False,trust_env=False) as c:
                    who = response_data(c.get("/auth/me"))
                key_var.set("")
                for w in content.winfo_children(): w.destroy()
                for w in footer.winfo_children(): w.destroy()
                title.configure(text="选择要连接的账号")
                message.set(who["tenant_name"] + " · " + who["member_name"])
                choice=ttk.Combobox(content,values=list(NAMES.values()),state="readonly");choice.current(0);choice.pack(fill="x",pady=8)
                account_choice=ttk.Combobox(content,state="readonly");account_choice.pack(fill="x",pady=8)
                accounts=[]
                def load(*_):
                    nonlocal accounts
                    try:
                        p=list(NAMES)[choice.current()]
                        with httpx.Client(base_url=server,headers={"Authorization":"Bearer "+key},timeout=15,follow_redirects=False,trust_env=False) as c:
                            accounts=response_data(c.get('/api/'+p+'/accounts'))
                        account_choice['values']=[a['name'] for a in accounts]
                        if accounts:account_choice.current(0)
                        else:account_choice.set('请先在网页账号池添加账号')
                    except Exception:message.set('读取账号池失败，请检查网络后重试')
                choice.bind('<<ComboboxSelected>>',load);load()
                def launch():
                    try:
                        index=account_choice.current()
                        if index<0:raise ValueError('请先在网页账号池添加并选择账号')
                        p=list(NAMES)[choice.current()]
                        with httpx.Client(base_url=server,headers={"Authorization":"Bearer "+key,'X-Requested-With':'channels-console'},timeout=15,follow_redirects=False,trust_env=False) as c:
                            attempt=response_data(c.post('/client-helper/attempts',json={'platform':p,'account_id':accounts[index]['id']}))
                        _,ticket=launch_arguments(attempt['launch_url'])
                        begin(server,ticket)
                    except Exception as exc:message.set(str(exc) if isinstance(exc,ValueError) else '连接失败，请检查网络后重试')
                ttk.Button(footer,text='打开本机浏览器',command=launch).pack(side='right')
            except Exception as exc:message.set(str(exc) if isinstance(exc,ValueError) else '连接失败，请检查工作台地址、Key 和网络')
        ttk.Button(footer,text="下一步",command=connect).pack(side="right")

    if args:
        uri_start()
    else:
        def enable():
            try:
                install_protocol()
                title.configure(text="已准备好，从网页发起登录")
                message.set("回到工作台的账号池，点击“本机辅助登录”，允许浏览器打开集流助手即可。")
                for w in footer.winfo_children(): w.destroy()
                ttk.Button(footer,text="手动连接工作台",command=manual).pack(side="left")
                ttk.Button(footer,text="完成",command=root.destroy).pack(side="right")
            except Exception as exc:message.set(str(exc) if isinstance(exc,ValueError) else "启用失败，请尝试下方手动连接")
        ttk.Button(footer,text="手动连接",command=manual).pack(side="left")
        ttk.Button(footer,text="启用网页唤起",command=enable).pack(side="right")
    def pump():
        while not events.empty():
            kind,text=events.get_nowait()
            if kind=='target':target.set(text)
            else:
                message.set(text)
                title.configure(text={'waiting':'请在浏览器中完成登录','uploading':'正在上传登录会话','done':'账号已连接工作台','warning':'请查看登录结果'}.get(kind,'正在连接'))
        root.after(100,pump)
    root.after(100,pump)
    def close():stop.set();root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    root.mainloop();stop.set()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if '--self-test-output' in sys.argv:
            Path(sys.argv[sys.argv.index('--self-test-output')+1]).write_text(json.dumps({'error':type(exc).__name__}),encoding='utf-8')
            sys.exit(1)
        raise
