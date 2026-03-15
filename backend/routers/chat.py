"""Chat endpoint that routes user messages into the assistant service."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from dependencies import get_current_user, get_db
from models import User
from schemas import ChatRequest, ChatResponse
from services.chatbot_service import handle_message

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Handle one chat turn for the authenticated user."""
    user_id = payload.user_id or current_user.user_id
    if user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Cannot access another user")
    result = handle_message(db, user_id, payload.message)
    return result
