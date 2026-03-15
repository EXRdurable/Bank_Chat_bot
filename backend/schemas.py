"""Pydantic schemas for request validation and API responses."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, AliasChoices, ConfigDict, field_validator


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# User payloads
class UserBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    user_name: str = Field(validation_alias=AliasChoices("user_name", "username", "userName"))
    first_name: Optional[str] = Field(default=None, validation_alias=AliasChoices("first_name", "firstName"))
    last_name: Optional[str] = Field(default=None, validation_alias=AliasChoices("last_name", "lastName"))
    phone: Optional[str] = Field(default=None, validation_alias=AliasChoices("phone", "phoneNumber"))
    email: Optional[EmailStr] = Field(default=None, validation_alias=AliasChoices("email", "emailAddress"))
    status: Optional[str] = Field(default=None, validation_alias=AliasChoices("status", "accountStatus"))


class UserCreate(UserBase):
    password: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if len(value) < 6:
            raise ValueError("Password should have at least 6 characters.")
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be 72 bytes or fewer.")
        return value


class UserLogin(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    user_name: str = Field(validation_alias=AliasChoices("user_name", "username", "userName"))
    password: str = Field(max_length=72)


class UserOut(UserBase):
    user_id: int
    account_number: Optional[str] = None
    account_balance: float
    card_no: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ChatbotLogOut(BaseModel):
    logs_id: int
    user_id: int
    time: Optional[datetime] = None
    user_input: Optional[str] = None
    chatbot_answer: Optional[str] = None

    class Config:
        from_attributes = True


# Policy payloads
class BankPolicyBase(BaseModel):
    policy_type: str
    policy_topic: str
    policy_description: str


class BankPolicyCreate(BankPolicyBase):
    pass


class BankPolicyOut(BankPolicyBase):
    sn: int

    class Config:
        from_attributes = True


# Chat payloads
class ChatRequest(BaseModel):
    user_id: Optional[int] = None
    message: str


class ChatResponse(BaseModel):
    response: str
    intent: str
    confidence: float
    data: Optional[dict | list] = None
