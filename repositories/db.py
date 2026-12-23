import hashlib
import os
import sqlite3
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash

DB_PATH = os.environ.get("BLOODLINK_DB", "bloodlink.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_cnic(cnic: str) -> str:
    return hashlib.sha256(cnic.strip().encode("utf-8")).hexdigest()


def mask_cnic(cnic: str) -> str:
    c = cnic.strip()
    return f"{c[:5]}-*******-{c[-1]}" if len(c) == 15 else "*****"


def init_db():
    conn = get_conn()
    with open("schema.sql", "r", encoding="utf-8") as f:
        conn.executescript(f.read())

    # Seed demo accounts if empty
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        pw = generate_password_hash("Blood1234")
        # 1. Donor
        cur = conn.execute(
            "INSERT INTO users (name, cnic_hash, cnic_masked, email, email_verified, password_hash, role, city) VALUES (?,?,?,?,1,?,?,?)",
            ("Maheen Akbar", hash_cnic("37405-1111111-1"), mask_cnic("37405-1111111-1"), "donor@bloodlink.pk", pw, "donor", "Rawalpindi"),
        )
        conn.execute(
            "INSERT INTO donors (user_id, blood_group, phone, is_available) VALUES (?,?,?,1)",
            (cur.lastrowid, "O-", "0300-1234567"),
        )
        # 2. Verified Hospital
        cur = conn.execute(
            "INSERT INTO users (name, cnic_hash, cnic_masked, email, email_verified, password_hash, role, city) VALUES (?,?,?,?,1,?,?,?)",
            ("Dr. Ahmed Khan", hash_cnic("37405-2222222-2"), mask_cnic("37405-2222222-2"), "hospital@bloodlink.pk", pw, "hospital", "Rawalpindi"),
        )
        h_cur = conn.execute(
            "INSERT INTO hospitals (user_id, hospital_name, address, is_verified) VALUES (?,?,?,1)",
            (cur.lastrowid, "Holy Family Hospital", "Satellite Town, Rawalpindi"),
        )
        h_id = h_cur.lastrowid
        # 3. Admin
        conn.execute(
            "INSERT INTO users (name, cnic_hash, cnic_masked, email, email_verified, password_hash, role, city) VALUES (?,?,?,?,1,?,?,?)",
            ("System Admin", hash_cnic("37405-3333333-3"), mask_cnic("37405-3333333-3"), "admin@bloodlink.pk", pw, "admin", "Rawalpindi"),
        )
        # Seed 1 live Critical request + 1 low-stock item
        future = (datetime.now() + timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M")
        conn.execute(
            "INSERT INTO blood_requests (hospital_id, blood_group, units_needed, units_filled, urgency, status, needed_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (h_id, "A+", 2, 0, "Critical", "Open", future, datetime.now().isoformat(timespec="seconds")),
        )
        conn.execute(
            "INSERT INTO blood_stock (hospital_id, blood_group, units, expiry_date) VALUES (?,?,?,?)",
            (h_id, "O-", 3, (datetime.now() + timedelta(days=20)).strftime("%Y-%m-%d")),
        )
        conn.commit()
    conn.close()