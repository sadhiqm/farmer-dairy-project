"""Cattle-care assistant: no crash without a vet on record, whole-word keyword matching, question length cap."""
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

from app import models
from app.assistant_service import DEFAULT_VET_NAME, DEFAULT_VET_PHONE, get_assistant_response, keyword_matches
from app.database import SessionLocal
from app.main import app
from app.schemas import ASSISTANT_MAX_QUESTION_CHARS
from app.security import hash_password

client = TestClient(app)
COOP = "KMF-ASSIST-T1"  # deliberately has no vet name / phone on record
ADMIN = ("assistt1admin", "AssistT1pass9")


def farmer_headers():
    db = SessionLocal()
    try:
        coop = db.query(models.Cooperative).filter_by(code=COOP).first()
        if not coop:
            coop = models.Cooperative(name="Assistant Test Dairy", code=COOP, locality="Test", contact_phone="0000000000",
                                      vet_doctor_name=None, vet_contact_phone=None)
            db.add(coop)
            db.flush()
        uid = f"AS-{uuid.uuid4().hex[:8].upper()}"
        f = models.Farmer(cooperative_id=coop.id, farmer_uid=uid, full_name="Assistant Farmer",
                          phone=f"9{uuid.uuid4().int % 10**9:09d}", village="Test", is_active=True)
        db.add(f)
        db.flush()
        db.add(models.FarmerAccount(farmer_id=f.id, pin_hash=hash_password("5826")))
        db.commit()
    finally:
        db.close()
    r = client.post("/api/auth/farmer/login", json={"cooperative_code": COOP, "farmer_uid_or_phone": uid, "pin": "5826"})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def topic(question, lang="en"):
    return get_assistant_response(question, lang, {"vet_doctor_name": "Dr. X", "vet_contact_phone": "1"})["response"]


def test_chat_works_when_the_cooperative_has_no_vet_on_record():
    h = farmer_headers()
    r = client.post("/api/assistant/chat", headers=h, json={"message": "What should I feed my cow?", "language": "en"})
    assert r.status_code == 200, r.text
    assert r.json()["vet_contact"]["name"] == DEFAULT_VET_NAME and r.json()["vet_contact"]["phone"] == DEFAULT_VET_PHONE
    r = client.post("/api/assistant/chat", headers=h, json={"message": "hello", "language": "kn"})
    assert r.status_code == 200 and DEFAULT_VET_NAME in r.json()["response"]
    out = get_assistant_response("hello", "en", {"vet_doctor_name": None, "vet_contact_phone": None})
    assert out["vet_contact"]["name"] == DEFAULT_VET_NAME
    assert get_assistant_response("hello", "en", None)["vet_contact"]["phone"] == DEFAULT_VET_PHONE


def test_keywords_match_whole_words_only():
    assert not keyword_matches("ai", "will heavy rain hurt my cows")
    assert not keyword_matches("fat", "my cow shows fatigue")
    assert not keyword_matches("hs", "this cow is fine")
    assert not keyword_matches("heat", "can i feed wheat bran")
    assert keyword_matches("ai", "when to do ai?")
    assert keyword_matches("vaccine", "which vaccines are due")
    assert keyword_matches("what should i feed", "what should i feed my heifer")
    assert keyword_matches("ಲಸಿಕೆ", "ಲಸಿಕೆಯನ್ನು ಯಾವಾಗ ಹಾಕಬೇಕು")  # Kannada endings attach to the word

    assert "Insemination" not in topic("Will the rain affect my buffalo?")
    assert "Fat & SNF" not in topic("My cow shows fatigue after milking")
    assert "Insemination" in topic("When should AI be done after heat?")
    assert "Fat & SNF" in topic("How to increase fat in milk?")


def test_question_length_is_capped():
    h = farmer_headers()
    too_long = "a" * (ASSISTANT_MAX_QUESTION_CHARS + 1)
    assert client.post("/api/assistant/chat", headers=h, json={"message": too_long}).status_code == 422
    assert client.post("/api/assistant/chat", headers=h, json={"message": "   "}).status_code == 422
    ok = client.post("/api/assistant/chat", headers=h, json={"message": "b" * ASSISTANT_MAX_QUESTION_CHARS})
    assert ok.status_code == 200
