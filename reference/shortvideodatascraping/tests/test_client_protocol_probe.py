import json

import pytest

from app.client_protocol_probe import checked_navigation_url, field_shapes, numeric_code


@pytest.mark.parametrize("value", [
    "http://channels.weixin.qq.com/web/pages/home",
    "https://channels.weixin.qq.com.evil.example/web/pages/home",
    "https://someone:secret@channels.weixin.qq.com/web/pages/home",
    "https://channels.weixin.qq.com:444/web/pages/home",
    "https://channels.weixin.qq.com/promote/pages/home",
])
def test_replay_rejects_non_target_urls(value):
    with pytest.raises(ValueError):
        checked_navigation_url(value)


def test_shapes_do_not_disclose_tokens_or_comment_values():
    sample = {"h5AuthToken": "top-secret", "objectId": "video-123", "items": [{"text": "private-comment"}]}
    encoded = json.dumps(field_shapes(sample))
    assert not any(value in encoded for value in ("top-secret", "video-123", "private-comment"))
    assert field_shapes(sample)["items"]["length"] == 1
    assert numeric_code("secret") is None


def test_replay_keeps_signed_query_unchanged():
    url = "https://channels.weixin.qq.com/web/pages/home?exportkey=a%2Bb&pass_ticket=abc%3D"
    assert checked_navigation_url(url) == url
