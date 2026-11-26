"""Staff accounts (admin portal logins) of a cooperative.

Roles: "admin" (everything, including managing staff and deleting farmers) and "supervisor"
(daily operations). Only admins manage staff. Safety rules: nobody can lock themselves out, a
cooperative always keeps at least one active admin, and staff with recorded activity are
deactivated instead of deleted so audit trails keep their names.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models, schemas
from app.account_rules import (
    active_admin_count, admin_activity_count, check_password_strength, clean_email, clean_username, require_text,
)
from app.database import get_db
from app.security import (
    account_throttle_key, clear_account_lockouts, get_current_admin, get_current_manager, hash_password, verify_password,
)

router = APIRouter(prefix="/users", tags=["Staff Users"])


def _response(db: Session, user: models.AdminUser, me: models.AdminUser) -> schemas.AdminUserResponse:
    resp = schemas.AdminUserResponse.model_validate(user)
    resp.is_self = user.id == me.id
    resp.activity_count = admin_activity_count(db, user.id)
    return resp


def _own_user(db: Session, me: models.AdminUser, user_id: int) -> models.AdminUser:
    user = db.query(models.AdminUser).filter(
        models.AdminUser.id == user_id, models.AdminUser.cooperative_id == me.cooperative_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


def _ensure_unique(db: Session, username: str = None, email: str = None, exclude_id: int = None) -> None:
    """Usernames and emails are unique across the whole system (database constraint), case-insensitively."""
    for column, value, label in ((models.AdminUser.username, username, "Username"), (models.AdminUser.email, email, "Email")):
        if value is None:
            continue
        query = db.query(models.AdminUser.id).filter(func.lower(column) == value.lower())
        if exclude_id is not None:
            query = query.filter(models.AdminUser.id != exclude_id)
        if query.first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{label} '{value}' is already in use.")


def _keeps_an_admin(db: Session, user: models.AdminUser, action: str) -> None:
    if user.role == "admin" and user.is_active and active_admin_count(db, user.cooperative_id, exclude_id=user.id) == 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"Cannot {action} the only active administrator. Make another user an administrator first.")


@router.get("", response_model=List[schemas.AdminUserResponse])
def list_users(me: models.AdminUser = Depends(get_current_manager), db: Session = Depends(get_db)):
    users = db.query(models.AdminUser).filter(models.AdminUser.cooperative_id == me.cooperative_id).order_by(
        models.AdminUser.is_active.desc(), models.AdminUser.full_name).all()
    return [_response(db, u, me) for u in users]


@router.post("", response_model=schemas.AdminUserResponse, status_code=status.HTTP_201_CREATED)
def create_user(data: schemas.AdminUserCreate, me: models.AdminUser = Depends(get_current_manager),
                db: Session = Depends(get_db)):
    username = clean_username(data.username)
    email = clean_email(data.email)
    full_name = require_text(data.full_name, "Full name", 150)
    check_password_strength(data.password, username)
    _ensure_unique(db, username=username, email=email)
    user = models.AdminUser(cooperative_id=me.cooperative_id, username=username, email=email, full_name=full_name,
                            role=data.role, password_hash=hash_password(data.password), is_active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return _response(db, user, me)


@router.put("/me/password")
def change_my_password(data: schemas.PasswordChange, me: models.AdminUser = Depends(get_current_admin),
                       db: Session = Depends(get_db)):
    """Any staff member can change their own password (the current one is required)."""
    if not verify_password(data.current_password, me.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    if data.new_password == data.current_password:
        raise HTTPException(status_code=422, detail="The new password must be different from the current one.")
    check_password_strength(data.new_password, me.username)
    me.password_hash = hash_password(data.new_password)
    db.commit()
    return {"message": "Password changed."}


@router.put("/{user_id}", response_model=schemas.AdminUserResponse)
def update_user(user_id: int, data: schemas.AdminUserUpdate, me: models.AdminUser = Depends(get_current_manager),
                db: Session = Depends(get_db)):
    user = _own_user(db, me, user_id)
    if user.id == me.id and (data.is_active is False or (data.role and data.role != user.role)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="You cannot deactivate yourself or change your own role. Ask another administrator.")
    if (data.is_active is False and user.is_active) or (data.role == "supervisor" and user.role == "admin"):
        _keeps_an_admin(db, user, "deactivate or demote")
    if data.full_name is not None:
        user.full_name = require_text(data.full_name, "Full name", 150)
    if data.email is not None:
        email = clean_email(data.email)
        _ensure_unique(db, email=email, exclude_id=user.id)
        user.email = email
    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active  # takes effect on the user's next request (sessions are re-checked)
    db.commit()
    db.refresh(user)
    return _response(db, user, me)


@router.post("/{user_id}/reset-password")
def reset_user_password(user_id: int, data: schemas.PasswordReset, me: models.AdminUser = Depends(get_current_manager),
                        db: Session = Depends(get_db)):
    """Sets a new password for another staff member (forgotten password) and lifts any login lockout."""
    user = _own_user(db, me, user_id)
    if user.id == me.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Use 'Change my password' for your own account.")
    check_password_strength(data.new_password, user.username)
    user.password_hash = hash_password(data.new_password)
    db.commit()
    code = user.cooperative.code if user.cooperative else ""
    clear_account_lockouts(*account_throttle_key("admin", user.id))
    for ident in (user.username, user.email):
        clear_account_lockouts("admin", code, ident)
    return {"message": f"Password reset for {user.full_name} ({user.username})."}


@router.delete("/{user_id}")
def delete_user(user_id: int, me: models.AdminUser = Depends(get_current_manager), db: Session = Depends(get_db)):
    """Deletes a staff account created by mistake. Accounts named in any record are deactivated instead."""
    user = _own_user(db, me, user_id)
    if user.id == me.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You cannot delete your own account.")
    _keeps_an_admin(db, user, "delete")
    activity = admin_activity_count(db, user.id)
    if activity:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"{user.username} appears in {activity} record(s) (milk entries, bills, SMS...). "
                                   "Deactivate the account instead so the history keeps the name.")
    label = f"{user.full_name} ({user.username})"
    db.delete(user)
    db.commit()
    return {"message": f"Deleted {label}."}
