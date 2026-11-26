from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app import models, schemas
from app.account_rules import is_strong_password, normalize_mobile
from app.security import account_throttle_key

# Seeded/demo passwords: logging in with one of these asks the user to change it.
KNOWN_DEFAULT_PASSWORDS = {"admin123"}
from app.security import (
    verify_password, hash_password, password_needs_rehash, create_access_token,
    get_current_user_payload, check_login_allowed, record_login_failure, clear_login_failures,
    set_session_cookie, clear_session_cookie
)

router = APIRouter(prefix="/auth", tags=["Authentication"])

@router.get("/cooperatives", response_model=list[schemas.CooperativeResponse])
def get_public_cooperatives(db: Session = Depends(get_db)):
    """Returns list of registered dairy cooperatives for login selection."""
    return db.query(models.Cooperative).all()

def _find_cooperative(db: Session, code: str):
    return db.query(models.Cooperative).filter(
        models.Cooperative.code == code.strip().upper()
    ).first()


@router.post("/admin/login", response_model=schemas.TokenResponse)
def admin_login(req: schemas.AdminLoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    """Authenticates dairy cooperative administrator."""
    ident = req.username_or_email.strip()
    client_ip = request.client.host if request.client else ""
    check_login_allowed("admin-ip", client_ip, limit=settings.LOGIN_MAX_ATTEMPTS * 4)

    coop = _find_cooperative(db, req.cooperative_code)
    admin = None
    if coop:
        # Usernames and emails are case-insensitive ("Admin" == "admin").
        admin = db.query(models.AdminUser).filter(
            models.AdminUser.cooperative_id == coop.id,
            (func.lower(models.AdminUser.username) == ident.lower()) | (func.lower(models.AdminUser.email) == ident.lower())
        ).first()

    # Lock-out is per ACCOUNT (not per client address, which a proxy header can fake), so a password
    # cannot be guessed by rotating addresses or by alternating username and email.
    throttle = account_throttle_key("admin", admin.id) if admin else ("admin", req.cooperative_code, ident)
    check_login_allowed(*throttle)

    # Single generic failure message: do not reveal which part was wrong.
    if not coop or not admin or not verify_password(req.password, admin.password_hash):
        record_login_failure(*throttle)
        record_login_failure("admin-ip", client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid cooperative code, username/email or password."
        )

    if not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is inactive. Contact system administrator."
        )

    clear_login_failures(*throttle)
    weak_password = req.password in KNOWN_DEFAULT_PASSWORDS or not is_strong_password(req.password, admin.username)
    if password_needs_rehash(admin.password_hash):
        admin.password_hash = hash_password(req.password)
        db.commit()

    token = create_access_token({
        "role": "admin",
        "user_id": admin.id,
        "cooperative_id": coop.id,
        "username": admin.username
    })
    set_session_cookie(response, token)

    return schemas.TokenResponse(
        access_token=token,
        role="admin",
        user_id=admin.id,
        name=admin.full_name,
        cooperative_id=coop.id,
        cooperative_name=coop.name,
        cooperative_code=coop.code,
        farmer_uid=None,
        language="en",
        admin_role=admin.role or "admin",
        password_change_recommended=weak_password
    )

