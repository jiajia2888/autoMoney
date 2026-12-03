from app.db import Comment, Node, Video
from app.worker import normalized_video


def test_node_token_is_encrypted_and_never_returned(system):
    app, client = system
    body = {"name": "本机", "base_url": "http://127.0.0.1:2026", "token": "very-private-token"}
    result = client.post("/api/nodes", json=body)
    assert result.status_code == 201
    assert "very-private-token" not in result.text
    assert result.json()["has_token"] is True
    with app.state.factory() as session:
        node = session.get(Node, result.json()["id"])
        assert node.secret != body["token"]
        assert app.state.encryption.decrypt(node.secret.encode()).decode() == body["token"]
    assert client.post("/api/nodes", json=body).status_code == 409
    assert "very-private-token" not in client.get("/api/nodes").text


def test_validation_and_cross_site_protection(system):
    app, client = system
    assert client.post("/api/nodes", json={"name":"a", "base_url":"http://user:password@host:2026"}).status_code == 422
    assert client.post("/api/tasks", json={"kind":"url", "target":"https://evil.test/a"}).status_code == 422
    assert client.post("/api/tasks", json={"kind":"creator", "target":"博主昵称"}).status_code == 422
    assert client.post("/api/tasks", json={"kind":"keyword", "target":"a"}, headers={"Origin":"https://evil.test"}).status_code == 403
    assert client.get("/api/videos?limit=10000000").status_code == 422


def test_waiting_without_node_is_persistent_and_visible(system):
    app, client = system
    result = client.post("/api/tasks", json={"kind":"keyword", "target":"风景"})
    assert result.status_code == 201
    assert app.state.worker.claim() is None
    assert client.get(f'/api/tasks/{result.json()["id"]}').json()["status"] == "waiting"


def test_csv_export_neutralizes_spreadsheet_formulas_and_preserves_utf8(system):
    app, client = system
    raw = {"id":"9999999999999999999", "objectDesc":{"description":"=HYPERLINK(\"a\")"}, "contact":{"nickname":"测试博主"}}
    with app.state.factory.begin() as session:
        session.add(Video(**normalized_video(raw)))
    response = client.get("/api/export/videos")
    assert response.status_code == 200
    assert response.content.startswith(b"\xef\xbb\xbf")
    assert "'=HYPERLINK" in response.text and "测试博主" in response.text
    assert client.get("/api/videos").json()["items"][0]["id"] == "9999999999999999999"


def test_optional_admin_auth(system, monkeypatch):
    _, client = system
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "admin-secret")
    assert client.get("/api/nodes").status_code == 401
    assert client.get("/api/nodes", headers={"Authorization":"Bearer admin-secret"}).status_code == 200
    assert client.get("/healthz").status_code == 200


def test_validation_error_does_not_echo_rejected_secret(system):
    _, client = system
    secret = "sensitive-value-" * 200
    response = client.post("/api/nodes", json={"name": "a", "base_url": "http://127.0.0.1:2026", "token": secret})
    assert response.status_code == 422
    assert "sensitive-value" not in response.text


def test_task_status_filter_counts_before_pagination(system):
    _, client = system
    tasks = [client.post("/api/tasks", json={"kind": "keyword", "target": value}).json() for value in ("a", "b", "c")]
    client.post(f'/api/tasks/{tasks[0]["id"]}/pause')
    response = client.get("/api/tasks?status=active&limit=1&offset=1").json()
    assert response["total"] == 2 and len(response["items"]) == 1
    assert response["items"][0]["status"] == "queued"


def test_image_comment_preserves_asset_tokens_in_results_and_csv(system):
    app, client = system
    with app.state.factory.begin() as session:
        session.add(Video(**normalized_video({"id":"v1"})))
        session.flush()
        session.add(Comment(video_id="v1",id="image-comment",nickname="图片评论者",content="",collected_at=1,
                            raw={"contentType":2,"contentInfo":{"imageInfos":[{"url":"https://example.test/image?a=b","token":"&token=full","thumbUrl":"https://example.test/thumb","thumbUrlToken":"?token=thumb"}]}}))
    comment = client.get('/api/comments').json()['items'][0]
    assert comment['content'] == '' and comment['content_type'] == 2
    assert comment['images'] == [{'url':'https://example.test/image?a=b&token=full','thumbnail':'https://example.test/thumb?token=thumb'}]
    exported = client.get('/api/export/comments').text
    assert 'image_urls' in exported and 'https://example.test/image?a=b&token=full' in exported
