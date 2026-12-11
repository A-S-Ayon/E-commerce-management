from pydantic import BaseModel, Field, FiniteFloat

class CategoryOut(BaseModel):
    id: int
    name: str

class ProductOut(BaseModel):
    id: int
    name: str
    description: str | None
    price: float
    image_url: str | None
    category_id: int
    category_name: str
    stock: int


class ProductCreate(BaseModel):
    category_id: int
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    price: FiniteFloat = Field(gt=0, le=9_999_999_999.99)
    image_url: str | None = None

class ProductUpdate(ProductCreate):
    is_active: bool = True

class StockUpdate(BaseModel):
    quantity: int = Field(ge=0, le=2_147_483_647)