import os
import re
import secrets
import hashlib
import hmac
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Depends, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import create_engine, String, Integer, Float, ForeignKey, DateTime, select, or_
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from .catalog import CATEGORIES, PHOTOS, SEED

BASE = Path(__file__).parent
DB_URL = os.getenv("DATABASE_URL", "sqlite:///./societyshare.db")
if DB_URL.startswith("postgres://"):
    DB_URL = DB_URL.replace("postgres://", "postgresql+psycopg://", 1)
if DB_URL.startswith("postgresql://"):
    DB_URL = DB_URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {}, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
SECRET = os.getenv("SECRET_KEY", "")
INVITE = os.getenv("SOCIETY_INVITE_CODE", "")
SOCIETY = os.getenv("SOCIETY_NAME", "Sunrise Heights")
IS_PROD = os.getenv("APP_ENV", "development") == "production"
if IS_PROD and (len(SECRET) < 32 or not INVITE):
    raise RuntimeError("Production requires SECRET_KEY (>=32 chars) and SOCIETY_INVITE_CODE")
if not SECRET:
    SECRET = "development-only-not-safe-for-production"
if not INVITE:
    INVITE = "SUNRISE24"
signer = URLSafeTimedSerializer(SECRET, salt="societyshare-session-v1")

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    flat: Mapped[str] = mapped_column(String(40))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(220))

class Item(Base):
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120), index=True)
    category: Mapped[str] = mapped_column(String(90))
    description: Mapped[str] = mapped_column(String(1500), default="")
    price: Mapped[float] = mapped_column(Float, default=0)
    unit: Mapped[str] = mapped_column(String(8), default="day")
    photo: Mapped[str] = mapped_column(String(500), default="")
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    owner_name: Mapped[str] = mapped_column(String(100))
    flat: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), default="available")
    demo: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Booking(Base):
    __tablename__ = "bookings"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    duration: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class AuthPayload(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)

class RegisterPayload(AuthPayload):
    name: str = Field(min_length=2, max_length=100)
    flat: str = Field(min_length=2, max_length=40)
    invite_code: str = Field(min_length=1, max_length=100)

class ItemPayload(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    category: str
    description: str = Field(default="", max_length=1500)
    price: float = Field(default=0, ge=0, le=100000)
    unit: Literal["hour", "day", "week", "free"] = "day"
    photo: str = Field(default="", max_length=500)
    @field_validator("category")
    @classmethod
    def known_category(cls, v):
        if v not in CATEGORIES:
            raise ValueError("Unknown category")
        return v
    @field_validator("photo")
    @classmethod
    def safe_photo(cls, v):
        if v and not v.startswith("https://images.unsplash.com/"):
            raise ValueError("Choose a photo from the built-in stock library")
        return v

class BookingPayload(BaseModel):
    item_id: int
    duration: int = Field(default=1, ge=1, le=365)
    note: str = Field(default="", max_length=500)

class StatusPayload(BaseModel):
    status: Literal["approved", "declined", "returned", "cancelled"]

class AIInput(BaseModel):
    description: str = Field(min_length=3, max_length=600)

app = FastAPI(title="SocietyShare API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

@app.on_event("startup")
def startup():
    Base.metadata.create_all(engine)
    # Seed sample listings only in local/demo mode; public deployments start with real listings.
    if not IS_PROD and os.getenv("SEED_DEMO", "true").lower() == "true":
        with SessionLocal() as db:
            if not db.scalar(select(Item.id).limit(1)):
                for name, cat, price, unit, photo, owner, flat in SEED:
                    db.add(Item(title=name, category=cat, price=price, unit=unit, photo=PHOTOS[photo],
                                owner_name=owner, flat=flat, demo=True,
                                description="Illustrative community listing; stock image, not the actual item."))
                db.commit()

def session_db():
    with SessionLocal() as db:
        yield db

def secure_password(password):
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 300000)
    return f"{salt}${key.hex()}"

def verify_password(password, stored):
    try:
        salt, hashed = stored.split("$", 1)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 300000).hex()
        return hmac.compare_digest(hashed, actual)
    except ValueError:
        return False

