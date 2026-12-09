from dataclasses import dataclass, field
from typing import Any, Optional, Annotated
import operator

DEFAULT_EXTRACTION_SCHEMA = {
    "title": "PartnerRecord",
    "description": "Structured information about a partner company",
    "type": "object",
    "properties": {
        "company_name": {
            "type": "string",
            "description": "Official name of the partner company",
        },
        "website": {
            "type": "string",
            "description": "Primary corporate website URL",
        },
        "ceo": {
            "type": "string",
            "description": "Full name of the current Chief Executive Officer (CEO)",
        },
        "cto": {
            "type": "string",
            "description": "Full name of the current Chief Technology Officer (CTO)",
        },
        "email": {
            "type": "string",
            "description": "Official business contact email address",
        },
    },
    "required": ["company_name", "website", "ceo", "cto", "email"],
}


@dataclass(kw_only=True)
class InputState:
    """Input state defines the interface between the graph and the user."""

    directory_url: str = field(
        default="https://www.databricks.com/partners/partner-directory?itm_source=www&itm_category=partners&itm_page=partners&itm_location=body&itm_component=choose-demo&itm_offer=partner-directory"
    )
    "Databricks Partner Directory URL to scan."

    max_partners: int = field(default=10)
    "Maximum number of partners to extract and research in one batch."

    extraction_schema: dict[str, Any] = field(
        default_factory=lambda: DEFAULT_EXTRACTION_SCHEMA
    )
    "The json schema defining the 5 output columns."

    user_notes: Optional[str] = field(default=None)
    "Optional notes from the user."


@dataclass(kw_only=True)
class OverallState:
    """Internal graph state tracking the directory queue and individual company research."""

    directory_url: str = field(default="")
    max_partners: int = field(default=10)
    company: str = field(default="")
    partner_queue: list[str] = field(default_factory=list)
    all_partner_records: list[dict[str, Any]] = field(default_factory=list)

    extraction_schema: dict[str, Any] = field(
        default_factory=lambda: DEFAULT_EXTRACTION_SCHEMA
    )
    user_notes: Optional[str] = field(default=None)
    search_queries: list[str] = field(default_factory=list)
    search_results: list[dict] = field(default_factory=list)
    completed_notes: Annotated[list, operator.add] = field(default_factory=list)
    info: dict[str, Any] = field(default_factory=dict)
    is_satisfactory: bool = field(default=False)
    reflection_steps_taken: int = field(default=0)


@dataclass(kw_only=True)
class OutputState:
    """The final batch output returned to the user."""

    all_partner_records: list[dict[str, Any]]
    "List of 5-column records for every scanned partner."

    csv_path: str = field(default="databricks_partners.csv")
    "File path where the CSV output is saved."
