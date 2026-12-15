"""Configuration loading: TOML for brand/workflow defaults, env for secrets."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from dotenv import load_dotenv


def _env(name: str) -> str | None:
    """Read an env var, trimming stray whitespace and quotes.

    Credentials pasted into a hosting dashboard routinely pick up a trailing
    newline or wrapping quotes, which turns a valid token into a 401. Defined
    first because module-level path resolution below already uses it.
    """
    value = os.getenv(name)
    if value is None:
        return None
    return value.strip().strip("\"'").strip() or None


def _repo_root() -> Path:
    """Locate the directory holding `config/`, `prompts/` and `assets/`.

    Editable installs sit two levels below the repo root, but an installed
    package lands in site-packages where that guess is meaningless - so fall
    back to the working directory when it carries the config, and let
    WILBYTE_HOME override both (that's what the container sets).
    """
    override = _env("WILBYTE_HOME")
    if override:
        return Path(override)

    source_guess = Path(__file__).resolve().parents[2]
    if (source_guess / "config" / "wilbyte.toml").exists():
        return source_guess

    cwd = Path.cwd()
    if (cwd / "config" / "wilbyte.toml").exists():
        return cwd
    return source_guess


REPO_ROOT = _repo_root()
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "wilbyte.toml"


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or malformed."""


@dataclass
class BrandConfig:
    name: str
    site_domain: str
    canonical_path_prefix: str

    def canonical_link(self, url_slug: str) -> str:
        return f"https://{self.site_domain}{self.canonical_path_prefix}{url_slug}"


@dataclass
class PostConfig:
    category: str
    author: str
    keywords: list[str]


@dataclass
class ScheduleConfig:
    time: str
    timezone: str
    weekdays_only: bool
    min_lead_minutes: int
    # Never schedule before this day, whatever the blog calendar says. The
    # escape hatch for posts GHL reports without a schedule: they look like
    # free days and get booked twice. An ISO date, or empty for no floor.
    earliest_day: str = ""

    @property
    def hour_minute(self) -> tuple[int, int]:
        hour, minute = self.time.split(":")
        return int(hour), int(minute)

    @property
    def floor(self) -> date | None:
        text = (self.earliest_day or "").strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise ConfigError(
                f"[schedule] earliest_day must be a date like 2026-08-18, not {text!r}."
            ) from exc


@dataclass
class CoverConfig:
    width: int
    height: int
    kicker_min_words: int
    kicker_max_words: int
    alt_text_source: str
    headline_max_chars: int = 46


@dataclass
class DiscordConfig:
    require_approval: bool
    approval_timeout_minutes: int
    max_batch: int

    @property
    def approval_timeout_seconds(self) -> float:
        return self.approval_timeout_minutes * 60


@dataclass
class CopyConfig:
    model: str
    max_tokens: int
    meta_title_max: int
    meta_description_max: int


@dataclass
class Secrets:
    """Credentials pulled from the environment.

    Nothing here is required at import time - each pipeline stage validates only
    the secrets it actually needs, so `wilbyte plan` works with no GHL token.
    """

    anthropic_api_key: str | None = None
    ghl_api_token: str | None = None
    ghl_location_id: str | None = None
    ghl_blog_id: str | None = None
    ghl_author_id: str | None = None
    ghl_category_id: str | None = None
    discord_bot_token: str | None = None
    discord_guild_id: str | None = None
    discord_channel_ids: tuple[str, ...] = ()
    discord_role_ids: tuple[str, ...] = ()
    # Channels to watch for YouTube links posted by anyone - including other
    # bots - so a new video becomes a blog post without anyone asking.
    discord_watch_channel_ids: tuple[str, ...] = ()
    # Where the watcher sends its review card. It cannot be the watched channel:
    # that one is an announcements feed, not a place to work.
    discord_post_channel_id: str | None = None
    # Where new sales-call cards are announced. Falls back to the first
    # allowed channel, so this only matters if they want their own room.
    discord_recordings_channel_id: str | None = None
    # Off unless asked for. The team reviews the day's calls and decides
    # which deserve a card, so filing everything found would fill the
    # gallery with calls they had already decided against.
    recordings_autofile: bool = False
    # The daily board. Key and token from trello.com/power-ups/admin; the board
    # id is the short code in its URL.
    # Off unless asked for. This one writes to a board four people work off
    # every day, on a timer, whether or not anybody is looking - so turning it
    # on is a deliberate act and turning it off needs no code change.
    trello_auto: bool = False
    # File new agents as they land in In Que. Separate from trello_auto: the
    # board moves happen three times a day and this happens all day, so
    # wanting one is not wanting the other.
    trello_agents_auto: bool = False
    # Watch the day's cards and offer what was tagged - in a comment or in a
    # description - as it is written, rather than waiting for somebody to type
    # `trello tags`. It never writes on its own either way: the list comes with
    # the same button, and nothing lands until somebody presses it.
    trello_tags_auto: bool = False
    #: The payments list said by itself at 9 AM and 5, 6, 7 PM. Off: only
    #: when asked (`who's not set up`).
    payments_lists_auto: bool = False
    # Where the board's own messages go. Falls back to the posting channel.
    discord_board_channel_id: str | None = None
    # Who gets pinged when the board needs a person rather than a report.
    # Without it the message still goes out, just without the tap on the
    # shoulder - which for something checked twice an afternoon is the point.
    discord_notify_user_id: str | None = None
    # The SOP library: a page to hold the database, and the channel it fills
    # from. RYTE files what lands in that channel and answers questions on it.
    notion_sop_page_id: str | None = None
    # The library that existed before RYTE did. Read once into an index, never
    # written to - it is somebody's hand-built page, not ours to reorganise.
    # Falls back to the SOP page when they are the same thing.
    notion_library_page_id: str | None = None
    discord_sop_channel_ids: tuple[str, ...] = ()
    trello_key: str | None = None
    trello_token: str | None = None
    trello_board_id: str | None = None
    # Notion, for filing sales-call recordings. The token comes from
    # notion.so/my-integrations and the page must be shared with it.
    notion_token: str | None = None
    notion_recordings_page_id: str | None = None
    notion_cover_url: str | None = None
    notion_icon_url: str | None = None
    # Falls back to an emoji, which never expires and needs nothing hosted.
    notion_icon_emoji: str | None = None
    # Zoom Server-to-Server OAuth, for reading a call the share link hides
    # behind a passcode.
    zoom_account_id: str | None = None
    zoom_client_id: str | None = None
    zoom_client_secret: str | None = None
    # Fathom, for the closer it records instead of Zoom.
    fathom_api_key: str | None = None
    # Google Sheets, for the one sheet RYTE keeps: the Levinson sales tracker.
    # The refresh token comes from the consent step on agentleadlab@gmail.com
    # and is the only long-lived one - everything else is minted per hour.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_refresh_token: str | None = None
    # The Levinson report. The sheet id is the long code in its URL. Which tab
    # a row lands on is decided by the month it was paid in, not by config: a
    # single configured tab put June's rows under August.
    levinson_sheet_id: str | None = None
    # The opt-in list kept by hand. A second source for who is Levinson's, so
    # somebody the tag missed still counts.
    levinson_optin_sheet_id: str | None = None
    # The tag GoHighLevel puts on a contact who came through their page.
    # Spelled the way it is in GHL, which is not how Levinson spell it.
    levinson_tag: str = "levison leads"
    # Where Payra announces payments. Watched rather than polled, so a
    # Levinson agent's purchase reaches the sheet the minute it happens.
    discord_payment_channel_id: str | None = None
    # Zelle payments, posted in #new-payment - else found by that name.
    discord_zelle_channel_id: str | None = None
    # #lead-lab, where each client's New Lead Request is posted - the
    # Agency on an order card is read from there.
    discord_lead_request_channel_id: str | None = None
    # Where the acquirer's chargeback notifications land. RYTE reads what he
    # can off each one and flags it; nothing else happens without a button.
    discord_dispute_channel_id: str | None = None
    # Where RYTE says a chargeback has landed. Its own channel rather than the
    # board's: a dispute is money and is nobody's daily routine. Falls back to
    # the board channel when it is blank.
    discord_chargeback_channel_id: str | None = None
    # The server the agents' own channels live in - a different one from the
    # team's. Banning somebody and deleting their channel both happen there,
    # and naming it here means neither can happen anywhere else by mistake.
    discord_clients_guild_id: str | None = None
    # #sales in the Growth server, where wins are posted. Found by name if unset.
    discord_sales_channel_id: str | None = None
    # "notify me when an agent leaves the clients server": said in The Goat &
    # The Best's announcements, tagging this person (else the notify contact).
    discord_left_channel_id: str | None = None
    discord_left_tag_user_id: str | None = None
    # Where a deleted agent's sheet link is collected before their channel
    # goes. The whole link out of the browser bar, gid and all - the tab is
    # resolved from it rather than typed.
    clients_sheet_link: str | None = None
    # Payra's API token, for reading invoices and payments. Read-only use.
    payra_api_token: str | None = None
    # The site every Payra invoice and payment call is made under.
    payra_site_id: str | None = None
    # PandaDoc's API key, for finding signed contracts. Read-only use.
    pandadoc_api_key: str | None = None
    # The down alarm's check-in link (healthchecks.io, free): RYTE visits it
    # every five minutes, and when the visits stop that service tells Franklin.
    healthcheck_url: str | None = None
    # The Distro Hub's read-only API (Nova's), for checking a fulfilled
    # order against the agent's sheet. The URL defaults to the hub's own.
    hub_api_url: str | None = None
    hub_api_token: str | None = None
    #: The Growth Team server, where the team's client threads are. Found by
    #: its name when this isn't set.
    discord_setup_guild_id: str | None = None
    #: The server RYTE answers in without being tagged - Ryte The Goat. Found
    #: by its name when this isn't set.
    discord_talk_guild_id: str | None = None
    #: Who can drop the gavel on an order (Discord ids, commas). Franklin -
    #: DISCORD_NOTIFY_USER_ID - when this isn't set.
    order_gavel_user_ids: str | None = None
    #: The lists order cards go in, when not the Queue / Aged Leads Order Done.
    order_fresh_list: str | None = None
    order_aged_list: str | None = None
    #: Franklin's Trello username, for tagging him on the Ryte Checklist card.
    #: Found among the board's members when this isn't set.
    trello_franklin: str | None = None
    # The YouTube channels the interviews go up on, main one first - links,
    # @handles or UC... ids, comma-separated - for finding a segment's video by
    # its exact title.
    youtube_channel_id: str | None = None
    # leadlabcrm.com's WordPress, for the video testimonials list. An
    # Application Password (Users -> Profile), not the login password.
    wordpress_url: str | None = None
    wordpress_user: str | None = None
    wordpress_app_password: str | None = None
    # The Drive folder a screenshot of their channel goes into.
    clients_drive_folder: str | None = None
    # The address Summit Pay's invoices arrive from. Every Gmail search RYTE
    # makes is pinned to it, so it is the boundary of what he can read rather
    # than a convenience.
    gmail_invoice_sender: str | None = None
    # Whoever signed contracts arrive from by email, if anybody. Not PandaDoc:
    # on this account it does not email the signed PDF - "we have to download
    # it on pandadoc" - so this is blank unless contracts reach an inbox some
    # other way.
    gmail_contract_sender: str | None = None
    #: Who the bank's "New Chargeback Notification" emails come from, for
    #: checking each dispute alert against them. Blank: not checked.
    gmail_chargeback_sender: str | None = None
    # RingCentral, read-only: Faith's texts with the agents, so RYTE can draft
    # replies the way she writes them and ping Franklin with them. An app on
    # the JWT auth flow with Read Messages and Read Accounts, and a JWT made by
    # an admin. The extension is Faith's number or name, and the only one read.
    ringcentral_client_id: str | None = None
    ringcentral_client_secret: str | None = None
    ringcentral_jwt: str | None = None
    ringcentral_extension: str | None = None
    # Where the suggested replies go. Falls back to the board channel.
    ringcentral_channel_id: str | None = None
    # A second screen: the same cards again in the team's server, with nobody
    # tagged. Franklin's own channel keeps its mention.
    ringcentral_shared_channel_id: str | None = None
    # Ryte The Goat: every channel RYTE talks in, copied into a twin in
    # Franklin's own server - "original:copy" pairs of channel ids.
    discord_copies: str | None = None
    # Tag people in the copies only; the originals still show "@Luna" but
    # notify nobody.
    discord_tag_in_copies_only: bool = False
    # Where RYTE's own announcements are copied - "Updating myself", "is
    # live" - instead of the twin of the channel they are posted in.
    discord_announce_copy_channel_id: str | None = None
    # Where the clear-outs and the quiet run are copied - Channel Deletion -
    # whichever channel they were started in.
    discord_clearout_copy_channel_id: str | None = None
    # Names, comma-separated, of colleagues who text into the line - never an
    # agent waiting on a reply. The line's own owner is always one.
    ringcentral_team: str | None = None
    # The number Faith texts from. Worked out from what the line sends when
    # blank - it is the one nearly everything goes out from.
    ringcentral_faith_number: str | None = None
    # The Google Doc the segment copy goes into, a tab per agent —
    # "YOUTUBE LINKS FOR WEBSITE POSTING". Its link or its id. Needs the
    # documents scope on the token, which Sheets and Drive do not cover.
    segments_doc_id: str | None = None
    # What a blacklisted client is tagged in GHL. Spelling matters more
    # than it looks: a tag that differs by a capital is a second tag that
    # nobody's filters or workflows are watching.
    ghl_blacklist_tag: str = "blacklisted"
    # The chargeback tracker. A native Google Sheet — an .xlsx sitting in
    # Drive looks identical in the browser and the Sheets API cannot write
    # to it at all.
    tracker_sheet_id: str | None = None
    # The invoices arrive at a different Google account than the one that owns
    # the sheets, and a refresh token belongs to one account. Same OAuth
    # client - that is the app rather than the person - and a second token
    # minted while signed in as whoever gets the invoices. Left blank, Gmail
    # uses the same token as everything else.
    gmail_refresh_token: str | None = None
    # And its own OAuth client, when the token was minted against a different
    # one. The project has several - Ryte, Ryte Leads - and a token belongs to
    # the client it was minted under as much as to the account. Blank, and
    # Gmail uses the client everything else does.
    gmail_client_id: str | None = None
    gmail_client_secret: str | None = None

    def require(self, *names: str) -> None:
        missing = [n for n in names if not getattr(self, n)]
        if missing:
            env_names = ", ".join(n.upper() for n in missing)
            raise ConfigError(
                f"Missing required environment variable(s): {env_names}. "
                "Copy .env.example to .env and fill them in."
            )


@dataclass
class Config:
    brand: BrandConfig
    post: PostConfig
    schedule: ScheduleConfig
    cover: CoverConfig
    copy: CopyConfig
    discord: DiscordConfig
    secrets: Secrets = field(default_factory=Secrets)
    path: Path | None = None


def _id_list(raw: str | None) -> tuple[str, ...]:
    """Parse a comma-separated list of Discord snowflake ids from the env."""
    if not raw:
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def load_config(path: Path | None = None, *, load_env: bool = True) -> Config:
    """Load `config/wilbyte.toml` plus `.env` secrets."""
    config_path = path or DEFAULT_CONFIG_PATH
    if not config_path.exists():
        raise ConfigError(f"Config file not found: {config_path}")

    with config_path.open("rb") as fh:
        raw = tomllib.load(fh)

    if load_env:
        load_dotenv(REPO_ROOT / ".env")

    try:
        return Config(
            brand=BrandConfig(**raw["brand"]),
            post=PostConfig(**raw["post"]),
            schedule=ScheduleConfig(**raw["schedule"]),
            cover=CoverConfig(**raw["cover"]),
            copy=CopyConfig(**raw["copy"]),
            discord=DiscordConfig(**raw["discord"]),
            secrets=Secrets(
                anthropic_api_key=_env("ANTHROPIC_API_KEY"),
                ghl_api_token=_env("GHL_API_TOKEN"),
                ghl_location_id=_env("GHL_LOCATION_ID"),
                ghl_blog_id=_env("GHL_BLOG_ID"),
                ghl_author_id=_env("GHL_AUTHOR_ID"),
                ghl_category_id=_env("GHL_CATEGORY_ID"),
                discord_bot_token=_env("DISCORD_BOT_TOKEN"),
                discord_guild_id=_env("DISCORD_GUILD_ID"),
                discord_channel_ids=_id_list(_env("DISCORD_CHANNEL_IDS")),
                discord_role_ids=_id_list(_env("DISCORD_ROLE_IDS")),
                discord_watch_channel_ids=_id_list(_env("DISCORD_WATCH_CHANNEL_IDS")),
                discord_post_channel_id=_env("DISCORD_POST_CHANNEL_ID"),
                discord_recordings_channel_id=_env("DISCORD_RECORDINGS_CHANNEL_ID"),
                recordings_autofile=(_env("RECORDINGS_AUTOFILE") or "").strip().lower()
                in ("1", "true", "yes"),
                notion_sop_page_id=_env("NOTION_SOP_PAGE_ID"),
                notion_library_page_id=_env("NOTION_LIBRARY_PAGE_ID"),
                discord_sop_channel_ids=_id_list(_env("DISCORD_SOP_CHANNEL_IDS")),
                trello_key=_env("TRELLO_KEY"),
                trello_token=_env("TRELLO_TOKEN"),
                trello_board_id=_env("TRELLO_BOARD_ID"),
                trello_auto=(_env("TRELLO_AUTO") or "").strip().lower()
                in ("1", "true", "yes"),
                trello_agents_auto=(_env("TRELLO_AGENTS_AUTO") or "").strip().lower()
                in ("1", "true", "yes"),
                trello_tags_auto=(_env("TRELLO_TAGS_AUTO") or "").strip().lower()
                in ("1", "true", "yes"),
                payments_lists_auto=(_env("PAYMENTS_LISTS_AUTO") or "").strip().lower()
                in ("1", "true", "yes"),
                discord_board_channel_id=_env("DISCORD_BOARD_CHANNEL_ID"),
                discord_notify_user_id=_env("DISCORD_NOTIFY_USER_ID"),
                notion_token=_env("NOTION_TOKEN"),
                notion_recordings_page_id=_env("NOTION_RECORDINGS_PAGE_ID"),
                notion_cover_url=_env("NOTION_COVER_URL"),
                notion_icon_url=_env("NOTION_ICON_URL"),
                notion_icon_emoji=_env("NOTION_ICON_EMOJI"),
                zoom_account_id=_env("ZOOM_ACCOUNT_ID"),
                zoom_client_id=_env("ZOOM_CLIENT_ID"),
                zoom_client_secret=_env("ZOOM_CLIENT_SECRET"),
                fathom_api_key=_env("FATHOM_API_KEY"),
                google_client_id=_env("GOOGLE_CLIENT_ID"),
                google_client_secret=_env("GOOGLE_CLIENT_SECRET"),
                google_refresh_token=_env("GOOGLE_REFRESH_TOKEN"),
                levinson_sheet_id=_env("LEVINSON_SHEET_ID"),
                levinson_optin_sheet_id=_env("LEVINSON_OPTIN_SHEET_ID"),
                levinson_tag=_env("LEVINSON_TAG") or "levison leads",
                discord_payment_channel_id=_env("DISCORD_PAYMENT_CHANNEL_ID"),
                discord_zelle_channel_id=_env("DISCORD_ZELLE_CHANNEL_ID"),
                discord_lead_request_channel_id=_env("DISCORD_LEAD_REQUEST_CHANNEL_ID") or "1481313804640981157",
                discord_dispute_channel_id=_env("DISCORD_DISPUTE_CHANNEL_ID"),
                discord_chargeback_channel_id=_env("DISCORD_CHARGEBACK_CHANNEL_ID"),
                discord_clients_guild_id=_env("DISCORD_CLIENTS_GUILD_ID"),
                discord_sales_channel_id=_env("DISCORD_SALES_CHANNEL_ID"),
                discord_left_channel_id=_env("DISCORD_LEFT_CHANNEL_ID") or "1552802072330772611",
                discord_left_tag_user_id=_env("DISCORD_LEFT_TAG_USER_ID"),
                clients_sheet_link=_env("CLIENTS_SHEET_LINK"),
                payra_api_token=_env("PAYRA_API_TOKEN"),
                payra_site_id=_env("PAYRA_SITE_ID"),
                pandadoc_api_key=_env("PANDADOC_API_KEY"),
                healthcheck_url=_env("HEALTHCHECK_URL"),
                hub_api_url=_env("HUB_API_URL"),
                hub_api_token=_env("HUB_API_TOKEN"),
                discord_setup_guild_id=_env("DISCORD_SETUP_GUILD_ID"),
                discord_talk_guild_id=_env("DISCORD_TALK_GUILD_ID"),
                order_gavel_user_ids=_env("ORDER_GAVEL_USER_IDS"),
                order_fresh_list=_env("ORDER_FRESH_LIST"),
                order_aged_list=_env("ORDER_AGED_LIST"),
                trello_franklin=_env("TRELLO_FRANKLIN"),
                youtube_channel_id=_env("YOUTUBE_CHANNEL_ID"),
                wordpress_url=_env("WORDPRESS_URL"),
                wordpress_user=_env("WORDPRESS_USER"),
                wordpress_app_password=_env("WORDPRESS_APP_PASSWORD"),
                clients_drive_folder=_env("CLIENTS_DRIVE_FOLDER"),
                gmail_invoice_sender=_env("GMAIL_INVOICE_SENDER"),
                gmail_contract_sender=_env("GMAIL_CONTRACT_SENDER"),
                gmail_chargeback_sender=_env("GMAIL_CHARGEBACK_SENDER"),
                ringcentral_client_id=_env("RINGCENTRAL_CLIENT_ID"),
                ringcentral_client_secret=_env("RINGCENTRAL_CLIENT_SECRET"),
                ringcentral_jwt=_env("RINGCENTRAL_JWT"),
                ringcentral_extension=_env("RINGCENTRAL_EXTENSION"),
                ringcentral_channel_id=_env("RINGCENTRAL_CHANNEL_ID"),
                ringcentral_shared_channel_id=_env("RINGCENTRAL_SHARED_CHANNEL_ID"),
                discord_copies=_env("DISCORD_COPIES"),
                discord_tag_in_copies_only=(_env("DISCORD_TAG_IN_COPIES_ONLY") or "").strip().lower()
                in ("1", "true", "yes"),
                discord_announce_copy_channel_id=_env("DISCORD_ANNOUNCE_COPY_CHANNEL_ID"),
                discord_clearout_copy_channel_id=_env("DISCORD_CLEAROUT_COPY_CHANNEL_ID"),
                ringcentral_team=_env("RINGCENTRAL_TEAM"),
                ringcentral_faith_number=_env("RINGCENTRAL_FAITH_NUMBER"),
                segments_doc_id=_env("SEGMENTS_DOC_ID"),
                ghl_blacklist_tag=_env("GHL_BLACKLIST_TAG") or "blacklisted",
                tracker_sheet_id=_env("TRACKER_SHEET_ID"),
                gmail_refresh_token=_env("GMAIL_REFRESH_TOKEN"),
                gmail_client_id=_env("GMAIL_CLIENT_ID"),
                gmail_client_secret=_env("GMAIL_CLIENT_SECRET"),
            ),
            path=config_path,
        )
    except (KeyError, TypeError) as exc:
        raise ConfigError(f"Malformed config in {config_path}: {exc}") from exc
