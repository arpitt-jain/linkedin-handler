from enum import StrEnum


class DraftStatus(StrEnum):
    DRAFT = "Draft"
    IN_REVIEW = "In Review"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    PUBLISHED_MANUALLY = "Published Manually"
    ARCHIVED = "Archived"


class ProvenanceCategory(StrEnum):
    VERIFIED_FACT = "verified_fact"
    USER_CLAIM = "user_claim"
    AI_SUGGESTION = "ai_suggestion"


class DraftKind(StrEnum):
    POST = "post"
    COMMENT = "comment"


class ApprovalDecision(StrEnum):
    SUBMITTED_FOR_REVIEW = "submitted_for_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    RETURNED_TO_DRAFT = "returned_to_draft"
    PUBLISHED_MANUALLY = "published_manually"
    ARCHIVED = "archived"


DRAFT_STATUS_VALUES: tuple[str, ...] = tuple(status.value for status in DraftStatus)
PROVENANCE_VALUES: tuple[str, ...] = tuple(cat.value for cat in ProvenanceCategory)

ALLOWED_DRAFT_TRANSITIONS: dict[DraftStatus, frozenset[DraftStatus]] = {
    DraftStatus.DRAFT: frozenset({DraftStatus.IN_REVIEW, DraftStatus.ARCHIVED}),
    DraftStatus.IN_REVIEW: frozenset(
        {
            DraftStatus.APPROVED,
            DraftStatus.REJECTED,
            DraftStatus.DRAFT,
            DraftStatus.ARCHIVED,
        }
    ),
    DraftStatus.APPROVED: frozenset(
        {
            DraftStatus.PUBLISHED_MANUALLY,
            DraftStatus.IN_REVIEW,
            DraftStatus.ARCHIVED,
        }
    ),
    DraftStatus.REJECTED: frozenset({DraftStatus.DRAFT, DraftStatus.ARCHIVED}),
    DraftStatus.PUBLISHED_MANUALLY: frozenset({DraftStatus.ARCHIVED}),
    DraftStatus.ARCHIVED: frozenset({DraftStatus.DRAFT}),
}


def can_transition_draft_status(current: DraftStatus, target: DraftStatus) -> bool:
    """Return True if transitioning from current to target is permitted."""
    if current == target:
        return False
    return target in ALLOWED_DRAFT_TRANSITIONS[current]
