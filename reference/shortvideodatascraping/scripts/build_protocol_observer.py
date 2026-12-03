"""Create a checksum-verified diagnostic COPY of the MIT bridge executable.

Only its embedded API JavaScript asset changes, with identical byte length.
The official executable and native WeChat binaries are never modified.
"""
from __future__ import annotations

import hashlib
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINNED_SHA256 = "39c9e27b29a48eef5ead2f0f016772b9e3149c2eff7affc4aac1734ef3e27e6d"
MARKER = "__protocol_probe__"


def instrument_asset(original: bytes, observer: str, comment_actions=False) -> bytes:
    source = original.decode("utf-8")
    if "`" in source or re.search(r"\\\r?\n", source):
        raise ValueError("Unexpected multiline string syntax; refuse whitespace rewriting")
    # This pinned asset has no template strings or continued string literals.
    # Drop full-line comments and indentation, preserving newlines and ASI.
    source = re.sub(r"(?m)^[ \t]*//[^\n]*(?:\n|$)", "\n", source)
    source = re.sub(r"(?m)^[ \t]+", "", source)
    if comment_actions:
        start = "var payload = body.comment_id ? {"
        if source.count(start) != 1:
            raise ValueError("Comment payload marker changed")
        dispatch = "if (typeof body.next_marker === 'string' && body.next_marker.indexOf('__comment_action__:') === 0) { var commentAction = JSON.parse(decodeURIComponent(body.next_marker.slice(19))); resp(await window.__svdpCommentAction(window.WXU.API, body, commentAction)); return; }\n"
        source = source.replace(start, dispatch + start)
        modified = (observer + "\n" + source).encode("utf-8")
        if len(modified) > len(original):
            raise ValueError("Comment test exceeds embedded asset capacity")
        return modified + b" " * (len(original) - len(modified))
    start = "var payload = body.comment_id ? {"
    if source.count(start) != 1:
        raise ValueError("Comment payload marker changed")
    source = source.replace(start, "var svdpEnabled = body.next_marker === '__protocol_probe__';\nif (svdpEnabled) body.next_marker = '';\n" + start)
    call = "var commentResp = await window.WXU.API.finderGetCommentList(payload);"
    if source.count(call) != 1:
        raise ValueError("Comment invocation marker changed")
    source = source.replace(call, "var commentResp = svdpEnabled ? await window.__svdpCaptureComment(window.WXU.API, payload) : await window.WXU.API.finderGetCommentList(payload);")
    # Keep newly captured credentials out of the upstream console log panel.
    log = "console.log('[API客户端] finderGetCommentList 结果:', commentResp);"
    if source.count(log) != 1:
        raise ValueError("Comment response log marker changed")
    source = source.replace(log, "console.log('[API客户端] finderGetCommentList 结果:', svdpEnabled ? {errCode: commentResp.errCode, protocol_probe: true} : commentResp);")
    modified = (observer + "\n" + source).encode("utf-8")
    if len(modified) > len(original):
        raise ValueError("Observer exceeds embedded asset capacity")
    return modified + b" " * (len(original) - len(modified))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--comment-test-plan", type=Path)
    args = parser.parse_args()
    executable = ROOT / "runtime/wx_channel/wx_channel_v5.7.14.exe"
    binary = executable.read_bytes()
    if hashlib.sha256(binary).hexdigest() != PINNED_SHA256:
        raise ValueError("Official bridge SHA256 mismatch")
    asset = (ROOT / ".cache/upstream/api_client.js").read_bytes()
    if binary.count(asset) != 1:
        raise ValueError("Exact upstream asset must occur once in the pinned executable")
    if args.comment_test_plan:
        import sys
        sys.path.insert(0, str(ROOT))
        from app.security import cipher
        plan = json.loads(cipher(ROOT / "data").decrypt(args.comment_test_plan.read_bytes()))
        observer = (ROOT / "scripts/client_comment_actions.js").read_text(encoding="utf-8").replace("__COMMENT_TEST_CONFIG__", json.dumps(plan, ensure_ascii=False))
        # This addon contains no template strings or continued string literals.
        observer = re.sub(r"(?m)^[ \t]*//[^\n]*(?:\n|$)", "\n", observer)
        observer = re.sub(r"(?m)^[ \t]+", "", observer)
    else:
        observer = (ROOT / "scripts/client_protocol_observer.js").read_text(encoding="utf-8")
    modified = instrument_asset(asset, observer, bool(args.comment_test_plan))
    offset = binary.index(asset)
    replacement = binary[:offset] + modified + binary[offset + len(asset):]
    assert len(replacement) == len(binary)
    assert replacement[:offset] == binary[:offset]
    assert replacement[offset + len(asset):] == binary[offset + len(asset):]
    target = executable.with_name("wx_channel_protocol_probe.exe")
    target.write_bytes(replacement)
    js_path = ROOT / (".cache/client-protocol/comment-action-api-client.js" if args.comment_test_plan else ".cache/client-protocol/observer-api-client.js")
    js_path.write_bytes(modified)
    manifest = {
        "source_sha256": PINNED_SHA256,
        "observer_sha256": hashlib.sha256(replacement).hexdigest(),
        "asset_sha256": hashlib.sha256(asset).hexdigest(),
        "modified_asset_sha256": hashlib.sha256(modified).hexdigest(),
        "asset_offset": offset, "asset_bytes": len(asset),
        "only_embedded_asset_changed": True,
        "activation": "explicit target-bound comment test action" if args.comment_test_plan else "next_marker=__protocol_probe__ (consumed locally; requests first page)",
        "kind": "comment-action-test" if args.comment_test_plan else "protocol-observer",
        "native_wechat_binaries_modified": False,
    }
    target.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"executable": str(target), "javascript": str(js_path), **manifest}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
