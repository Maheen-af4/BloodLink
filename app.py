import os
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify

from models.errors import BloodLinkError
from repositories.db import init_db, get_conn
from services.core import AuthService, RequestService, DonationService

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "bloodlink-dev-secret-key")
init_db()


def current_user():
    uid = session.get("user_id")
    return AuthService.get_user_object(uid) if uid else None


def role_required(role):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login"))
            if user.role != role:
                return redirect(url_for(f"{user.role}_dashboard"))
            return fn(user, *args, **kwargs)
        return wrapper
    return decorator


@app.context_processor
def inject_globals():
    user = current_user()
    unread = 0
    if user:
        conn = get_conn()
        unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (user.id,)).fetchone()[0]
        conn.close()
    return {"current_user": user, "unread_count": unread}


# --- Global Error Handlers (SDS Section 6) ---
@app.errorhandler(BloodLinkError)
def handle_domain_error(e: BloodLinkError):
    if e.http_status() == 403 and e.__class__.__name__ == "UnverifiedHospitalError":
        return render_template("error.html", code=403, title="Awaiting Admin Verification", message=e.user_message()), 403
    if e.http_status() == 404:
        return render_template("error.html", code=404, title="Not Found", message=e.user_message()), 404
    flash(e.user_message(), "error")
    return redirect(request.referrer or url_for("start"))


@app.errorhandler(404)
def handle_404(e):
    return render_template("error.html", code=404, title="Page Not Found", message="The page you requested does not exist."), 404


@app.errorhandler(500)
def handle_500(e):
    return render_template("error.html", code=500, title="Server Error", message="Something went wrong, please try again"), 500


