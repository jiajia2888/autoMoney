import pytest

from scripts.build_protocol_observer import instrument_asset


def sample_asset():
    # Full-line comments supply embedded-asset capacity without executable code.
    return ("// capacity for diagnostic instrumentation\n" * 50 + """
if (true) {
  var payload = body.comment_id ? {} : {};
  var commentResp = await window.WXU.API.finderGetCommentList(payload);
  console.log('[API客户端] finderGetCommentList 结果:', commentResp);
}
""").encode("utf-8")


def test_embedded_asset_keeps_byte_length_and_explicit_activation():
    original = sample_asset()
    modified = instrument_asset(original, "window.__svdpCaptureComment = async function () {};")
    assert len(modified) == len(original)
    assert b"body.next_marker === '__protocol_probe__'" in modified
    assert b"if (svdpEnabled) body.next_marker = '';" in modified
    assert b"svdpEnabled ? await window.__svdpCaptureComment" in modified
    assert b"svdpEnabled ? {errCode: commentResp.errCode" in modified


@pytest.mark.parametrize("prefix", [b"const template = `text`;\n", b"const continued = 'x\\\ny';\n"])
def test_rejects_strings_that_make_whitespace_rewrite_unsafe(prefix):
    with pytest.raises(ValueError, match="multiline string"):
        instrument_asset(prefix + sample_asset(), "")


def test_changed_upstream_marker_fails_closed():
    with pytest.raises(ValueError, match="invocation marker"):
        instrument_asset(sample_asset().replace(b"finderGetCommentList(payload)", b"changed(payload)"), "")


def test_comment_test_dispatch_preserves_normal_reader_and_asset_size():
    original = sample_asset()
    modified = instrument_asset(original, "window.__svdpCommentAction = async function () {};", comment_actions=True)
    assert len(modified) == len(original)
    assert b"body.next_marker.indexOf('__comment_action__:') === 0" in modified
    assert b"decodeURIComponent(body.next_marker.slice(19))" in modified
    assert b"resp(await window.__svdpCommentAction(window.WXU.API, body, commentAction)); return;" in modified
    assert b"var commentResp = await window.WXU.API.finderGetCommentList(payload);" in modified
    assert b"__svdpCaptureComment" not in modified


def test_comment_test_changed_dispatch_marker_fails_closed():
    with pytest.raises(ValueError, match="payload marker"):
        instrument_asset(sample_asset().replace(b"body.comment_id ?", b"body.changed ?"), "", comment_actions=True)
