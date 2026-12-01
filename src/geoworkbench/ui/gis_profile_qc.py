"""Shared presentation of complete profile row QC in Qt tooltips."""

from html import escape


def profile_qc_tooltip(status: str, issue: str | None) -> str:
    """Always expose the localized status; retain literal diagnostic details.

    Qt recognizes rich-text tooltips. Escape both strings before rendering
    so diagnostic text cannot introduce markup.
    """
    status_html = escape(status).replace("\n", "<br>")
    if not issue:
        return f"<p>{status_html}</p>"
    issue_html = escape(issue).replace("\n", "<br>")
    return f"<p>{status_html}</p><p>{issue_html}</p>"
