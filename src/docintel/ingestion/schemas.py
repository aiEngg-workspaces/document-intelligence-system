"""What we want to know about each type of document. A new document type = one class and one line in SCHEMAS."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..domain import DocType


class Classification(BaseModel):
    """What kind of document is this?"""

    doc_type: DocType
    confidence: float = Field(ge=0, le=1)


class InvoiceLine(BaseModel):
    description: str
    quantity: float
    unit_price: float
    amount: float


class Invoice(BaseModel):
    """The fields of an invoice. Copy values exactly as printed, even when they look wrong."""

    supplier: str | None = Field(None, description="The company that sent the invoice")
    invoice_number: str | None = None
    po_number: str | None = Field(None, description="Purchase order number")
    invoice_date: str | None = Field(None, description="YYYY-MM-DD")
    due_date: str | None = Field(None, description="YYYY-MM-DD")
    lines: list[InvoiceLine] = Field(default_factory=list, description="Product and service lines only, no surcharge or total")
    surcharge: float = Field(0, description="Total of any surcharge lines, 0 if none")
    total: float | None = Field(None, description="The total due as printed on the invoice. Never recalculate it")
    currency: str = "USD"


class Price(BaseModel):
    item: str
    unit: str
    price_usd: float


class Contract(BaseModel):
    """The key terms of a supplier contract."""

    supplier: str | None = Field(None, description="The party called the Supplier")
    customer: str | None = Field(None, description="The party called the Customer")
    effective_date: str | None = None
    term_months: int | None = None
    renewal_months: int | None = None
    termination_notice_days: int | None = Field(None, description="Days of notice to terminate for convenience")
    payment_days: int | None = Field(None, description="Days to pay an invoice, for example 30 for Net 30")
    liability_cap_usd: float | None = None
    governing_law: str | None = None
    prices: list[Price] = Field(default_factory=list, description="Price list rows that have a dollar price")


class Change(BaseModel):
    term: str = Field(description="What changes: 'termination_notice_days', 'payment_days', or the name of the priced item")
    old: str
    new: str = Field(description="The new value, number only")


class Amendment(BaseModel):
    """A document that changes an existing contract."""

    supplier: str | None = None
    effective_date: str | None = Field(None, description="The date the change takes effect")
    changes: list[Change] = Field(default_factory=list)


class Policy(BaseModel):
    """An internal policy."""

    title: str | None = None
    effective_from: str | None = None
    replaces: str | None = Field(None, description="The policy this one replaces, if it says so")


SCHEMAS: dict[DocType, type[BaseModel]] = {
    DocType.INVOICE: Invoice,
    DocType.CONTRACT: Contract,
    DocType.AMENDMENT: Amendment,
    DocType.POLICY: Policy,
}

# If one of these is missing or unsure, a person looks at the document.
REQUIRED: dict[DocType, list[str]] = {
    DocType.INVOICE: ["supplier", "invoice_number", "invoice_date", "total"],
    DocType.CONTRACT: ["supplier", "customer", "effective_date", "termination_notice_days", "payment_days"],
    DocType.AMENDMENT: ["supplier", "effective_date"],
}
