import random
import re
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash

from models.domain import (
    Donor, Hospital, Admin,
    RequestAlertNotification, VisitCodeNotification,
    ThankYouNotification, RequestClosedNotification,
)
from models.errors import (
    ValidationError, DuplicateRecordError, AuthenticationError,
    AccountLockedError, RecordNotFoundError, DonorNotEligibleError,
    RequestClosedError, InvalidVisitCodeError, UnverifiedHospitalError,
)
from repositories.db import get_conn, hash_cnic, mask_cnic


class Validators:
    CNIC_RE = re.compile(r"^\d{5}-\d{7}-\d{1}$")

    @staticmethod
    def validate_signup(data: dict):
        if not data.get("name", "").strip():
            raise ValidationError("Name is required.")
        if not Validators.CNIC_RE.match(data.get("cnic", "").strip()):
            raise ValidationError("Enter a valid 13-digit CNIC (XXXXX-XXXXXXX-X).")
        if "@" not in data.get("email", ""):
            raise ValidationError("Enter a valid email address.")
        pw = data.get("password", "")
        if len(pw) < 8 or not any(ch.isdigit() for ch in pw):
            raise ValidationError("Password must be at least 8 characters with at least one digit.")
        if not data.get("city", "").strip():
            raise ValidationError("City is required.")

    @staticmethod
    def validate_request(blood_group: str, units: int, urgency: str, needed_by: str):
        if blood_group not in {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}:
            raise ValidationError("Invalid blood group.")
        if not (1 <= units <= 10):
            raise ValidationError("Units must be between 1 and 10.")
        if urgency not in {"Normal", "Urgent", "Critical"}:
            raise ValidationError("Invalid urgency level.")
        try:
            dt = datetime.fromisoformat(needed_by)
        except ValueError:
            raise ValidationError("Invalid needed-by date and time.")
        if dt <= datetime.now():
            raise ValidationError("Needed-by date and time must be in the future.")


class NotificationService:
    @staticmethod
    def notify(conn, notification):
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "INSERT INTO notifications (user_id, type, message, is_read, email_status, retry_count, created_at) VALUES (?,?,?,0,'Sent',0,?)",
            (notification.user_id, notification.__class__.__name__, f"{notification.build_subject()}: {notification.build_body()}", now),
        )


class AuthService:
    @staticmethod
    def get_user_object(user_id: int):
        conn = get_conn()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            conn.close()
            return None
        if row["role"] == "donor":
            d = conn.execute("SELECT * FROM donors WHERE user_id = ?", (user_id,)).fetchone()
            conn.close()
            return Donor(row, d)
        if row["role"] == "hospital":
            h = conn.execute("SELECT * FROM hospitals WHERE user_id = ?", (user_id,)).fetchone()
            conn.close()
            return Hospital(row, h)
        conn.close()
        return Admin(row)

    @staticmethod
    def signup(data: dict):
        Validators.validate_signup(data)
        cnic_h = hash_cnic(data["cnic"])
        cnic_m = mask_cnic(data["cnic"])
        email = data["email"].strip().lower()
        role = data.get("role", "donor")

        conn = get_conn()
        if conn.execute("SELECT 1 FROM users WHERE cnic_hash = ?", (cnic_h,)).fetchone():
            conn.close()
            raise DuplicateRecordError("CNIC already registered")
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            conn.close()
            raise DuplicateRecordError("Email already registered")

        pw_hash = generate_password_hash(data["password"])
        cur = conn.execute(
            "INSERT INTO users (name, cnic_hash, cnic_masked, email, email_verified, password_hash, role, city) VALUES (?,?,?,?,1,?,?,?)",
            (data["name"].strip(), cnic_h, cnic_m, email, pw_hash, role, data["city"].strip()),
        )
        uid = cur.lastrowid

        if role == "donor":
            conn.execute(
                "INSERT INTO donors (user_id, blood_group, phone, is_available) VALUES (?,?,?,1)",
                (uid, data.get("blood_group", "O+"), data.get("phone", "").strip()),
            )
        elif role == "hospital":
            conn.execute(
                "INSERT INTO hospitals (user_id, hospital_name, address, is_verified) VALUES (?,?,?,0)",
                (uid, data.get("hospital_name", data["name"]).strip(), data.get("address", "").strip()),
            )
        conn.commit()
        conn.close()
        return uid

    @staticmethod
    def login(cnic: str, email: str, password: str):
        conn = get_conn()
        cnic_h = hash_cnic(cnic)
        row = conn.execute("SELECT * FROM users WHERE cnic_hash = ?", (cnic_h,)).fetchone()
        if not row:
            conn.close()
            raise AuthenticationError("CNIC not registered")

        if row["locked_until"]:
            locked_dt = datetime.fromisoformat(row["locked_until"])
            if datetime.now() < locked_dt:
                conn.close()
                raise AccountLockedError("Account locked for 10 minutes")

        if not row["is_active"]:
            conn.close()
            raise AuthenticationError("Account is deactivated. Contact Admin.")

        def record_failure():
            attempts = row["failed_attempts"] + 1
            locked_until = (datetime.now() + timedelta(minutes=10)).isoformat() if attempts >= 5 else None
            conn.execute(
                "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                (attempts, locked_until, row["id"]),
            )
            conn.commit()
            if attempts >= 5:
                conn.close()
                raise AccountLockedError("Account locked for 10 minutes")

        if row["email"].lower() != email.strip().lower():
            record_failure()
            conn.close()
            raise AuthenticationError("Email does not match this CNIC")

        if not check_password_hash(row["password_hash"], password):
            record_failure()
            conn.close()
            raise AuthenticationError("Incorrect password")

        conn.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE id = ?", (row["id"],))
        conn.commit()
        conn.close()
        return AuthService.get_user_object(row["id"])


