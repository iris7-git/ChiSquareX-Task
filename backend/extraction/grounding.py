import re
from dataclasses import dataclass

from app.domains import email_domain, is_free_email_domain, normalize_domain
from app.extraction.schema import ExtractedLead

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class GroundingResult:
    lead: ExtractedLead
    fired: list[str]  # names of the rules that changed something (goes into the trace)


def ground(lead: ExtractedLead, raw_text: str) -> GroundingResult:
    """Enforce 'no hallucination' in code: nothing survives that the input doesn't support."""
    text = raw_text.lower()
    fired: list[str] = []
    email = lead.email
    domain = lead.company_domain

    if email is not None:
        email = email.strip().strip("<>()[]\"'.,;:").lower()
        if not _EMAIL_RE.match(email):
            fired.append("email_malformed")
            email = None
        elif email not in text:
            fired.append("email_not_in_text")
            email = None

    if domain is not None:
        norm = normalize_domain(domain)
        if norm is None:
            fired.append("domain_malformed")
            domain = None
        elif is_free_email_domain(norm):
            fired.append("domain_is_free_provider")
            domain = None
        elif norm not in text:
            fired.append("domain_not_in_text")
            domain = None
        else:
            domain = norm

    if domain is None and email is not None:
        derived = email_domain(email)
        if derived and not is_free_email_domain(derived):
            domain = derived
            fired.append("domain_derived_from_email")

    # Rebuild via validation so missing_fields is recomputed.
    grounded = ExtractedLead.model_validate(
        {**lead.model_dump(), "email": email, "company_domain": domain}
    )
    return GroundingResult(grounded, fired)