def current_user(request: Request, db: Session = Depends(session_db)) -> User:
    cookie = request.cookies.get("ss_session")
    if not cookie:
        raise HTTPException(401, "Sign in required")
    try:
        uid = int(signer.loads(cookie, max_age=60 * 60 * 24 * 7))
    except (BadSignature, SignatureExpired, ValueError):
        raise HTTPException(401, "Session expired")
    user = db.get(User, uid)
    if not user:
        raise HTTPException(401, "User not found")
    return user

def set_session(response: Response, user: User):
    response.set_cookie("ss_session", signer.dumps(user.id), max_age=604800,
                        httponly=True, secure=IS_PROD, samesite="lax", path="/")

def public_user(u):
    return {"id": u.id, "name": u.name, "flat": u.flat, "email": u.email, "society": SOCIETY}

def item_data(i):
    return {"id": i.id, "title": i.title, "category": i.category, "description": i.description,
            "price": i.price, "unit": i.unit, "photo": i.photo, "owner_id": i.owner_id,
            "owner_name": i.owner_name, "flat": i.flat, "status": i.status, "demo": i.demo}

def booking_data(b, db):
    i = db.get(Item, b.item_id)
    u = db.get(User, b.requester_id)
    return {"id": b.id, "item": item_data(i), "requester": u.name if u else "Resident",
            "requester_flat": u.flat if u else "", "requester_id": b.requester_id,
            "duration": b.duration, "note": b.note, "status": b.status,
            "total": round((i.price or 0) * b.duration, 2)}

@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")

@app.get("/api/health")
def health():
    return {"ok": True, "service": "societyshare"}

@app.get("/api/config")
def config():
    return {"society": SOCIETY, "categories": CATEGORIES, "stock_photos": PHOTOS,
            "gemini_enabled": bool(os.getenv("GEMINI_API_KEY")), "demo": not IS_PROD}

@app.post("/api/auth/register", status_code=201)
def register(body: RegisterPayload, response: Response, db: Session = Depends(session_db)):
    email = body.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Enter a valid email address")
    if not hmac.compare_digest(body.invite_code.strip(), INVITE):
        raise HTTPException(403, "Invalid society invite code")
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "Email already registered")
    u = User(email=email, name=body.name.strip(), flat=body.flat.strip(), password_hash=secure_password(body.password))
    db.add(u)
    db.commit()
    db.refresh(u)
    set_session(response, u)
    return public_user(u)

@app.post("/api/auth/login")
def login(body: AuthPayload, response: Response, db: Session = Depends(session_db)):
    u = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    set_session(response, u)
    return public_user(u)

@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie("ss_session", path="/")
    return {"ok": True}

@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return public_user(user)

@app.get("/api/items")
def items(category: str = "", q: str = "", unit: str = "", db: Session = Depends(session_db), user: User = Depends(current_user)):
    query = select(Item).where(Item.status == "available")
    if category and category != "All":
        query = query.where(Item.category == category)
    if unit and unit != "all":
        query = query.where(Item.unit == unit) if unit != "rental" else query.where(Item.unit != "free")
    if q.strip():
        pattern = "%" + q.strip().replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(or_(Item.title.ilike(pattern, escape="\\"), Item.description.ilike(pattern, escape="\\")))
    return [item_data(i) for i in db.scalars(query.order_by(Item.id.desc()).limit(250)).all()]

@app.get("/api/my/items")
def my_items(db: Session = Depends(session_db), user: User = Depends(current_user)):
    return [item_data(i) for i in db.scalars(select(Item).where(Item.owner_id == user.id).order_by(Item.id.desc())).all()]

@app.post("/api/items", status_code=201)
def create_item(body: ItemPayload, db: Session = Depends(session_db), user: User = Depends(current_user)):
    if (body.unit == "free") != (body.price == 0):
        raise HTTPException(422, "Free borrowing requires price 0; paid rental requires a positive price")
    i = Item(**body.model_dump(), owner_id=user.id, owner_name=user.name, flat=user.flat, status="available")
    db.add(i)
    db.commit()
    db.refresh(i)
    return item_data(i)

