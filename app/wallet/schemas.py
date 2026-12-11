from pydantic import BaseModel, Field, FiniteFloat
from uuid import UUID
from datetime import datetime

class CreditRequest(BaseModel):
    user_id: UUID
    amount: FiniteFloat = Field(le=9_999_999_999.99)

class WalletOut(BaseModel):
    id: int
    user_id: str
    balance: float

class TransactionOut(BaseModel):
    id: int
    amount: float
    type: str
    created_at: datetime