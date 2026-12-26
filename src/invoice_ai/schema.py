"""The shape of an invoice. The model must answer in exactly this structure."""

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str | None
    quantity: float | None
    unit_price: float | None
    amount: float | None = Field(description="Line total exactly as printed")


class Invoice(BaseModel):
    supplier_name: str | None = Field(description="The company that issued the invoice")
    invoice_number: str | None
    invoice_date: str | None = Field(description="YYYY-MM-DD")
    due_date: str | None = Field(description="YYYY-MM-DD")
    currency: str | None = Field(description="Three-letter ISO code, for example INR")
    line_items: list[LineItem]
    subtotal: float | None = Field(description="Total before tax, exactly as printed")
    tax_rate_percent: float | None
    tax_amount: float | None
    total: float | None = Field(description="Final amount due, exactly as printed")
    uncertain_fields: list[str] = Field(
        description="Names of fields that are printed but hard to read. Empty if all are clear."
    )


class Issue(BaseModel):
    code: str
    message: str
