"""Generate safe, local guidance metadata for an analyzed complaint."""

from collections.abc import Iterable


def calculate_document_readiness(
    required_documents: Iterable[str],
    checked_items: Iterable[int],
    document_count: int,
) -> dict:
    checked = {int(index) for index in checked_items if 0 <= int(index) < document_count}
    required = list(required_documents)
    return {
        "checked": len(checked),
        "total": len(required),
        "percentage": round((len(checked) / len(required) * 100) if required else 0),
        "remaining": [
            required[index]
            for index in range(len(required))
            if index not in checked
        ],
    }


def get_priority(issue_type: str, complaint: str) -> dict[str, str]:
    text = complaint.casefold()
    urgent_terms = (
        "danger",
        "electric shock",
        "gas leak",
        "smoke",
        "fire",
        "no gas",
        "no electricity",
        "outage",
    )
    if any(term in text for term in urgent_terms):
        return {
            "level": "urgent",
            "label": "Safety priority",
            "guidance": "If this involves immediate danger, contact emergency services or use the provider's official emergency channel.",
        }
    if issue_type in {"wrong_bill", "service_interruption"}:
        return {
            "level": "high",
            "label": "Act promptly",
            "guidance": "Keep dates, bills, photographs, and acknowledgement details together.",
        }
    return {
        "level": "normal",
        "label": "Standard follow-up",
        "guidance": "Prepare the record and follow the suggested review interval.",
    }
