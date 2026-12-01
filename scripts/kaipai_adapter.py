"""Kaipai (Meitu action_api_sdk) adapter for the local 台词工作台.

Supports read-only SDK/credential checks, task catalog fetching (zero quota cost),
subtitled video generation via SkillClient.run_task, and status polling.
Never fabricates success when action_api_sdk or MT_AK/MT_SK is missing.
"""
import argparse
import inspect
import json
import os
import sys
import urllib.request
from pathlib import Path


def _emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False))
    sys.exit(code)


def _import_sdk():
    try:
        import action_api_sdk  # type: ignore
        from action_api_sdk import SkillClient  # type: ignore
        return action_api_sdk, SkillClient, None
    except Exception as exc:
        return None, None, str(exc)


def _load_creds(creds_file: str):
    ak = os.environ.get("MT_AK", "").strip()
    sk = os.environ.get("MT_SK", "").strip()
    if creds_file and Path(creds_file).is_file():
        try:
            data = json.loads(Path(creds_file).read_text(encoding="utf-8"))
            if not ak:
                ak = str(data.get("ak", "") or "").strip()
            if not sk:
                sk = str(data.get("sk", "") or "").strip()
        except Exception:
            pass
    return ak, sk


def _make_client(SkillClient, ak: str, sk: str):
    sig = inspect.signature(SkillClient)
    kwargs = {}
    for name in sig.parameters:
        if name in ("ak", "access_key", "mt_ak"):
            kwargs[name] = ak
        elif name in ("sk", "secret_key", "mt_sk"):
            kwargs[name] = sk
    if kwargs:
        return SkillClient(**kwargs)
    return SkillClient(ak, sk)


def _to_jsonable(obj):
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_to_jsonable(v) for v in obj]
    if hasattr(obj, "model_dump"):
        return _to_jsonable(obj.model_dump())
    if hasattr(obj, "dict"):
        return _to_jsonable(obj.dict())
    if hasattr(obj, "__dict__"):
        return _to_jsonable({k: v for k, v in vars(obj).items() if not k.startswith("_")})
    return str(obj)


def cmd_check(args):
    _, SkillClient, err = _import_sdk()
    ak, sk = _load_creds(args.creds_file)
    _emit({
        "ok": SkillClient is not None and bool(ak and sk),
        "sdk_installed": SkillClient is not None,
        "sdk_error": err or "",
        "ak_configured": bool(ak and sk),
    }, 0)


def _inline_options(client, item):
    """Attach the server's real option list to each `parameter.*` field that has an
    options_source (read-only SDK call, documented as never consuming quota)."""
    schema = item.get("params_schema")
    if not isinstance(schema, dict) or not hasattr(client, "get_params_field_options"):
        return
    props = ((schema.get("properties") or {}).get("parameter") or {}).get("properties") or {}
    for key, spec in props.items():
        if not isinstance(spec, dict) or spec.get("options_source") is None:
            continue
        try:
            res = _to_jsonable(client.get_params_field_options(item["material_id"], "/parameter/" + key))
            opts = []
            for o in (res or {}).get("items") or []:
                if isinstance(o, dict) and "value" in o:
                    pv = o.get("preview")
                    opts.append({
                        "value": o["value"],
                        "label": o.get("label") or str(o["value"]),
                        "preview": pv.get("url", "") if isinstance(pv, dict) else (pv or ""),
                    })
            spec["options"] = opts
        except Exception as exc:  # keep the task, surface why its choices are missing
            spec["options_error"] = f"获取选项失败: {exc}"[:300]


def cmd_catalog(args):
    _, SkillClient, err = _import_sdk()
    if SkillClient is None:
        _emit({
            "ok": False,
            "sdk_installed": False,
            "error": f"本机 Python 环境尚未安装开拍官方 SDK (action_api_sdk): {err}",
        }, 1)
    ak, sk = _load_creds(args.creds_file)
    if not ak or not sk:
        _emit({
            "ok": False,
            "sdk_installed": True,
            "error": "尚未配置开拍 MT_AK / MT_SK，请先在「台词工作台」填写凭据",
        }, 1)

    os.environ["MT_AK"] = ak
    os.environ["MT_SK"] = sk
    try:
        client = _make_client(SkillClient, ak, sk)
        raw = client.get_task_catalog()
        data = _to_jsonable(raw)
        tasks = []
        items = data.get("tasks") if isinstance(data, dict) else data
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            items = None
            for entry in data["entries"]:
                if isinstance(entry, dict) and entry.get("material_id"):
                    item = dict(entry)
                    item["task_name"] = entry["material_id"]
                    _inline_options(client, item)
                    tasks.append(item)
        if isinstance(items, dict):
            for k, v in items.items():
                if isinstance(v, dict):
                    item = dict(v)
                    item.setdefault("task_name", k)
                    tasks.append(item)
        elif isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    tasks.append(item)
        _emit({
            "ok": True,
            "sdk_installed": True,
            "tasks": tasks,
            "raw": data,
        }, 0)
    except Exception as exc:
        _emit({
            "ok": False,
            "sdk_installed": True,
            "error": f"拉取开拍任务目录失败: {exc}",
        }, 1)


