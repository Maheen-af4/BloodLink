PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    cnic_hash TEXT NOT NULL UNIQUE,
    cnic_masked TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    email_verified INTEGER NOT NULL DEFAULT 0,
    verification_token TEXT,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('donor', 'hospital', 'admin')),
    city TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT
);

CREATE TABLE IF NOT EXISTS donors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE,
    blood_group TEXT NOT NULL,
    phone TEXT NOT NULL,
    last_donation_date TEXT,
    is_available INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS hospitals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE,
    hospital_name TEXT NOT NULL,
    address TEXT NOT NULL,
    is_verified INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS blood_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hospital_id INTEGER NOT NULL,
    blood_group TEXT NOT NULL,
    units_needed INTEGER NOT NULL CHECK(units_needed BETWEEN 1 AND 10),
    units_filled INTEGER NOT NULL DEFAULT 0,
    urgency TEXT NOT NULL CHECK(urgency IN ('Normal', 'Urgent', 'Critical')),
    status TEXT NOT NULL DEFAULT 'Open' CHECK(status IN ('Open', 'Partly Filled', 'Fulfilled', 'Closed', 'Expired')),
    needed_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS donations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL,
    donor_id INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('Accepted', 'Declined', 'Confirmed', 'Cancelled')),
    visit_code TEXT,
    confirmed_at TEXT,
    FOREIGN KEY (request_id) REFERENCES blood_requests(id) ON DELETE CASCADE,
    FOREIGN KEY (donor_id) REFERENCES donors(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    email_status TEXT NOT NULL DEFAULT 'Sent',
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS badges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    donor_id INTEGER NOT NULL,
    milestone INTEGER NOT NULL CHECK(milestone IN (1, 3, 5, 10)),
    certificate_no TEXT NOT NULL,
    awarded_at TEXT NOT NULL,
    FOREIGN KEY (donor_id) REFERENCES donors(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS blood_stock (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hospital_id INTEGER NOT NULL,
    donation_id INTEGER,
    blood_group TEXT NOT NULL,
    units INTEGER NOT NULL,
    expiry_date TEXT NOT NULL,
    FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE CASCADE,
    FOREIGN KEY (donation_id) REFERENCES donations(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS blood_compatibility (
    recipient_group TEXT NOT NULL,
    donor_group TEXT NOT NULL,
    PRIMARY KEY (recipient_group, donor_group)
);

-- 27 compatibility rows per SDS Section 3
INSERT OR IGNORE INTO blood_compatibility (recipient_group, donor_group) VALUES
('A+','A+'),('A+','A-'),('A+','O+'),('A+','O-'),
('A-','A-'),('A-','O-'),
('B+','B+'),('B+','B-'),('B+','O+'),('B+','O-'),
('B-','B-'),('B-','O-'),
('AB+','A+'),('AB+','A-'),('AB+','B+'),('AB+','B-'),
('AB+','AB+'),('AB+','AB-'),('AB+','O+'),('AB+','O-'),
('AB-','AB-'),('AB-','A-'),('AB-','B-'),('AB-','O-'),
('O+','O+'),('O+','O-'),
('O-','O-');