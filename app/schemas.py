from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class DecisionStatus(str, Enum):
    AUTO_APPROVE = "AUTO_APPROVE"
    APPROVE_WITH_TOLERANCE_NOTE = "APPROVE_WITH_TOLERANCE_NOTE"
    HOLD_FOR_REVIEW = "HOLD_FOR_REVIEW"
    REJECT = "REJECT"


class LineItem(BaseModel):
    description: str
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: float


class ExtractedInvoice(BaseModel):
    vendor_name: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    po_number: Optional[str] = None
    currency: str = "USD"
    line_items: List[LineItem] = Field(default_factory=list)
    subtotal: Optional[float] = None
    tax: Optional[float] = 0.0
    total: Optional[float] = None


class TraceStep(BaseModel):
    step: str
    status: str
    detail: str


class DecisionResult(BaseModel):
    invoice: ExtractedInvoice
    decision: DecisionStatus
    matched_po_number: Optional[str] = None
    summary: str
    trace: List[TraceStep] = Field(default_factory=list)
    