def _extract_result_url(res):
    data = _to_jsonable(res)
    if isinstance(data, dict):
        for key in ("primary_result_url", "result_url", "video_url", "url"):
            val = data.get(key)
            if isinstance(val, str) and val.startswith("http"):
                return val, data
        for key in ("output_urls", "result_urls", "urls"):
            vals = data.get(key)
            if isinstance(vals, list):
                for u in vals:
                    if isinstance(u, str) and u.startswith("http"):
                        return u, data
        for sub_key in ("data", "result", "output"):
            sub = data.get(sub_key)
            if isinstance(sub, dict):
                url, _ = _extract_result_url(sub)
                if url:
                    return url, data
    # v2 returns raw algorithm structures: fall back to the first video URL anywhere.
    def walk(v):
        if isinstance(v, str):
            low = v.split("?")[0].lower()
            return v if v.startswith("http") and low.endswith((".mp4", ".mov", ".m4v")) else ""
        if isinstance(v, dict):
            v = list(v.values())
        if isinstance(v, list):
            for x in v:
                u = walk(x)
                if u:
                    return u
        return ""
    return walk(data), data


def cmd_run(args):
    _, SkillClient, err = _import_sdk()
    if SkillClient is None:
        _emit({"ok": False, "error": f"未安装 action_api_sdk: {err}"}, 1)
    ak, sk = _load_creds(args.creds_file)
    if not ak or not sk:
        _emit({"ok": False, "error": "尚未配置开拍 MT_AK / MT_SK"}, 1)
    if not Path(args.video).is_file():
        _emit({"ok": False, "error": f"输入视频不存在: {args.video}"}, 1)

    os.environ["MT_AK"] = ak
    os.environ["MT_SK"] = sk
    params = {}
    if args.params_json:
        params = json.loads(args.params_json)

    submitted_task_id = ""
    try:
        client = _make_client(SkillClient, ak, sk)
        sig = inspect.signature(client.run_task)
        kwargs = {"task_name": args.task_name}
        if "params" in sig.parameters:
            kwargs["params"] = params
        if "video_path" in sig.parameters:
            kwargs["video_path"] = args.video
        elif "media_path" in sig.parameters:
            kwargs["media_path"] = args.video
        else:
            kwargs["image_path"] = args.video

        if "on_async_submitted" in sig.parameters:
            def _on_sub(tid):
                nonlocal submitted_task_id
                submitted_task_id = str(tid or "")
            kwargs["on_async_submitted"] = _on_sub

        res = client.run_task(**kwargs)
        result_url, raw = _extract_result_url(res)
        if not submitted_task_id and isinstance(raw, dict):
            submitted_task_id = str(raw.get("task_id") or "")

        if not result_url:
            detail = ""
            if isinstance(raw, dict):
                detail = str(raw.get("error") or raw.get("message") or raw.get("msg") or raw.get("status") or "").strip()
            _emit({
                "ok": False,
                "task_id": submitted_task_id,
                "raw": raw,
                "error": f"开拍任务未返回有效成片下载 URL{('（' + detail + '）') if detail else ''}",
            }, 1)

        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = out_path.with_suffix(".tmp.mp4")
        urllib.request.urlretrieve(result_url, str(tmp_path))
        tmp_path.replace(out_path)
        _emit({
            "ok": True,
            "task_id": submitted_task_id,
            "result_url": result_url,
            "output": str(out_path),
            "raw": raw,
        }, 0)
    except Exception as exc:
        _emit({
            "ok": False,
            "task_id": submitted_task_id,
            "error": f"开拍任务执行失败: {exc}",
        }, 1)


def main():
    parser = argparse.ArgumentParser(description="Kaipai action_api_sdk adapter")
    parser.add_argument("--creds-file", default="", help="Path to local credentials JSON")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check")
    p_check.set_defaults(func=cmd_check)

    p_cat = sub.add_parser("catalog")
    p_cat.set_defaults(func=cmd_catalog)

    p_run = sub.add_parser("run")
    p_run.add_argument("--task-name", required=True)
    p_run.add_argument("--video", required=True)
    p_run.add_argument("--params-json", default="{}")
    p_run.add_argument("--output", required=True)
    p_run.set_defaults(func=cmd_run)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
