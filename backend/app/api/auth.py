from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_admin
from app.core.security import create_access_token, get_password_hash, verify_password
from app.database.session import get_db
from app.models.user import User
from app.schemas.auth import TokenResponse, UserCreate, UserLogin, UserResponse, UserRoleUpdate
from app.services.audit_service import log_audit_event

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Register a new analyst user account (public registration always assigns analyst role)."""
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username is already registered.",
        )
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email address is already registered.",
        )

    # Public self-registration cannot escalate privileges to admin
    assigned_role = "analyst"
    user = User(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=get_password_hash(payload.password),
        role=assigned_role,
        is_active=True,
    )
    db.add(user)
    db.flush()

    log_audit_event(
        db,
        action="USER_REGISTERED",
        entity_type="user",
        entity_id=str(user.id),
        user=user,
        updated_values={"username": user.username, "role": user.role},
        ip_address=request.client.host if request.client else None,
        details=f"Registered new user '{user.username}' with role '{user.role}'.",
    )
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
def login_user(
    payload: UserLogin,
    request: Request,
    db: Session = Depends(get_db),
):
    """Authenticate user credentials and issue a signed JWT access token."""
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        log_audit_event(
            db,
            action="USER_LOGIN_FAILED",
            entity_type="user",
            entity_id=payload.username,
            username_override=payload.username,
            user_role_override=user.role if user else "anonymous",
            ip_address=request.client.host if request.client else None,
            details=f"Failed login attempt for username '{payload.username}'.",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        log_audit_event(
            db,
            action="USER_LOGIN_FAILED",
            entity_type="user",
            entity_id=str(user.id),
            user=user,
            ip_address=request.client.host if request.client else None,
            details=f"Blocked login attempt for deactivated user '{user.username}'.",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact an administrator.",
        )

    access_token = create_access_token(subject=user.username, role=user.role, user_id=user.id)
    log_audit_event(
        db,
        action="USER_LOGIN",
        entity_type="user",
        entity_id=str(user.id),
        user=user,
        ip_address=request.client.host if request.client else None,
        details=f"User '{user.username}' ({user.role}) logged in successfully.",
    )
    db.commit()
    return TokenResponse(access_token=access_token, user=UserResponse.model_validate(user))


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """Return the currently authenticated user's profile."""
    return current_user


@router.get("/users", response_model=List[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """List all registered users (Admin only)."""
    return db.query(User).order_by(User.id.asc()).all()


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def admin_create_user(
    payload: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Create a user with explicit role assignment (Admin only)."""
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(status_code=409, detail="Username is already registered.")
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="Email is already registered.")

    user = User(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=get_password_hash(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.flush()

    log_audit_event(
        db,
        action="USER_CREATED_BY_ADMIN",
        entity_type="user",
        entity_id=str(user.id),
        user=admin_user,
        updated_values={"username": user.username, "role": user.role},
        ip_address=request.client.host if request.client else None,
        details=f"Admin '{admin_user.username}' created user '{user.username}' with role '{user.role}'.",
    )
    db.commit()
    db.refresh(user)
    return user


@router.put("/users/{user_id}", response_model=UserResponse)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Update a user's role or active status (Admin only)."""
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")

    prev = {"role": target.role, "is_active": target.is_active}
    if payload.role is not None:
        target.role = payload.role
    if payload.is_active is not None:
        if target.id == admin_user.id and not payload.is_active:
            raise HTTPException(status_code=400, detail="Administrators cannot deactivate themselves.")
        target.is_active = payload.is_active

    upd = {"role": target.role, "is_active": target.is_active}
    log_audit_event(
        db,
        action="USER_ROLE_UPDATED",
        entity_type="user",
        entity_id=str(target.id),
        user=admin_user,
        previous_values=prev,
        updated_values=upd,
        ip_address=request.client.host if request.client else None,
        details=f"Admin '{admin_user.username}' updated user '{target.username}'.",
    )
    db.commit()
    db.refresh(target)
    return target
