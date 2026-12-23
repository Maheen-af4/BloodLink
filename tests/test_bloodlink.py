import os
import pytest
from datetime import datetime, timedelta

os.environ["BLOODLINK_DB"] = "test_bloodlink.db"

from repositories.db import init_db, get_conn
from services.core import AuthService, RequestService, DonationService
from models.errors import (
    ValidationError, DuplicateRecordError, AuthenticationError,
    AccountLockedError, UnverifiedHospitalError, InvalidVisitCodeError,
)


@pytest.fixture(autouse=True)
def fresh_db():
    if os.path.exists("test_bloodlink.db"):
        os.remove("test_bloodlink.db")
    init_db()
    yield
    if os.path.exists("test_bloodlink.db"):
        os.remove("test_bloodlink.db")


def test_signup_invalid_cnic():
    with pytest.raises(ValidationError):
        AuthService.signup({"name": "Ali", "cnic": "12345", "email": "a@b.com", "password": "Password1", "city": "Rawalpindi", "role": "donor"})


def test_signup_weak_password():
    with pytest.raises(ValidationError):
        AuthService.signup({"name": "Ali", "cnic": "37405-9999999-1", "email": "a@b.com", "password": "password", "city": "Rawalpindi", "role": "donor"})


def test_signup_duplicate_cnic():
    with pytest.raises(DuplicateRecordError):
        AuthService.signup({"name": "Dup", "cnic": "37405-1111111-1", "email": "new@b.com", "password": "Password1", "city": "Rawalpindi", "role": "donor"})


def test_login_wrong_cnic():
    with pytest.raises(AuthenticationError, match="CNIC not registered"):
        AuthService.login("37405-0000000-0", "donor@bloodlink.pk", "Blood1234")


def test_login_email_mismatch():
    with pytest.raises(AuthenticationError, match="Email does not match"):
        AuthService.login("37405-1111111-1", "wrong@bloodlink.pk", "Blood1234")


def test_login_wrong_password_and_lockout():
    for _ in range(4):
        with pytest.raises(AuthenticationError, match="Incorrect password"):
            AuthService.login("37405-1111111-1", "donor@bloodlink.pk", "Wrong1234")
    with pytest.raises(AccountLockedError, match="locked for 10 minutes"):
        AuthService.login("37405-1111111-1", "donor@bloodlink.pk", "Wrong1234")


def test_unverified_hospital_cannot_post():
    uid = AuthService.signup({
        "name": "Rep", "cnic": "37405-8888888-8", "email": "unv@hosp.pk",
        "password": "Password1", "city": "Rawalpindi", "role": "hospital",
        "hospital_name": "New Clinic", "address": "Main Rd"
    })
    hosp = AuthService.get_user_object(uid)
    future = (datetime.now() + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M")
    with pytest.raises(UnverifiedHospitalError):
        RequestService.create_request(hosp, "A+", 2, "Urgent", future)


def test_invalid_units_rejected():
    hosp = AuthService.login("37405-2222222-2", "hospital@bloodlink.pk", "Blood1234")
    future = (datetime.now() + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M")
    with pytest.raises(ValidationError):
        RequestService.create_request(hosp, "A+", 15, "Critical", future)


def test_accept_and_wrong_visit_code():
    donor = AuthService.login("37405-1111111-1", "donor@bloodlink.pk", "Blood1234")
    hosp = AuthService.login("37405-2222222-2", "hospital@bloodlink.pk", "Blood1234")
    DonationService.accept(donor, 1)
    with pytest.raises(InvalidVisitCodeError):
        DonationService.confirm(1, "000000", hosp)


def test_full_donation_flow_and_badge():
    donor = AuthService.login("37405-1111111-1", "donor@bloodlink.pk", "Blood1234")
    hosp = AuthService.login("37405-2222222-2", "hospital@bloodlink.pk", "Blood1234")
    code = DonationService.accept(donor, 1)
    DonationService.confirm(1, code, hosp, "Thank you!")
    conn = get_conn()
    badge = conn.execute("SELECT * FROM badges WHERE donor_id = ?", (donor.donor_id,)).fetchone()
    conn.close()
    assert badge is not None and badge["milestone"] == 1