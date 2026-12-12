import io
import os
import time
from typing import Tuple
from dotenv import load_dotenv
from pypdf import PdfReader
from google import genai
from google.genai import types
from google.genai.errors import APIError
from app.schemas import ExtractedInvoice

load_dotenv()

PROMPT = """
Extract all invoice details from this document.
- Return null for any field that is missing or unclear. Do NOT guess or invent values.
- Extract every line item with its description, quantity, unit_price, and amount.
- Extract subtotal, tax, and total as numbers (no currency symbols).
"""

FALLBACK_MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
]


def _generate_with_fallback(
    client: genai.Client,
    contents: list,
    config: types.GenerateContentConfig,
) -> Tuple[object, str]:
    last_error = None
    for model_name in FALLBACK_MODELS:
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
                return response, model_name
            except APIError as e:
                last_error = e
                code = getattr(e, "code", None)
                if code in (429, 503):
                    time.sleep(1 + attempt)  # 1s, then 2s before failing over
                    continue
                if code in (400, 404):
                    break  # skip unsupported/unavailable model immediately
                raise
    raise RuntimeError(f"All Gemini fallback models failed: {last_error}")


def extract_invoice_from_bytes(
    file_bytes: bytes,
    filename: str
) -> Tuple[ExtractedInvoice, str]:
    """
    Reads a PDF or image and returns:
    1. ExtractedInvoice (the structured data)
    2. method_used (a note for our audit trace: Text vs. Vision/OCR + model)
    """
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    lower_name = filename.lower()

    # 1. If it's a PDF, try reading normal text first (fast & cheap)
    extracted_text = ""
    if lower_name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            extracted_text = "\n".join(
                page.extract_text() or "" for page in reader.pages
            ).strip()
        except Exception:
            extracted_text = ""

    # 2. Decide: use extracted text, OR fall back to Gemini Vision (for scans/images)
    if len(extracted_text) >= 50:
        method_used = "PDF Text Extraction (pypdf + Gemini)"
        contents = [PROMPT, f"Invoice Text:\n{extracted_text}"]
    else:
        method_used = "Vision/OCR Fallback (Gemini Multimodal)"
        mime_type = "application/pdf"
        if lower_name.endswith(".png"):
            mime_type = "image/png"
        elif lower_name.endswith((".jpg", ".jpeg")):
            mime_type = "image/jpeg"

        contents = [
            PROMPT,
            types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
        ]

    # 3. Call Gemini with retry + model fallback and enforce our Pydantic schema
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=ExtractedInvoice,
        temperature=0.0,
    )
    response, used_model = _generate_with_fallback(client, contents, config)

    invoice = ExtractedInvoice.model_validate_json(response.text)
    return invoice, f"{method_used} [{used_model}]"
