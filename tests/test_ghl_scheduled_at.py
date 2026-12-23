""""scheduledAt is required to schedule a blog post" (GHL, 422, 23 Dec 2026): every scheduled post sent
to GHL carries `scheduledAt` as well as `publishedAt`; nothing else does."""

from wilbyte import ghl


class Sent(ghl.GHLClient):
    def __init__(self):
        self.calls = []

    def _request(self, method, path, **kw):
        self.calls.append((method, path, kw.get("json")))
        return {"data": {"_id": "p1"}}


def test_a_scheduled_post_carries_scheduled_at():
    client = Sent()
    client.create_post({"title": "A", "status": "SCHEDULED", "publishedAt": "2099-08-18T14:00:00.000Z"})
    client.update_post("p1", {"title": "A", "status": "SCHEDULED", "publishedAt": "2099-08-19T14:00:00.000Z"})
    (_, path, made), (_, moved_path, moved) = client.calls
    assert path == "/blogs/posts" and made["scheduledAt"] == made["publishedAt"] == "2099-08-18T14:00:00.000Z"
    assert moved_path == "/blogs/posts/p1" and moved["scheduledAt"] == "2099-08-19T14:00:00.000Z"


def test_only_scheduled_posts_do():
    client = Sent()
    client.create_post({"title": "D", "status": "DRAFT"})
    client.update_post("p1", {"title": "P", "status": "PUBLISHED", "publishedAt": "2099-08-18T14:00:00.000Z",
                              "scheduledAt": "2099-08-18T14:00:00.000Z"})   # left over from when it was scheduled
    assert "scheduledAt" not in client.calls[0][2] and "scheduledAt" not in client.calls[1][2]
    assert client.calls[1][2]["publishedAt"] == "2099-08-18T14:00:00.000Z"
    # A scheduled post with no date isn't given one.
    client.create_post({"title": "S", "status": "SCHEDULED"})
    assert "scheduledAt" not in client.calls[2][2]


def test_what_was_passed_in_is_left_as_it_was():
    payload = {"status": "SCHEDULED", "publishedAt": "2099-08-18T14:00:00.000Z"}
    Sent().create_post(payload)
    assert "scheduledAt" not in payload