class RequestService:
    @staticmethod
    def expire_old():
        conn = get_conn()
        now = datetime.now().strftime("%Y-%m-%dT%H:%M")
        conn.execute(
            "UPDATE blood_requests SET status = 'Expired' WHERE status IN ('Open', 'Partly Filled') AND needed_by < ?",
            (now,),
        )
        conn.commit()
        conn.close()

    @staticmethod
    def create_request(hospital: Hospital, blood_group: str, units: int, urgency: str, needed_by: str):
        if not hospital.can_post_request():
            raise UnverifiedHospitalError("Your hospital account is awaiting admin verification.")
        Validators.validate_request(blood_group, units, urgency, needed_by)

        conn = get_conn()
        now = datetime.now().isoformat(timespec="seconds")
        cur = conn.execute(
            "INSERT INTO blood_requests (hospital_id, blood_group, units_needed, units_filled, urgency, status, needed_by, created_at) VALUES (?,?,?,0,?,'Open',?,?)",
            (hospital.hospital_id, blood_group, units, urgency, needed_by, now),
        )
        req_id = cur.lastrowid

        cutoff = (datetime.now() - timedelta(days=90)).isoformat()
        donors = conn.execute(
            """
            SELECT u.id AS user_id FROM donors d
            JOIN users u ON u.id = d.user_id
            JOIN blood_compatibility bc ON bc.donor_group = d.blood_group
            WHERE bc.recipient_group = ?
              AND u.city = ?
              AND u.is_active = 1
              AND d.is_available = 1
              AND (d.last_donation_date IS NULL OR d.last_donation_date < ?)
            """,
            (blood_group, hospital.city, cutoff),
        ).fetchall()

        for d in donors:
            NotificationService.notify(
                conn,
                RequestAlertNotification(
                    d["user_id"],
                    {"urgency": urgency, "blood_group": blood_group, "hospital": hospital.hospital_name, "units": units},
                ),
            )
        conn.commit()
        conn.close()
        return req_id

    @staticmethod
    def close_request(request_id: int, hospital: Hospital):
        conn = get_conn()
        req = conn.execute("SELECT * FROM blood_requests WHERE id = ? AND hospital_id = ?", (request_id, hospital.hospital_id)).fetchone()
        if not req:
            conn.close()
            raise RecordNotFoundError("Request not found.")
        conn.execute("UPDATE blood_requests SET status = 'Closed' WHERE id = ?", (request_id,))
        pending = conn.execute(
            "SELECT u.id AS user_id FROM donations dn JOIN donors d ON d.id = dn.donor_id JOIN users u ON u.id = d.user_id WHERE dn.request_id = ? AND dn.status = 'Accepted'",
            (request_id,),
        ).fetchall()
        for p in pending:
            NotificationService.notify(
                conn,
                RequestClosedNotification(p["user_id"], {"blood_group": req["blood_group"], "hospital": hospital.hospital_name}),
            )
        conn.commit()
        conn.close()


