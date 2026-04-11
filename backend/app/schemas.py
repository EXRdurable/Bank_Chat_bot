from typing import Literal

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    username: str
    password: str = Field(min_length=6)
    first_name: str
    last_name: str
    email: str
    phone: str


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = 'bearer'


class UserResponse(BaseModel):
    id: int
    username: str
    user_name: str
    first_name: str
    last_name: str
    email: str
    phone: str
    account_number: str
    balance: float
    account_balance: float
    has_pin: bool
    role: str
    is_active: bool


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=6)


class ChangePinRequest(BaseModel):
    current_pin: str | None = None
    new_pin: str = Field(pattern=r'^\d{4}$')


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None
    request_id: str | None = None


class ChatResponse(BaseModel):
    response: str
    intent: str
    data: dict | None = None


class TicketBase(BaseModel):
    user_id: int
    ticket_type: str
    status: Literal['open', 'in_progress', 'resolved']
    description: str
    logs_id: str | None = None
    conversation_id: str | None = None
    resolved_at: str | None = None


class TicketCreate(TicketBase):
    pass


class TicketUpdate(TicketBase):
    pass


class TicketResponse(TicketBase):
    ticket_id: int
    created_at: str
    updated_at: str


class PolicyBase(BaseModel):
    policy_type: str
    policy_topic: str
    policy_description: str


class PolicyCreate(PolicyBase):
    pass


class PolicyUpdate(PolicyBase):
    pass


class PolicyResponse(PolicyBase):
    sn: int


class AdminUserUpdate(BaseModel):
    is_active: bool