@app.delete("/api/items/{item_id}")
def delete_item(item_id: int, db: Session = Depends(session_db), user: User = Depends(current_user)):
    i = db.get(Item, item_id)
    if not i:
        raise HTTPException(404, "Item not found")
    if i.owner_id != user.id:
        raise HTTPException(403, "Only the owner may remove an item")
    if db.scalar(select(Booking.id).where(Booking.item_id == i.id, Booking.status.in_(["pending", "approved"]))):
        raise HTTPException(409, "Resolve active requests before removing this item")
    i.status = "removed"
    db.commit()
    return {"ok": True}

@app.post("/api/bookings", status_code=201)
def book(body: BookingPayload, db: Session = Depends(session_db), user: User = Depends(current_user)):
    i = db.get(Item, body.item_id)
    if not i or i.status != "available":
        raise HTTPException(409, "Item is not currently available")
    if i.owner_id == user.id:
        raise HTTPException(400, "You cannot request your own item")
    if db.scalar(select(Booking.id).where(Booking.item_id == i.id, Booking.requester_id == user.id,
                                          Booking.status.in_(["pending", "approved"]))):
        raise HTTPException(409, "You already have an active request for this item")
    b = Booking(item_id=i.id, requester_id=user.id, duration=body.duration, note=body.note.strip())
    db.add(b)
    db.commit()
    db.refresh(b)
    return booking_data(b, db)

@app.get("/api/bookings")
def bookings(db: Session = Depends(session_db), user: User = Depends(current_user)):
    rows = db.scalars(select(Booking).join(Item, Booking.item_id == Item.id).where(
        or_(Booking.requester_id == user.id, Item.owner_id == user.id)).order_by(Booking.id.desc())).all()
    return [dict(booking_data(b, db), direction=("outgoing" if b.requester_id == user.id else "incoming")) for b in rows]

@app.patch("/api/bookings/{booking_id}")
def booking_status(booking_id: int, body: StatusPayload, db: Session = Depends(session_db), user: User = Depends(current_user)):
    b = db.get(Booking, booking_id)
    if not b:
        raise HTTPException(404, "Request not found")
    i = db.get(Item, b.item_id)
    if body.status == "cancelled":
        if b.requester_id != user.id or b.status != "pending":
            raise HTTPException(403, "Only the requester can cancel a pending request")
    elif body.status in ("approved", "declined"):
        if i.owner_id != user.id or b.status != "pending":
            raise HTTPException(403, "Only the owner can resolve a pending request")
        if body.status == "approved" and i.status != "available":
            raise HTTPException(409, "Item is no longer available")
        if body.status == "approved":
            i.status = "borrowed"
            for other in db.scalars(select(Booking).where(Booking.item_id == i.id, Booking.id != b.id, Booking.status == "pending")):
                other.status = "declined"
    elif body.status == "returned":
        if i.owner_id != user.id or b.status != "approved":
            raise HTTPException(403, "Only the owner can mark an approved rental returned")
        i.status = "available"
    b.status = body.status
    db.commit()
    return booking_data(b, db)

@app.post("/api/ai/suggest")
def ai_suggest(body: AIInput, user: User = Depends(current_user)):
    description = body.description.strip()
    key = os.getenv("GEMINI_API_KEY")
    if key:
        prompt = ("You are SocietyShare's listing assistant. Respond with ONLY a JSON object with fields "
                  "title (short), category (exactly one from the list), description (max 200 chars). "
                  "Do not invent condition, brand or accessories. Categories: " + ", ".join(CATEGORIES) +
                  ". User input: " + description)
        payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}).encode()
        try:
            endpoint = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
            req = urllib.request.Request(endpoint, data=payload, headers={"Content-Type": "application/json", "x-goog-api-key": key}, method="POST")
            with urllib.request.urlopen(req, timeout=12) as res:
                response = json.loads(res.read())
            result = json.loads(response["candidates"][0]["content"]["parts"][0]["text"])
            if result.get("category") in CATEGORIES:
                return {"title": str(result.get("title", ""))[:120], "category": result["category"],
                        "description": str(result.get("description", description))[:200], "source": "gemini"}
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
    words = description.lower()
    scores = {cat: sum(1 for term in terms if term.lower() in words or any(w.lower() in words for w in term.split() if len(w) > 4)) for cat, terms in CATEGORIES.items()}
    cat = max(scores, key=scores.get)
    if not scores[cat]:
        cat = "Miscellaneous / Other"
    return {"title": description[:75], "category": cat, "description": description[:200], "source": "local-fallback"}
