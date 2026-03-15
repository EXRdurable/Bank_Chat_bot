"""User auth, profile, and policy-management endpoints."""

import random
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from auth import create_access_token, get_password_hash, verify_password
from dependencies import get_current_user, get_db
from models import BankPolicy, User
from schemas import (
    BankPolicyCreate,
    BankPolicyOut,
    Token,
    UserCreate,
    UserLogin,
    UserOut,
)

router = APIRouter(prefix="/users", tags=["users"])
auth_router = APIRouter(prefix="/auth", tags=["auth"])
policy_router = APIRouter(prefix="/policies", tags=["policies"])


@auth_router.post("/register", response_model=UserOut)
def register(payload: UserCreate, db: Session = Depends(get_db)):
    """Create a new user account with generated banking details."""
    existing = db.query(User).filter(User.user_name == payload.user_name).first()
    if existing:
        raise HTTPException(status_code=400, detail="Username already taken")
    if payload.email:
        email_existing = db.query(User).filter(User.email == payload.email).first()
        if email_existing:
            raise HTTPException(status_code=400, detail="Email already in use")

    account_number = f"ACC{random.randint(100000, 999999)}"
    card_no = f"4{''.join([str(random.randint(0, 9)) for _ in range(15)])}"

    try:
        hashed_password = get_password_hash(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    user = User(
        user_name=payload.user_name,
        first_name=payload.first_name,
        last_name=payload.last_name,
        phone=payload.phone,
        email=payload.email,
        status="active",
        password=hashed_password,
        account_number=account_number,
        account_balance=0.0,
        card_no=card_no,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@auth_router.post("/login", response_model=Token)
def login(payload: UserLogin, db: Session = Depends(get_db)):
    """Authenticate a user and return a bearer token."""
    user = db.query(User).filter(User.user_name == payload.user_name).first()
    try:
        valid = user and verify_password(payload.password, user.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not valid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token = create_access_token({"sub": str(user.user_id)})
    return {"access_token": token, "token_type": "bearer"}


@router.get("/me", response_model=UserOut)
def read_me(current_user: User = Depends(get_current_user)):
    """Return the signed-in user's profile."""
    return current_user


@router.get("/{user_id}", response_model=UserOut)
def read_user(user_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Return one user profile while preventing cross-account access."""
    if user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Cannot access another user")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@policy_router.post("", response_model=BankPolicyOut)
def create_policy(payload: BankPolicyCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Create a policy record that can later be used in policy Q&A."""
    policy = BankPolicy(
        policy_type=payload.policy_type,
        policy_topic=payload.policy_topic,
        policy_description=payload.policy_description,
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


@policy_router.get("", response_model=list[BankPolicyOut])
def list_policies(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """List policies in reverse creation order."""
    return db.query(BankPolicy).order_by(BankPolicy.sn.desc()).all()


@policy_router.get("/{sn}", response_model=BankPolicyOut)
def get_policy(sn: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Return one stored policy by primary key."""
    policy = db.get(BankPolicy, sn)
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    return policy


@policy_router.put("/{sn}", response_model=BankPolicyOut)
def update_policy(sn: int, payload: BankPolicyCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Update a stored policy in place."""
    policy = db.get(BankPolicy, sn)
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    policy.policy_type = payload.policy_type
    policy.policy_topic = payload.policy_topic
    policy.policy_description = payload.policy_description
    db.commit()
    db.refresh(policy)
    return policy


@policy_router.delete("/{sn}")
def delete_policy(sn: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Delete a stored policy by primary key."""
    policy = db.get(BankPolicy, sn)
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    db.delete(policy)
    db.commit()
    return {"deleted": True}