@router.post("/farmer/login", response_model=schemas.TokenResponse)
def farmer_login(req: schemas.FarmerLoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    """Authenticates farmer using cooperative code, farmer ID/phone, and PIN."""
    ident = req.farmer_uid_or_phone.strip()
    ip_key = ("farmer-ip", request.client.host if request.client else "")
    check_login_allowed(*ip_key, limit=settings.LOGIN_MAX_ATTEMPTS * 4)

    coop = _find_cooperative(db, req.cooperative_code)
    candidates = []
    mobile = normalize_mobile(ident)
    if coop:
        # Farmer ID, or the mobile number in any common format (+91 98450 12345, 09845012345, ...).
        conditions = [models.Farmer.farmer_uid == ident.upper(), models.Farmer.phone == ident]
        if mobile:
            conditions.append(models.Farmer.phone == mobile)
        candidates = db.query(models.Farmer).filter(models.Farmer.cooperative_id == coop.id, or_(*conditions)).all()
        # A deactivated member's number may have been given to a new member: exact Farmer ID first,
        # then active accounts; the PIN decides between farmers that share a number.
        candidates.sort(key=lambda f: (f.farmer_uid != ident.upper(), not f.is_active, f.id))

    # Lock-out per farmer ACCOUNT, whichever spelling (Farmer ID, 98450 12345, +91..., 0...) or client
    # address is used, so a 4-digit PIN cannot be brute-forced by varying the identifier or the IP.
    account_keys = [account_throttle_key("farmer", f.id) for f in candidates] or \
        [("farmer", req.cooperative_code, mobile or ident.upper())]
    for key in account_keys:
        check_login_allowed(*key)

    farmer = next((f for f in candidates
                   if f.account and verify_password(req.pin.strip(), f.account.pin_hash)), None)
    account = farmer.account if farmer else None
    if not coop or not farmer or not account:
        for key in account_keys:
            record_login_failure(*key)
        record_login_failure(*ip_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid cooperative code, Farmer ID/Phone or PIN."
        )

    if not farmer.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Farmer membership is currently deactivated."
        )

    clear_login_failures(*account_throttle_key("farmer", farmer.id))
    if password_needs_rehash(account.pin_hash):
        account.pin_hash = hash_password(req.pin.strip())
        db.commit()

    token = create_access_token({
        "role": "farmer",
        "user_id": farmer.id,
        "cooperative_id": coop.id,
        "farmer_uid": farmer.farmer_uid
    })
    set_session_cookie(response, token)

    return schemas.TokenResponse(
        access_token=token,
        role="farmer",
        user_id=farmer.id,
        name=farmer.full_name,
        cooperative_id=coop.id,
        cooperative_name=coop.name,
        cooperative_code=coop.code,
        farmer_uid=farmer.farmer_uid,
        language=account.language_preference or "en"
    )

@router.post("/logout")
def logout(response: Response):
    """Clears the httpOnly session cookie."""
    clear_session_cookie(response)
    return {"status": "logged_out"}


@router.get("/me")
def get_current_user_info(
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """Returns profile information for authenticated admin or farmer."""
    role = payload.get("role")
    user_id = payload.get("user_id")
    coop_id = payload.get("cooperative_id")

    coop = db.query(models.Cooperative).filter(models.Cooperative.id == coop_id).first()
    if not coop:
        raise HTTPException(status_code=404, detail="Cooperative not found")

    if role == "admin":
        admin = db.query(models.AdminUser).filter(models.AdminUser.id == user_id).first()
        if not admin or not admin.is_active or admin.cooperative_id != coop_id:
            raise HTTPException(status_code=401, detail="Admin account not found or inactive")
        return {
            "role": "admin",
            "id": admin.id,
            "name": admin.full_name,
            "username": admin.username,
            "email": admin.email,
            "admin_role": admin.role or "admin",
            "cooperative": {
                "id": coop.id,
                "name": coop.name,
                "code": coop.code,
                "locality": coop.locality,
                "phone": coop.contact_phone,
                "vet_name": coop.vet_doctor_name,
                "vet_phone": coop.vet_contact_phone
            }
        }
    elif role == "farmer":
        farmer = db.query(models.Farmer).filter(models.Farmer.id == user_id).first()
        if not farmer or not farmer.is_active or farmer.cooperative_id != coop_id:
            raise HTTPException(status_code=401, detail="Farmer account not found or inactive")
        return {
            "role": "farmer",
            "id": farmer.id,
            "name": farmer.full_name,
            "farmer_uid": farmer.farmer_uid,
            "phone": farmer.phone,
            "village": farmer.village,
            "language": farmer.account.language_preference if farmer.account else "en",
            "cooperative": {
                "id": coop.id,
                "name": coop.name,
                "code": coop.code,
                "locality": coop.locality,
                "phone": coop.contact_phone,
                "vet_name": coop.vet_doctor_name,
                "vet_phone": coop.vet_contact_phone
            }
        }
    raise HTTPException(status_code=400, detail="Unknown role")
