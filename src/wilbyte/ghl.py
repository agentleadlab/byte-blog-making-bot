"""GoHighLevel / LeadConnector blog client.

Replaces the manual GHL steps: new post -> paste body -> continue -> fill slug,
category, author, keywords, cover image, alt text, description -> schedule 10am.

The Blogs API needs a Private Integration token with these scopes:
    blogs/post.write, blogs/post-update.write, blogs/check-slug.readonly,
    blogs/category.readonly, blogs/author.readonly, medias.write, medias.readonly

Field names are collected in `POST_FIELDS` so they can be corrected in one place
if HighLevel's schema drifts. Run any new post through `wilbyte run --dry-run`
first to see the exact payload before it is sent.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import time

import httpx

BASE_URL = "https://services.leadconnectorhq.com"
API_VERSION = "2021-07-28"

# Request-body keys for POST /blogs/posts, kept in one place on purpose.
POST_FIELDS = {
    "title": "title",
    "location_id": "locationId",
    "blog_id": "blogId",
    "content": "rawHTML",
    "description": "description",
    "image_url": "imageUrl",
    "image_alt": "imageAltText",
    "slug": "urlSlug",
    "canonical": "canonicalLink",
    "author": "author",
    "categories": "categories",
    "tags": "tags",
    "status": "status",
    "published_at": "publishedAt",
}

# Where a post's date goes. Settled by reading the blog's own posts back: all
# 39 that have ever gone out carry `publishedAt`, and `scheduledAt` is null on
# every one of them. Three other names were guessed at while posts weren't
# publishing; they were wrong, and one of them writes to a real field GHL
# keeps for itself.
SCHEDULE_FIELD = "publishedAt"
#: And for a SCHEDULED post, GHL now also wants the moment here (422 without it,
#: from 23 Dec 2026): "scheduledAt is required to schedule a blog post".
SCHEDULED_AT_FIELD = "scheduledAt"

# The Blogs API rejects any page size over 50 with a 422.
MAX_PAGE = 50

STATUS_DRAFT = "DRAFT"
STATUS_PUBLISHED = "PUBLISHED"
STATUS_SCHEDULED = "SCHEDULED"


class GHLError(RuntimeError):
    """Raised when the LeadConnector API rejects a request."""


def _digits(value) -> str:
    """A phone number as its digits, so +1 (430) 230-2708 matches 14302302708."""
    return "".join(one for one in str(value or "") if one.isdigit())


def _is_them(contact: dict, email: str, phone: str, name: str) -> bool:
    """Whether this contact is the person being looked for.

    Any one of the three is enough, and the email is the one that means it.
    The name has to match whole - "Jay" against "Jay Rodriguez" is a prefix,
    and prefixes are how the wrong person gets blacklisted.
    """
    if email and " ".join(str(contact.get("email") or "").split()).casefold() == email:
        return True
    if phone and _digits(contact.get("phone")) and _digits(contact.get("phone")) == phone:
        return True
    if not name:
        return False
    whole = " ".join(
        f"{contact.get('firstName') or ''} {contact.get('lastName') or ''}".split()
    ).casefold()
    return whole == name or " ".join(
        str(contact.get("contactName") or "").split()
    ).casefold() == name


def as_millis(value) -> int | None:
    """A contact's date, as the number GoHighLevel pages by.

    It comes off a contact as an ISO string - "2026-05-19T13:34:00.000Z" - and
    handing that straight back as `startAfter` is a 422: "startAfter must be a
    number conforming to the specified constraints". None when there is nothing
    usable, in which case the cursor is the id alone.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return int(moment.timestamp() * 1000)


def created_id(response: dict, *, depth: int = 4) -> str | None:
    """The new post's id, wherever the create response happens to put it.

    Worth searching for rather than reaching for. Without this id RYTE cannot
    publish the post when its day comes - and it fails silently, because an
    entry with no id is simply skipped. A response shaped
    `{"data": {"blogPost": {"_id": ...}}}` instead of `{"data": {"_id": ...}}`
    is the difference between a working schedule and a post that never goes out.
    """
    if not isinstance(response, dict) or depth <= 0:
        return None
    for key in ("_id", "id", "postId"):
        value = response.get(key)
        if isinstance(value, (str, int)) and str(value).strip():
            return str(value).strip()
    for value in response.values():
        if isinstance(value, dict):
            found = created_id(value, depth=depth - 1)
            if found:
                return found
    return None


def post_key(post: dict) -> str:
    """A stable identity for a post, for deduping across status queries."""
    for field in ("_id", "id", "postId", "urlSlug"):
        value = post.get(field)
        if value:
            return str(value)
    return repr(sorted(post.items()))


