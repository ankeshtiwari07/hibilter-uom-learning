from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "dev"
    app_name: str = "UoM Learning"
    database_url: str = "postgresql+asyncpg://uom:uom@db:5432/uom"
    redis_url: str = "redis://redis:6379/0"
    jwt_secret: str = "change-me-in-production-please-32b"
    jwt_ttl_minutes: int = 60 * 8
    cookie_secure: bool = False
    cors_origins: str = ""

    anthropic_api_key: str | None = None
    event_update_hold_min: int = 10  # automatic date/time update waits this long after the last edit
    newsletter_auto_send: bool = True  # weekly drafts go out on their own after the hold below
    newsletter_auto_hold_min: int = 120  # time to review/edit/discard the drafts before they send
    newsletter_min_articles: int = 3  # below this the draft is held for a human instead of sending
    newsletter_anthropic_key: str | None = None  # separate key for the weekly brief; always calls api.anthropic.com directly
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "low"
    llm_timeout_s: float = 20.0
    evaluation_engine: str = "auto"  # auto | claude | rubric

    media_dir: str = "/data/media"
    assets_dir: str = "/app/assets"
    fal_key: str | None = None

    login_rate_per_min: int = 10

    # Outgoing email (webinar updates + newsletter). Hostinger: smtp.hostinger.com, port 465 (SSL).
    smtp_host: str | None = None
    smtp_port: int = 465
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = False  # True for port 587
    mail_from_email: str | None = None  # defaults to smtp_user
    mail_from_name: str = "Hibilter IT Systems & TuQuant"
    mail_reply_to: str | None = None
    mail_rate_per_min: int = 20
    owner_notify_email: str | None = None  # gets "newsletter drafts ready" notices
    public_base_url: str = "https://learn.34-14-150-134.sslip.io"
    newsletter_llm_model: str = "claude-sonnet-5-5"
    newsletter_weekday: int = 0  # Monday
    newsletter_hour_utc: int = 4  # 08:00 Mauritius / 09:30 India
    # Agent outreach (universities + companies asked to circulate the webinar invitation)
    outreach_from_name: str = "Sagar Yalgi"
    outreach_reply_to: str | None = None  # set OUTREACH_REPLY_TO in deploy/.env
    # Outreach sends from Sagar's own mailbox (Hostinger). Unset → falls back to the main SMTP account.
    outreach_smtp_user: str | None = None
    outreach_smtp_password: str | None = None
    outreach_daily_cap: int = 150  # outreach emails per UTC day
    outreach_link_base: str | None = None  # e.g. https://www.hibilter.com — public links/images in outreach mail (IP-style sslip.io links are rejected as spam); needs the /webinar redirects + /assets/webinar/ images on that site
    outreach_min_gap_s: int = 120  # at least this long between outreach emails (+ up to 60 s jitter) — Hostinger flags bursts as spam
    outreach_report_hour_utc: int = 13  # daily report ~18:30 IST
    outreach_report_to: str | None = None  # defaults to owner_notify_email
    imap_host: str = "imap.hostinger.com"
    imap_port: int = 993


@lru_cache
def get_settings() -> Settings:
    return Settings()
