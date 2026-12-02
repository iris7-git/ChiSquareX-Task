from pydantic import BaseModel, ConfigDict, Field

# Stable machine-readable codes: the router and UI key on these, never on prose.
DNS_NXDOMAIN = "DNS_NXDOMAIN"
DNS_NO_RECORDS = "DNS_NO_RECORDS"
DNS_NULL_MX = "DNS_NULL_MX"
DNS_TIMEOUT = "DNS_TIMEOUT"
DNS_ERROR = "DNS_ERROR"
WEBSITE_TIMEOUT = "WEBSITE_TIMEOUT"
WEBSITE_DNS_ERROR = "WEBSITE_DNS_ERROR"
WEBSITE_CONNECT_ERROR = "WEBSITE_CONNECT_ERROR"
WEBSITE_TLS_ERROR = "WEBSITE_TLS_ERROR"
WEBSITE_BLOCKED_UNSAFE_TARGET = "WEBSITE_BLOCKED_UNSAFE_TARGET"
WEBSITE_TOO_MANY_REDIRECTS = "WEBSITE_TOO_MANY_REDIRECTS"
WEBSITE_HTTP_4XX = "WEBSITE_HTTP_4XX"
WEBSITE_HTTP_5XX = "WEBSITE_HTTP_5XX"
WEBSITE_ERROR = "WEBSITE_ERROR"
ENRICHMENT_INTERNAL_ERROR = "ENRICHMENT_INTERNAL_ERROR"


class EnrichmentResult(BaseModel):
    """Exactly the spec's `enrichment` object. Unchecked booleans are false, not null."""

    model_config = ConfigDict(extra="forbid")

    domain_valid: bool = False
    is_free_email: bool = False
    website_live: bool = False
    website_status_code: int | None = None
    website_title: str | None = None
    enrichment_errors: list[str] = Field(default_factory=list)