#: Waits before trying a connection that couldn't be opened again.
CONNECT_PAUSES = (2.0, 5.0, 10.0, 20.0, 30.0)


class GHLClient:
    def __init__(self, token: str, location_id: str, *, timeout: float = 60.0):
        self.location_id = location_id
        self._client = httpx.Client(
            base_url=BASE_URL,
            timeout=timeout,
            headers={
                "Authorization": f"Bearer {token}",
                "Version": API_VERSION,
                "Accept": "application/json",
            },
        )

    def __enter__(self) -> "GHLClient":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    # ---------------------------------------------------------------- requests

    def _request(self, method: str, path: str, **kwargs) -> dict[str, Any]:
        # A connection that never opened - the Mac's network blinking, "[Errno
        # 8] nodename nor servname provided" - is tried again for about a
        # minute. It never reached GHL, so nothing can be done twice.
        for pause in (*CONNECT_PAUSES, None):
            try:
                response = self._client.request(method, path, **kwargs)
                break
            except httpx.ConnectError as exc:
                if pause is None:
                    raise GHLError(f"{method} {path} failed to send: {exc}") from exc
                time.sleep(pause)
            except httpx.HTTPError as exc:
                raise GHLError(f"{method} {path} failed to send: {exc}") from exc

        if response.status_code >= 400:
            raise GHLError(
                f"{method} {path} -> HTTP {response.status_code}: {response.text[:500]}"
            )
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError as exc:
            raise GHLError(f"{method} {path} returned non-JSON: {response.text[:200]}") from exc

    # ------------------------------------------------------------- lookups

    def list_blog_sites(self, *, limit: int = MAX_PAGE) -> list[dict]:
        data = self._request(
            "GET", "/blogs/site/all",
            params={"locationId": self.location_id, "limit": limit, "skip": 0},
        )
        return data.get("data") or data.get("blogs") or []

    def _paged(self, path: str, keys: tuple[str, ...], **extra_params) -> list[dict]:
        """Walk a paged endpoint at the API's maximum page size."""
        items: list[dict] = []
        offset = 0
        while True:
            data = self._request(
                "GET", path,
                params={
                    "locationId": self.location_id,
                    "limit": MAX_PAGE,
                    "offset": offset,
                    **extra_params,
                },
            )
            batch = next((data[k] for k in keys if data.get(k)), [])
            items.extend(batch)
            if len(batch) < MAX_PAGE:
                return items
            offset += MAX_PAGE
            if offset > 5000:  # guard against a non-terminating pager
                return items

    def list_posts(self, blog_id: str) -> list[dict]:
        """Every post on a blog, whatever its status.

        Asked without a status the endpoint has been observed to answer with
        published posts only - which makes a calendar full of *scheduled* posts
        look empty and hands the scheduler days that are already spoken for.
        So ask for each status by name as well and merge on post id. A status
        this deployment doesn't accept is skipped rather than failing the run.
        """
        merged: dict[str, dict] = {}

        def collect(**params) -> None:
            for post in self._paged(
                "/blogs/posts/all", ("blogs", "data", "posts"), blogId=blog_id, **params
            ):
                merged[post_key(post)] = post

        collect()
        for status in (STATUS_PUBLISHED, STATUS_SCHEDULED, STATUS_DRAFT):
            try:
                collect(status=status)
            except GHLError:
                continue
        return list(merged.values())

    def contacts_tagged(self, tag: str, *, cap: int = 20000) -> list[dict]:
        """Every contact carrying this tag, matched however it was typed.

        Walked page by page and filtered here rather than asked for by the
        API. The search endpoint would be one request instead of two hundred,
        but its filter grammar differs between accounts, and a report to an
        agency partner that quietly returns nobody because a filter was
        rejected is worse than one that takes a minute.

        `startAfterId` rather than an offset: this endpoint pages by cursor,
        and an offset walks the same page forever.
        """
        wanted = " ".join((tag or "").split()).casefold()
        if not wanted:
            return []

        found: list[dict] = []
        after_id, after = None, None
        while len(found) < cap:
            params = {"locationId": self.location_id, "limit": MAX_PAGE}
            if after_id:
                params["startAfterId"] = after_id
            if after is not None:
                params["startAfter"] = after
            data = self._request("GET", "/contacts/", params=params)
            batch = data.get("contacts") or data.get("data") or []
            if not batch:
                return found
            for contact in batch:
                tags = [
                    " ".join(str(one).split()).casefold()
                    for one in (contact.get("tags") or [])
                ]
                if wanted in tags:
                    found.append(contact)
            if len(batch) < MAX_PAGE:
                return found
            last = batch[-1]
            after_id = str(last.get("id") or "")
            after = as_millis(last.get("dateAdded") or last.get("dateUpdated"))
            if not after_id:
                return found
        return found

    def find_contacts(self, *, email: str = "", phone: str = "", name: str = "",
                      cap: int = 20000) -> list[dict]:
        """Contacts that look like this person. Everything that matches.

        Everything, not the first: tagging the wrong person blacklisted is a
        real client who stops getting leads and never finds out why. Two
        matches is an answer for somebody to look at, not a coin to flip.

        The email is the identifier that means it. A name matches on the whole
        name, because "Jay" would otherwise blacklist every Jay in the
        account.

        Walked rather than searched, for the reason `contacts_tagged` is: the
        search grammar differs between accounts and a lookup that quietly
        matches nobody because a filter was rejected would read as "they are
        not in GHL" - which, for this, ends with somebody being told they were
        blacklisted when they were not.
        """
        wanted_email = " ".join((email or "").split()).casefold()
        wanted_phone = _digits(phone)
        wanted_name = " ".join((name or "").split()).casefold()
        if not (wanted_email or wanted_phone or wanted_name):
            return []

        # Ask GHL first. Walking 11,431 contacts fifty at a time is 229
        # requests to find one person, and the account's own search does it in
        # one - but what comes back is checked here rather than trusted, so a
        # fuzzy match returning twenty near-misses tags none of them.
        asked = [
            one for one in self._ask_for(email or phone or name)
            if _is_them(one, wanted_email, wanted_phone, wanted_name)
        ]
        if asked:
            return asked

        # Nothing it returned was actually them, which is not the same as them
        # not being here: the filter grammar differs between accounts and a
        # rejected one comes back empty rather than complaining. So the slow
        # way is what gets to decide they are absent.
        found: list[dict] = []
        after_id, after = None, None
        while len(found) < cap:
            params = {"locationId": self.location_id, "limit": MAX_PAGE}
            if after_id:
                params["startAfterId"] = after_id
            if after is not None:
                params["startAfter"] = after
            data = self._request("GET", "/contacts/", params=params)
            batch = data.get("contacts") or data.get("data") or []
            if not batch:
                return found
            for contact in batch:
                if _is_them(contact, wanted_email, wanted_phone, wanted_name):
                    found.append(contact)
            if len(batch) < MAX_PAGE:
                return found
            last = batch[-1]
            after_id = str(last.get("id") or "")
            after = as_millis(last.get("dateAdded") or last.get("dateUpdated"))
            if not after_id:
                return found
        return found

    def _ask_for(self, asked: str) -> list[dict]:
        """One page of whatever GHL's own search makes of this. [] if it won't.

        Never the answer on its own: every row is checked against the person
        being looked for before it counts.
        """
        said = " ".join((asked or "").split())
        if not said:
            return []
        try:
            data = self._request(
                "GET", "/contacts/",
                params={"locationId": self.location_id, "limit": MAX_PAGE, "query": said},
            )
        except GHLError:
            return []
        return data.get("contacts") or data.get("data") or []

    def add_tags(self, contact_id: str, tags) -> list[str]:
        """Put these tags on a contact. The tags it has afterwards.

        Adds - GHL keeps whatever was already on them. Reversible: a tag comes
        off again from the contact's own page.
        """
        got = self._request(
            "POST", f"/contacts/{contact_id}/tags", json={"tags": [str(one) for one in tags]},
        )
        return [str(one) for one in (got.get("tags") or got.get("data") or [])]

    def list_authors(self) -> list[dict]:
        return self._paged("/blogs/authors", ("authors", "data"))

    def list_categories(self) -> list[dict]:
        return self._paged("/blogs/categories", ("categories", "data"))

    def slug_exists(self, url_slug: str, *, post_id: str | None = None) -> bool:
        params = {"locationId": self.location_id, "urlSlug": url_slug}
        if post_id:
            params["postId"] = post_id
        data = self._request("GET", "/blogs/posts/url-slug-exists", params=params)
        return bool(data.get("exists", data.get("data", {}).get("exists", False)))

    # ------------------------------------------------------------- media

    def upload_media(self, file_path: Path, *, name: str | None = None) -> str:
        """Upload the cover image to the media library and return its public URL."""
        if not file_path.exists():
            raise GHLError(f"Cover image not found: {file_path}")

        filename = name or file_path.name
        with file_path.open("rb") as fh:
            data = self._request(
                "POST", "/medias/upload-file",
                files={"file": (filename, fh, "image/png")},
                data={"locationId": self.location_id, "name": filename},
            )

        url = data.get("url") or data.get("fileUrl") or (data.get("data") or {}).get("url")
        if not url:
            raise GHLError(f"Media upload succeeded but returned no URL: {data}")
        return url

    # ------------------------------------------------------------- posts

    def create_post(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = self._request("POST", "/blogs/posts", json=with_schedule(payload))
        return data.get("data") or data

    def update_post(self, post_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        data = self._request("PUT", f"/blogs/posts/{post_id}", json=with_schedule(payload))
        return data.get("data") or data


# --------------------------------------------------------------- payload build


def with_schedule(payload: dict[str, Any]) -> dict[str, Any]:
    """The body as GHL now wants it: a SCHEDULED post carries its moment in
    `scheduledAt` too ("scheduledAt is required to schedule a blog post", 422,
    23 Dec 2026) - the same moment as `publishedAt`. Anything not scheduled
    goes without `scheduledAt`, so a post dropped to draft isn't left half
    scheduled. Done here, where every post is sent, rather than at each of the
    places that schedule, move or re-date one."""
    out = dict(payload)
    if out.get(POST_FIELDS["status"]) == STATUS_SCHEDULED and out.get(SCHEDULE_FIELD):
        out[SCHEDULED_AT_FIELD] = out[SCHEDULE_FIELD]
    else:
        out.pop(SCHEDULED_AT_FIELD, None)
    return out


def build_post_payload(
    *,
    location_id: str,
    blog_id: str,
    title: str,
    content_html: str,
    description: str,
    url_slug: str,
    canonical_link: str,
    author_id: str,
    category_ids: list[str],
    keywords: list[str],
    image_url: str | None,
    image_alt: str,
    status: str,
    published_at: datetime | None,
) -> dict[str, Any]:
    """Assemble the create/update body for a blog post."""
    f = POST_FIELDS
    payload: dict[str, Any] = {
        f["location_id"]: location_id,
        f["blog_id"]: blog_id,
        f["title"]: title,
        f["content"]: content_html,
        f["description"]: description,
        f["slug"]: url_slug,
        f["canonical"]: canonical_link,
        f["author"]: author_id,
        f["categories"]: category_ids,
        f["tags"]: keywords,
        f["status"]: status,
        f["image_alt"]: image_alt,
    }
    if image_url:
        payload[f["image_url"]] = image_url
    if published_at:
        payload[SCHEDULE_FIELD] = to_api_timestamp(published_at)
    return payload


def to_api_timestamp(moment: datetime) -> str:
    """UTC ISO-8601 with a trailing Z, which is what the Blogs API expects."""
    from datetime import timezone

    if moment.tzinfo is None:
        raise GHLError(f"Refusing to send a naive datetime to GHL: {moment!r}")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def site_id(site: dict) -> str:
    return str(site.get("_id") or site.get("id") or "")


def site_name(site: dict) -> str:
    return str(site.get("name") or site.get("title") or "?")


def resolve_blog_id(sites: list[dict], configured: str | None) -> tuple[str, str | None]:
    """Pick the blog to post to. Returns (blog_id, warning).

    A configured id that matches wins. Otherwise, when the location has exactly
    one blog there is no ambiguity to resolve - use it and say so, rather than
    failing over a mistyped id. These ids are full of 0/O and l/I lookalikes and
    get transcribed wrong constantly.
    """
    if not sites:
        raise GHLError("This location has no blog sites. Create one in GHL first.")

    ids = {site_id(s) for s in sites}
    if configured and configured in ids:
        return configured, None

    if len(sites) == 1:
        only = sites[0]
        note = f"Using the only blog on this location: {site_name(only)} = {site_id(only)}"
        if configured:
            note = (
                f"GHL_BLOG_ID ({configured}) doesn't match any blog here, but there is "
                f"only one — using {site_name(only)} = {site_id(only)}. "
                f"Set GHL_BLOG_ID to that to silence this."
            )
        return site_id(only), note

    listing = ", ".join(f"{site_name(s)} = {site_id(s)}" for s in sites)
    raise GHLError(
        f"GHL_BLOG_ID ({configured or 'not set'}) doesn't match any blog on this "
        f"location, and there are several to choose from: {listing}"
    )


def resolve_by_name(items: list[dict], wanted: str, *, kind: str) -> str:
    """Find an author/category id by display name, case- and quote-insensitive."""
    target = _normalize_name(wanted)
    for item in items:
        for key in ("name", "label", "title", "fullName"):
            value = item.get(key)
            if value and _normalize_name(str(value)) == target:
                item_id = item.get("_id") or item.get("id")
                if item_id:
                    return str(item_id)
    available = ", ".join(
        sorted({str(i.get("name") or i.get("label") or i.get("title") or "?") for i in items})
    )
    raise GHLError(f"No {kind} named {wanted!r} in this location. Available: {available or '(none)'}")


def _normalize_name(text: str) -> str:
    import re

    text = text.replace("“", '"').replace("”", '"').replace("’", "'")
    return re.sub(r"\s+", " ", re.sub(r"[\"']", "", text)).strip().lower()
