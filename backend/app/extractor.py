"""Read a PDF with Claude and return what the document says, with a quote and page for each field.

The model only reports what it sees. Deciding what gets saved is done by app.validation.accept(),
in plain code, so it can be tested without the model.
"""

import base64
import logging
import time
from enum import Enum
from typing import Protocol

from pydantic import BaseModel, Field

from app import config

log = logging.getLogger("orders.extractor")


class Confidence(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class Role(str, Enum):
    ordering = "ordering"
    referring = "referring"
    other = "other"
    unknown = "unknown"


class FieldName(str, Enum):
    patient_first_name = "patient_first_name"
    patient_last_name = "patient_last_name"
    patient_dob = "patient_dob"
    provider_name = "provider_name"
    provider_npi = "provider_npi"


class DateOrder(str, Enum):
    month_first = "month_first"
    day_first = "day_first"
    unknown = "unknown"


# No patient data in descriptions or enums: the schema itself is cached by the API.
class FieldReading(BaseModel):
    value: str | None = Field(description="The value exactly as printed, or null if not present or not legible.")
    quote: str | None = Field(description="Short verbatim text from the document that contains the value.")
    page: int = Field(description="1-based page number of the quote; 0 if there is no quote.")
    confidence: Confidence


class Extraction(BaseModel):
    is_order: bool = Field(
        description="True only if the document contains an order or prescription for equipment or supplies."
    )
    patient_first_name: FieldReading
    patient_last_name: FieldReading
    patient_dob: FieldReading = Field(description="value as YYYY-MM-DD; quote as printed.")
    provider_name: FieldReading = Field(description="The ordering/prescribing provider's name, as printed.")
    provider_npi: FieldReading = Field(description="The ordering provider's 10-digit NPI, digits only.")
    provider_role: Role = Field(description="Role the document gives the person in provider_name.")
    npi_role: Role = Field(description="Role of the person the NPI is printed for.")
    provider_label: str | None = Field(description="The label printed next to the provider's name.")
    # An enum, so the model can only name real fields (a free-text "dob" would silently match nothing).
    conflicts: list[FieldName] = Field(description="Fields for which the document shows two different values.")
    date_order: DateOrder


SYSTEM_PROMPT = """You read faxed durable medical equipment (DME) orders for data entry. A wrong value causes a \
denied claim, so report only what is printed.

Rules:
- Extract the patient's first name, last name and date of birth, and the ordering provider's name and NPI.
- If a field is not present or not legible, set value to null. Never infer, complete or correct a value.
- For each value give a short verbatim quote from the document that contains it, and its 1-based page number.
- The ordering provider is the practitioner who prescribes and signs the order (often labeled Prescriber, \
Ordering Physician, or Treating Practitioner). A referring physician, primary care physician, or the person who \
wrote a clinical note is not the ordering provider unless the document also names them as the prescriber.
- provider_role: the role the document gives the named provider. npi_role: "ordering" only if the NPI is printed \
in the ordering provider's own labeled block; "unknown" if unclear.
- is_order: true only if the document contains an order or prescription for equipment or supplies. A visit \
summary alone is not an order.
- patient_dob value as YYYY-MM-DD, reading numeric dates month first; quote it exactly as printed.
- date_order: "month_first" or "day_first" only if some date in the document has a number over 12 that settles \
it; otherwise "unknown".
- conflicts: list a field name if the document gives two different values for it.
- Pages may be blank, rotated or noisy. Do not explain your reasoning; just fill in the fields."""


class ExtractionFailed(Exception):
    def __init__(self, code: str, message: str, retryable: bool):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


class Extractor(Protocol):
    def extract(self, pdf: bytes) -> Extraction: ...


class ClaudeExtractor:
    def __init__(self, client=None):
        import anthropic

        # No SDK retries: one upload is one model call, and the caller can retry a 502.
        self.client = client or anthropic.Anthropic(
            api_key=config.ANTHROPIC_API_KEY, timeout=config.LLM_TIMEOUT_S, max_retries=0
        )
        self.model = config.CLAUDE_MODEL

    def extract(self, pdf: bytes) -> Extraction:
        import anthropic

        started = time.monotonic()
        try:
            resp = self.client.messages.parse(
                model=self.model,
                max_tokens=16000,  # thinking is on by default and counts toward this
                system=SYSTEM_PROMPT,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "document",
                                "source": {
                                    "type": "base64",
                                    "media_type": "application/pdf",
                                    "data": base64.standard_b64encode(pdf).decode("ascii"),
                                },
                            },
                            {"type": "text", "text": "Extract the order fields from this document."},
                        ],
                    }
                ],
                output_format=Extraction,
            )
        # Error messages carry the exception type only, never document text.
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError,
                anthropic.BadRequestError) as e:
            raise ExtractionFailed("extraction_unavailable",
                                   f"Extraction request rejected: service configuration or unsupported document "
                                   f"({type(e).__name__})", retryable=False) from e
        except anthropic.APIError as e:  # timeouts, connection errors, 429/5xx, and anything else from the SDK
            raise ExtractionFailed("extraction_failed", f"Extraction service error ({type(e).__name__})",
                                   retryable=True) from e
        except ValueError as e:  # structured output failed Pydantic validation
            raise ExtractionFailed("extraction_failed", "Extraction returned invalid output", retryable=True) from e
        log.info("extraction stop_reason=%s seconds=%.1f", resp.stop_reason, time.monotonic() - started)
        if resp.stop_reason == "refusal":
            raise ExtractionFailed("extraction_refused", "The model declined to read this document", retryable=False)
        if resp.parsed_output is None:  # e.g. max_tokens
            raise ExtractionFailed("extraction_failed", f"Extraction incomplete ({resp.stop_reason})", retryable=True)
        return resp.parsed_output


def get_extractor() -> Extractor:
    if not config.ANTHROPIC_API_KEY:
        raise ExtractionFailed("extraction_unavailable", "Extraction is not configured (no API key)", retryable=False)
    return ClaudeExtractor()