# --- Auth Routes ---
@app.route("/")
def start():
    user = current_user()
    if user:
        return redirect(url_for(f"{user.role}_dashboard"))
    return render_template("start.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        AuthService.signup(request.form.to_dict())
        flash("Account created & email verified! You can now log in.", "success")
        return redirect(url_for("login"))
    return render_template("signup.html", default_role=request.args.get("role", "donor"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = AuthService.login(request.form.get("cnic", ""), request.form.get("email", ""), request.form.get("password", ""))
        session["user_id"] = user.id
        return redirect(url_for(f"{user.role}_dashboard"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("start"))


# --- Donor Routes ---
@app.route("/donor/dashboard")
@role_required("donor")
def donor_dashboard(user):
    RequestService.expire_old()
    conn = get_conn()
    requests_list = conn.execute(
        """
        SELECT br.*, h.hospital_name, h.address, u.city
        FROM blood_requests br
        JOIN hospitals h ON h.id = br.hospital_id
        JOIN users u ON u.id = h.user_id
        JOIN blood_compatibility bc ON bc.recipient_group = br.blood_group
        WHERE bc.donor_group = ? AND u.city = ? AND br.status IN ('Open', 'Partly Filled')
        ORDER BY CASE br.urgency WHEN 'Critical' THEN 1 WHEN 'Urgent' THEN 2 ELSE 3 END, br.needed_by ASC
        """,
        (user.blood_group, user.city),
    ).fetchall()
    my_accepted = conn.execute(
        """
        SELECT dn.*, br.blood_group, br.urgency, h.hospital_name
        FROM donations dn
        JOIN blood_requests br ON br.id = dn.request_id
        JOIN hospitals h ON h.id = br.hospital_id
        WHERE dn.donor_id = ? AND dn.status = 'Accepted'
        ORDER BY dn.id DESC
        """,
        (user.donor_id,),
    ).fetchall()
    conn.close()
    return render_template("donor_dashboard.html", requests_list=requests_list, my_accepted=my_accepted)


@app.route("/donor/accept/<int:req_id>", methods=["POST"])
@role_required("donor")
def donor_accept(user, req_id):
    code = DonationService.accept(user, req_id)
    flash(f"Request accepted! Your 6-digit visit code is {code}. Show it at the hospital.", "success")
    return redirect(url_for("donor_dashboard"))


@app.route("/donor/decline/<int:req_id>", methods=["POST"])
@role_required("donor")
def donor_decline(user, req_id):
    DonationService.decline(user, req_id)
    flash("Request declined.", "info")
    return redirect(url_for("donor_dashboard"))


@app.route("/donor/profile", methods=["GET", "POST"])
@role_required("donor")
def donor_profile(user):
    if request.method == "POST":
        conn = get_conn()
        conn.execute(
            "UPDATE donors SET blood_group = ?, phone = ?, is_available = ? WHERE id = ?",
            (request.form["blood_group"], request.form["phone"], 1 if request.form.get("is_available") else 0, user.donor_id),
        )
        conn.execute("UPDATE users SET city = ? WHERE id = ?", (request.form["city"], user.id))
        conn.commit()
        conn.close()
        flash("Profile updated!", "success")
        return redirect(url_for("donor_profile"))
    return render_template("donor_profile.html")


@app.route("/donor/history")
@role_required("donor")
def donor_history(user):
    conn = get_conn()
    history = conn.execute(
        """
        SELECT dn.*, br.blood_group, h.hospital_name
        FROM donations dn
        JOIN blood_requests br ON br.id = dn.request_id
        JOIN hospitals h ON h.id = br.hospital_id
        WHERE dn.donor_id = ? AND dn.status = 'Confirmed'
        ORDER BY dn.confirmed_at DESC
        """,
        (user.donor_id,),
    ).fetchall()
    badges = conn.execute("SELECT * FROM badges WHERE donor_id = ? ORDER BY milestone ASC", (user.donor_id,)).fetchall()
    conn.close()
    return render_template("donor_history.html", history=history, badges=badges)


# --- Hospital Routes ---
@app.route("/hospital/dashboard")
@role_required("hospital")
def hospital_dashboard(user):
    RequestService.expire_old()
    conn = get_conn()
    reqs = conn.execute("SELECT * FROM blood_requests WHERE hospital_id = ? ORDER BY id DESC", (user.hospital_id,)).fetchall()
    low_stock = conn.execute(
        "SELECT blood_group, SUM(units) AS total FROM blood_stock WHERE hospital_id = ? GROUP BY blood_group HAVING total < 5",
        (user.hospital_id,),
    ).fetchall()
    conn.close()
    return render_template("hospital_dashboard.html", reqs=reqs, low_stock=low_stock)


@app.route("/hospital/post", methods=["GET", "POST"])
@role_required("hospital")
def hospital_post(user):
    if not user.can_post_request():
        return render_template("error.html", code=403, title="Awaiting Admin Verification", message="Your hospital account is awaiting admin verification before posting blood requests."), 403
    if request.method == "POST":
        RequestService.create_request(
            user,
            request.form["blood_group"],
            int(request.form["units"]),
            request.form["urgency"],
            request.form["needed_by"],
        )
        flash("Blood request posted and matching donors notified!", "success")
        return redirect(url_for("hospital_dashboard"))
    return render_template("hospital_post.html")


@app.route("/hospital/request/<int:req_id>")
@role_required("hospital")
def hospital_request_detail(user, req_id):
    conn = get_conn()
    req = conn.execute("SELECT * FROM blood_requests WHERE id = ? AND hospital_id = ?", (req_id, user.hospital_id)).fetchone()
    donors = conn.execute(
        """
        SELECT dn.*, u.name, d.blood_group, d.phone
        FROM donations dn
        JOIN donors d ON d.id = dn.donor_id
        JOIN users u ON u.id = d.user_id
        WHERE dn.request_id = ?
        ORDER BY dn.id DESC
        """,
        (req_id,),
    ).fetchall()
    conn.close()
    return render_template("hospital_request_detail.html", req=req, donors=donors)


@app.route("/hospital/confirm/<int:req_id>", methods=["POST"])
@role_required("hospital")
def hospital_confirm(user, req_id):
    DonationService.confirm(req_id, request.form.get("visit_code", ""), user, request.form.get("thank_note", ""))
    flash("Donation confirmed! Stock updated and thank-you sent to donor.", "success")
    return redirect(url_for("hospital_request_detail", req_id=req_id))


@app.route("/hospital/close/<int:req_id>", methods=["POST"])
@role_required("hospital")
def hospital_close(user, req_id):
    RequestService.close_request(req_id, user)
    flash("Request closed and pending donors notified.", "info")
    return redirect(url_for("hospital_dashboard"))


@app.route("/hospital/stock", methods=["GET", "POST"])
@role_required("hospital")
def hospital_stock(user):
    conn = get_conn()
    if request.method == "POST":
        conn.execute(
            "INSERT INTO blood_stock (hospital_id, blood_group, units, expiry_date) VALUES (?,?,?,?)",
            (user.hospital_id, request.form["blood_group"], int(request.form["units"]), request.form["expiry_date"]),
        )
        conn.commit()
        flash("Blood stock updated.", "success")
        return redirect(url_for("hospital_stock"))
    stock = conn.execute("SELECT * FROM blood_stock WHERE hospital_id = ? ORDER BY expiry_date ASC", (user.hospital_id,)).fetchall()
    conn.close()
    return render_template("hospital_stock.html", stock=stock)


# --- Admin Routes ---
@app.route("/admin/dashboard")
@role_required("admin")
def admin_dashboard(user):
    conn = get_conn()
    stats = {
        "users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "pending_hospitals": conn.execute("SELECT COUNT(*) FROM hospitals WHERE is_verified = 0").fetchone()[0],
        "open_requests": conn.execute("SELECT COUNT(*) FROM blood_requests WHERE status IN ('Open','Partly Filled')").fetchone()[0],
        "confirmed_donations": conn.execute("SELECT COUNT(*) FROM donations WHERE status = 'Confirmed'").fetchone()[0],
    }
    conn.close()
    return render_template("admin_dashboard.html", stats=stats)


@app.route("/admin/hospitals", methods=["GET", "POST"])
@role_required("admin")
def admin_hospitals(user):
    conn = get_conn()
    if request.method == "POST":
        conn.execute("UPDATE hospitals SET is_verified = ? WHERE id = ?", (int(request.form["verify"]), int(request.form["hospital_id"])))
        conn.commit()
        flash("Hospital verification status updated.", "success")
        return redirect(url_for("admin_hospitals"))
    hospitals = conn.execute(
        "SELECT h.*, u.name AS rep_name, u.email, u.city FROM hospitals h JOIN users u ON u.id = h.user_id ORDER BY h.is_verified ASC"
    ).fetchall()
    conn.close()
    return render_template("admin_hospitals.html", hospitals=hospitals)


@app.route("/admin/users", methods=["GET", "POST"])
@role_required("admin")
def admin_users(user):
    conn = get_conn()
    if request.method == "POST":
        conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (int(request.form["active"]), int(request.form["user_id"])))
        conn.commit()
        flash("User status updated.", "success")
        return redirect(url_for("admin_users"))
    users = conn.execute("SELECT * FROM users ORDER BY id DESC").fetchall()
    conn.close()
    return render_template("admin_users.html", users=users)


@app.route("/admin/reports")
@role_required("admin")
def admin_reports(user):
    conn = get_conn()
    by_status = conn.execute("SELECT status, COUNT(*) AS cnt FROM blood_requests GROUP BY status").fetchall()
    by_group = conn.execute(
        "SELECT br.blood_group, COUNT(*) AS cnt FROM donations dn JOIN blood_requests br ON br.id = dn.request_id WHERE dn.status = 'Confirmed' GROUP BY br.blood_group"
    ).fetchall()
    conn.close()
    return render_template("admin_reports.html", by_status=by_status, by_group=by_group)


# --- Shared Notifications & Live 5s Polling API (FR-15) ---
@app.route("/notifications")
def notifications():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    conn = get_conn()
    items = conn.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC", (user.id,)).fetchall()
    conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user.id,))
    conn.commit()
    conn.close()
    return render_template("notifications.html", items=items)


@app.route("/api/live")
def api_live():
    user = current_user()
    if not user:
        return jsonify({"unread": 0, "open_requests": 0})
    RequestService.expire_old()
    conn = get_conn()
    unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (user.id,)).fetchone()[0]
    open_reqs = conn.execute("SELECT COUNT(*) FROM blood_requests WHERE status IN ('Open','Partly Filled')").fetchone()[0]
    conn.close()
    return jsonify({"unread": unread, "open_requests": open_reqs})


if __name__ == "__main__":
    app.run(debug=True)