class DonationService:
    @staticmethod
    def accept(donor: Donor, request_id: int):
        if not donor.is_eligible():
            raise DonorNotEligibleError(f"Not eligible to donate: {donor.eligibility_reason()}")
        conn = get_conn()
        req = conn.execute(
            "SELECT br.*, h.hospital_name, h.user_id AS hosp_user_id FROM blood_requests br JOIN hospitals h ON h.id = br.hospital_id WHERE br.id = ?",
            (request_id,),
        ).fetchone()
        if not req:
            conn.close()
            raise RecordNotFoundError("Request not found.")
        if req["status"] not in ("Open", "Partly Filled"):
            conn.close()
            raise RequestClosedError("Request is no longer open.")

        already_accepted = conn.execute(
            "SELECT 1 FROM donations WHERE request_id = ? AND donor_id = ? AND status IN ('Accepted', 'Confirmed')",
            (request_id, donor.donor_id),
        ).fetchone()
        if already_accepted:
            conn.close()
            raise DuplicateRecordError("You have already accepted this blood request.")

        active_visit = conn.execute(
            "SELECT visit_code FROM donations WHERE donor_id = ? AND status = 'Accepted'",
            (donor.donor_id,),
        ).fetchone()
        if active_visit:
            conn.close()
            raise DonorNotEligibleError(
                f"You already have an active visit code ({active_visit['visit_code']}). Complete that visit before accepting another request."
            )

        code = f"{random.randint(100000, 999999)}"
        conn.execute(
            "INSERT INTO donations (request_id, donor_id, status, visit_code) VALUES (?, ?, 'Accepted', ?)",
            (request_id, donor.donor_id, code),
        )
        NotificationService.notify(
            conn,
            VisitCodeNotification(donor.id, {"code": code, "hospital": req["hospital_name"]}),
        )
        conn.commit()
        conn.close()
        return code

    @staticmethod
    def decline(donor: Donor, request_id: int):
        conn = get_conn()
        conn.execute(
            "INSERT INTO donations (request_id, donor_id, status) VALUES (?, ?, 'Declined')",
            (request_id, donor.donor_id),
        )
        conn.commit()
        conn.close()

    @staticmethod
    def confirm(request_id: int, code: str, hospital: Hospital, thank_note: str = ""):
        conn = get_conn()
        dn = conn.execute(
            """
            SELECT dn.*, d.user_id AS donor_user_id, br.blood_group, br.units_needed, br.units_filled
            FROM donations dn
            JOIN donors d ON d.id = dn.donor_id
            JOIN blood_requests br ON br.id = dn.request_id
            WHERE dn.request_id = ? AND dn.visit_code = ? AND dn.status = 'Accepted'
            """,
            (request_id, code.strip()),
        ).fetchone()
        if not dn:
            conn.close()
            raise InvalidVisitCodeError("Code does not match this donor")

        now = datetime.now().isoformat(timespec="seconds")
        conn.execute("UPDATE donations SET status = 'Confirmed', confirmed_at = ? WHERE id = ?", (now, dn["id"]))
        conn.execute("UPDATE donors SET last_donation_date = ? WHERE id = ?", (now, dn["donor_id"]))

        new_filled = dn["units_filled"] + 1
        new_status = "Fulfilled" if new_filled >= dn["units_needed"] else "Partly Filled"
        conn.execute("UPDATE blood_requests SET units_filled = ?, status = ? WHERE id = ?", (new_filled, new_status, request_id))

        expiry = (datetime.now() + timedelta(days=42)).strftime("%Y-%m-%d")
        conn.execute(
            "INSERT INTO blood_stock (hospital_id, donation_id, blood_group, units, expiry_date) VALUES (?,?,?,?,?)",
            (hospital.hospital_id, dn["id"], dn["blood_group"], 1, expiry),
        )

        count = conn.execute("SELECT COUNT(*) FROM donations WHERE donor_id = ? AND status = 'Confirmed'", (dn["donor_id"],)).fetchone()[0]
        if count in (1, 3, 5, 10):
            cert_no = f"BL-{dn['donor_id']}-{count}-{random.randint(1000,9999)}"
            conn.execute(
                "INSERT INTO badges (donor_id, milestone, certificate_no, awarded_at) VALUES (?,?,?,?)",
                (dn["donor_id"], count, cert_no, now),
            )

        NotificationService.notify(
            conn,
            ThankYouNotification(dn["donor_user_id"], {"hospital": hospital.hospital_name, "note": thank_note}),
        )
        conn.commit()
        conn.close()