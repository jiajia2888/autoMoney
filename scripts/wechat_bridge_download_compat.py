"""Read-only compatibility check: bridge search IDs vs existing share/download path.

Does not save signed media URLs, tokens, cookies, or raw bridge payloads.
Writes only whitelist fields to .local/wx-bridge/download-compat-report.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = ROOT / ".local" / "wx-bridge" / "download-compat-report.json"


class CompatError(Exception):
    pass


def unwrap(value):
    for _ in range(7):
        if not isinstance(value, dict):
            raise CompatError("response is not an object")
        if value.get("success") is False:
            raise CompatError("bridge returned failure")
        for key in ("code", "errCode", "errcode"):
            if key in value and value[key] is not None and str(value[key]) not in ("0",):
                # Keep searching nested data for some bridge envelopes.
                break
        if isinstance(value.get("data"), dict):
            value = value["data"]
        else:
            return value
    raise CompatError("response nesting too deep")


def identity(raw, field):
    value = raw.get(field)
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value):
        raise CompatError(f"missing {field}")
    return str(value)


def media_summary(detail):
    desc = detail.get("objectDesc") if isinstance(detail.get("objectDesc"), dict) else {}
    media = desc.get("media") if isinstance(desc.get("media"), list) else []
    specs = []
    has_url = False
    has_decode_key = False
    for item in media:
        if not isinstance(item, dict):
            continue
        if item.get("url") or item.get("fullUrl"):
            has_url = True
        if item.get("decodeKey") not in (None, "", 0, "0"):
            has_decode_key = True
        for spec in item.get("spec") or []:
            if isinstance(spec, dict):
                specs.append(str(spec.get("fileFormat") or spec.get("fileType") or "unknown"))
    return {
        "media_item_count": len(media),
        "has_signed_media_url": has_url,
        "has_decode_key": has_decode_key,
        "spec_formats": specs[:8],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", default="http://127.0.0.1:2026")
    parser.add_argument("--app", default="http://127.0.0.1:9011")
    parser.add_argument("--keyword", default="美食")
    parser.add_argument("--token-file", default=".local/wx-bridge/token")
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()

    token = os.getenv("AUTOMONEY_WECHAT_BRIDGE_TOKEN", "")
    token_path = Path(args.token_file)
    if not token and token_path.is_file():
        token = token_path.read_text(encoding="utf-8").strip()
    if not token:
        raise CompatError("missing bridge token")

    report = {
        "ok": False,
        "keyword": args.keyword,
        "bridge_sample": {},
        "bridge_profile_media": {},
        "pitcher_share_with_bridge_ids": {},
        "yuanbao_connection": {},
        "conclusion": {},
    }

    with httpx.Client(
        base_url=args.bridge.rstrip("/"),
        timeout=httpx.Timeout(70, connect=3),
        trust_env=False,
        follow_redirects=False,
        headers={"X-Local-Auth": token},
    ) as bridge:
        status = unwrap(bridge.get("/api/channels/status").json())
        if int(status.get("search_ready_clients") or 0) < 1:
            raise CompatError("search not ready")
        search = unwrap(bridge.get("/api/channels/feed/search", params={"keyword": args.keyword, "next_marker": ""}).json())
        items = search.get("objectList") or search.get("object") or []
        if not isinstance(items, list) or not items:
            raise CompatError("empty search results")
        first = items[0]
        object_id = identity(first, "id")
        nonce = identity(first, "objectNonceId")
        contact = first.get("contact") if isinstance(first.get("contact"), dict) else {}
        report["bridge_sample"] = {
            "object_id": object_id,
            "object_id_sha256": hashlib.sha256(object_id.encode()).hexdigest(),
            "has_nonce": True,
            "nonce_sha256": hashlib.sha256(nonce.encode()).hexdigest(),
            "author_id": str(contact.get("username") or ""),
            "author_name": str(contact.get("nickname") or "")[:80],
            "title": str((first.get("objectDesc") or {}).get("description") or "")[:120],
            "looks_like_export_id": object_id.startswith("export/") or "/" in object_id,
            "looks_like_numeric_object_id": object_id.isdigit(),
        }
        profile = unwrap(
            bridge.get(
                "/api/channels/feed/profile",
                params={"object_id": object_id, "nonce_id": nonce},
            ).json()
        )
        detail = profile.get("object") or profile.get("feed") or profile
        if isinstance(detail, list):
            detail = detail[0] if len(detail) == 1 else {}
        if not isinstance(detail, dict):
            raise CompatError("invalid profile object")
        if identity(detail, "id") != object_id:
            raise CompatError("profile object id mismatch")
        report["bridge_profile_media"] = media_summary(detail)

    with httpx.Client(base_url=args.app.rstrip("/"), timeout=httpx.Timeout(20, connect=3), trust_env=False, follow_redirects=False) as app:
        try:
            yb = unwrap(app.get("/api/v1/yuanbao/connection").json())
            report["yuanbao_connection"] = {
                "state": yb.get("state") or yb.get("status") or yb.get("connected"),
                "authenticated": bool(yb.get("authenticated") or yb.get("logged_in") or (yb.get("state") == "ready")),
                "raw_keys": sorted(yb.keys())[:20],
            }
        except Exception as exc:  # noqa: BLE001 - compatibility report only
            report["yuanbao_connection"] = {"error": str(exc)[:200]}

        # Existing share API expects a monitored video DB id, not bridge ids.
        # Probe pitcher share indirectly is not exposed for raw exportId.
        # Record that existing download path requires videos.platform_id=exportId.
        report["pitcher_share_with_bridge_ids"] = {
            "attempted": False,
            "reason": "app share API requires monitored video row; no public raw exportId share endpoint",
            "existing_download_requires": ["videos.platform_id as pitcher exportId", "videos.nonce", "pitcher session", "yuanbao session"],
            "bridge_ids_are_numeric_object_ids": report["bridge_sample"]["looks_like_numeric_object_id"],
            "bridge_ids_look_like_export_id": report["bridge_sample"]["looks_like_export_id"],
        }

    media_ok = report["bridge_profile_media"].get("has_signed_media_url") is True
    export_like = report["bridge_sample"]["looks_like_export_id"]
    numeric = report["bridge_sample"]["looks_like_numeric_object_id"]
    if media_ok and numeric and not export_like:
        conclusion = {
            "compatible_with_existing_yuanbao_path": False,
            "recommended_boundary": "independent_bridge_import",
            "summary": "Bridge returns numeric object id + nonce and signed media; do not treat as pitcher exportId. Prefer independent import/download from bridge media, then enter cart as local/imported video.",
        }
        report["ok"] = True
    elif export_like:
        conclusion = {
            "compatible_with_existing_yuanbao_path": "unknown_needs_pitcher_share_test",
            "recommended_boundary": "try_pitcher_share_then_fallback",
            "summary": "Bridge id looks export-like; still requires pitcher Share proof before wiring yuanbao download.",
        }
        report["ok"] = False
    else:
        conclusion = {
            "compatible_with_existing_yuanbao_path": False,
            "recommended_boundary": "blocked_until_media_or_share_proven",
            "summary": "Could not prove either yuanbao compatibility or bridge media import.",
        }
        report["ok"] = False
    report["conclusion"] = conclusion

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "ok": report["ok"],
        "object_id_kind": "numeric" if numeric else ("export_like" if export_like else "other"),
        "has_signed_media_url": media_ok,
        "has_decode_key": report["bridge_profile_media"].get("has_decode_key"),
        "yuanbao": report["yuanbao_connection"],
        "conclusion": conclusion,
        "report": str(args.output),
    }, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except CompatError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1) from exc
