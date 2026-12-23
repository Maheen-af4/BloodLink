from abc import ABC, abstractmethod
from datetime import datetime, timedelta


class User(ABC):
    def __init__(self, row):
        self.id = row["id"]
        self.name = row["name"]
        self.cnic_masked = row["cnic_masked"]
        self.email = row["email"]
        self.role = row["role"]
        self.city = row["city"]
        self.is_active = bool(row["is_active"])
        self.email_verified = bool(row["email_verified"])

    @abstractmethod
    def get_menu_items(self) -> list:
        pass

    def can_post_request(self) -> bool:
        return False


class Donor(User):
    def __init__(self, row, donor_row=None):
        super().__init__(row)
        self.donor_id = donor_row["id"] if donor_row else None
        self.blood_group = donor_row["blood_group"] if donor_row else ""
        self.phone = donor_row["phone"] if donor_row else ""
        self.last_donation_date = donor_row["last_donation_date"] if donor_row else None
        self.is_available = bool(donor_row["is_available"]) if donor_row else True

    def next_eligible_date(self):
        if not self.last_donation_date:
            return None
        last = datetime.fromisoformat(self.last_donation_date)
        next_dt = last + timedelta(days=90)
        return next_dt.strftime("%Y-%m-%d") if datetime.now() < next_dt else None

    def is_eligible(self) -> bool:
        if not self.is_active or not self.is_available:
            return False
        if self.next_eligible_date():
            return False
        return True

    def eligibility_reason(self) -> str:
        if not self.is_active:
            return "Your account is currently deactivated."
        next_date = self.next_eligible_date()
        if next_date:
            return f"In 90-day recovery cooldown (next eligible on {next_date})."
        if not self.is_available:
            return "You turned off 'Available to donate' in your profile."
        return "Eligible to donate now."

    def get_menu_items(self) -> list:
        return [
            ("Dashboard", "/donor/dashboard", "🏠"),
            ("History & Badges", "/donor/history", "🏅"),
            ("Notifications", "/notifications", "🔔"),
            ("Profile", "/donor/profile", "👤"),
        ]


class Hospital(User):
    def __init__(self, row, hosp_row=None):
        super().__init__(row)
        self.hospital_id = hosp_row["id"] if hosp_row else None
        self.hospital_name = hosp_row["hospital_name"] if hosp_row else self.name
        self.address = hosp_row["address"] if hosp_row else ""
        self.is_verified = bool(hosp_row["is_verified"]) if hosp_row else False

    def can_post_request(self) -> bool:
        return self.is_verified

    def get_menu_items(self) -> list:
        return [
            ("Dashboard", "/hospital/dashboard", "🏥"),
            ("Post Request", "/hospital/post", "➕"),
            ("Blood Stock", "/hospital/stock", "🩸"),
            ("Notifications", "/notifications", "🔔"),
        ]


class Admin(User):
    def get_menu_items(self) -> list:
        return [
            ("Dashboard", "/admin/dashboard", "📊"),
            ("Verify Hospitals", "/admin/hospitals", "✅"),
            ("Manage Users", "/admin/users", "👥"),
            ("Reports", "/admin/reports", "📈"),
        ]


class Notification(ABC):
    def __init__(self, user_id: int, context: dict):
        self.user_id = user_id
        self.context = context

    @abstractmethod
    def build_subject(self) -> str: pass

    @abstractmethod
    def build_body(self) -> str: pass


class RequestAlertNotification(Notification):
    def build_subject(self) -> str:
        return f"[{self.context['urgency'].upper()}] {self.context['blood_group']} Blood Needed"
    def build_body(self) -> str:
        return f"{self.context['hospital']} needs {self.context['units']} unit(s) of {self.context['blood_group']} blood."


class VisitCodeNotification(Notification):
    def build_subject(self) -> str:
        return "Your BloodLink 6-Digit Visit Code"
    def build_body(self) -> str:
        return f"Thank you for accepting! Show visit code {self.context['code']} at {self.context['hospital']}."


class ThankYouNotification(Notification):
    def build_subject(self) -> str:
        return "Thank You for Donating Blood!"
    def build_body(self) -> str:
        note = self.context.get("note", "")
        return f"{self.context['hospital']} confirmed your donation. {note}".strip()


class RequestClosedNotification(Notification):
    def build_subject(self) -> str:
        return "Blood Request Closed"
    def build_body(self) -> str:
        return f"The request for {self.context['blood_group']} at {self.context['hospital']} has been closed."