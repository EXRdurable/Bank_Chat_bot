"""SQLAlchemy models for users, chat logs, tickets, transactions, and policies."""

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from database import Base


class User(Base):
    """Registered banking user with a basic account profile."""
    __tablename__ = "Users"

    user_id = Column(Integer, primary_key=True, index=True)
    user_name = Column(String(100), unique=True, index=True, nullable=False)
    first_name = Column(String(100))
    last_name = Column(String(100))
    phone = Column(String(20))
    email = Column(String(150), unique=True, index=True)
    status = Column(String(20), default="active")
    password = Column(String(255), nullable=False)
    account_number = Column(String(20), unique=True, index=True)
    account_balance = Column(Float, default=0.0)
    card_no = Column(String(20))
    created_at = Column(DateTime, server_default=func.now())

    transactions = relationship("Transaction", back_populates="user")
    chatbot_logs = relationship("ChatbotLog", back_populates="user")
    support_tickets = relationship("SupportTicket", back_populates="user")


class ChatbotLog(Base):
    """Stores each user message together with the assistant reply."""
    __tablename__ = "Chatbot_logs"

    logs_id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("Users.user_id"), nullable=False)
    time = Column(DateTime, server_default=func.now())
    user_input = Column(Text)
    chatbot_answer = Column(Text)

    user = relationship("User", back_populates="chatbot_logs")
    transactions = relationship("Transaction", back_populates="log")
    support_tickets = relationship("SupportTicket", back_populates="log")


class Transaction(Base):
    """Represents debit and credit activity linked to a user account."""
    __tablename__ = "Transactions"

    transaction_id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("Users.user_id"), nullable=False)
    logs_id = Column(Integer, ForeignKey("Chatbot_logs.logs_id"), nullable=True)
    transaction_type = Column(String(50))
    transaction_to = Column(String(100))
    transaction_time = Column(DateTime, server_default=func.now())
    transaction_amount = Column(Float)
    transaction_description = Column(Text)

    user = relationship("User", back_populates="transactions")
    log = relationship("ChatbotLog", back_populates="transactions")


class SupportTicket(Base):
    """Tracks support issues opened directly or through chat confirmation."""
    __tablename__ = "Support_tickets"

    ticket_id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("Users.user_id"), nullable=False)
    logs_id = Column(Integer, ForeignKey("Chatbot_logs.logs_id"), nullable=True)
    ticket_type = Column(String(50))
    ticket_description = Column(Text)
    ticket_status = Column(String(30), default="open")

    user = relationship("User", back_populates="support_tickets")
    log = relationship("ChatbotLog", back_populates="support_tickets")


class BankPolicy(Base):
    """Structured bank policy record used by the policy-answering flow."""
    __tablename__ = "Bank_Policies"

    sn = Column(Integer, primary_key=True, index=True)
    policy_type = Column(String(100))
    policy_topic = Column(String(100))
    policy_description = Column(Text)
