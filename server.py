import datetime
import decimal
import re
from functools import wraps
from flask import Flask, jsonify, redirect, request, send_from_directory, session
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException
import mysql.connector

# ---------- DATABASE CONFIGURATION ----------
DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root", 
    "password": "",  # Apna MySQL password yahan likho
    "database": "kashmir_cabs",
}

app = Flask(__name__, static_folder=None)
app.secret_key = "kashmir-cabs-project-secret"


# Lets jsonify() send MySQL TIME (journey_time) and DECIMAL values.
# Without this, /api/data fails with "timedelta is not JSON serializable"
# as soon as one booking exists.
class CabJSON(DefaultJSONProvider):
    @staticmethod
    def default(o):
        if isinstance(o, datetime.timedelta):
            return str(o)
        if isinstance(o, decimal.Decimal):
            return float(o)
        return DefaultJSONProvider.default(o)


app.json = CabJSON(app)


# ---------- DATABASE CONNECTION ----------
def run(sql, params=(), fetch=False):
    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, params)

        if fetch:
            return cur.fetchall()

        conn.commit()
        return cur.lastrowid

    finally:
        conn.close()


# ---------- LOGIN PROTECTION ----------
def guard(role, page=False):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if session.get("role") != role:
                if page:
                    return redirect("/login")
                return jsonify(error="Please log in."), 401
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def logged_in(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "role" not in session:
            return jsonify(error="Please log in."), 401
        return fn(*args, **kwargs)
    return wrapper


def home_for(role):
    return {"admin": "/admin", "driver": "/driver"}.get(role, "/user")


# ---------- NOTIFICATIONS (bell icon on the user dashboard) ----------
BOOKING_NOTE = {
    "Confirmed": "Your booking #{id} is confirmed.",
    "Cancelled": "Your booking #{id} was cancelled.",
    "Completed": "Your trip #{id} is completed. Tap Rate driver to tell us how it went.",
}
RIDE_NOTE = {
    "Completed": "Your custom ride #{id} is completed. Tap Rate driver to tell us how it went.",
    "Cancelled": "Your custom ride #{id} was cancelled.",
}


def notify(user_id, message):
    # a failed notification must never break the real action
    try:
        run("INSERT INTO notifications (user_id, message) VALUES (%s, %s)",
            (user_id, message[:255]))
    except Exception:
        pass


def notify_booking(booking_id, status):
    text = BOOKING_NOTE.get(status)
    if not text:
        return
    rows = run("SELECT user_id FROM bookings WHERE booking_id=%s", (booking_id,), fetch=True)
    if rows:
        notify(rows[0]["user_id"], text.format(id=booking_id))


def notify_ride(rid, text):
    rows = run("SELECT user_id FROM ride_requests WHERE request_id=%s", (rid,), fetch=True)
    if rows:
        notify(rows[0]["user_id"], text)


# ---------- PAGES ----------
@app.route("/")
def home():
    if "role" in session:
        return redirect(home_for(session["role"]))
    return redirect("/login")


@app.route("/login")
def login_page():
    if "role" in session:
        return redirect(home_for(session["role"]))
    return send_from_directory(".", "login.html")


@app.route("/admin")
@guard("admin", page=True)
def admin_page():
    return send_from_directory(".", "index.html")


@app.route("/user")
@guard("user", page=True)
def user_page():
    return send_from_directory(".", "user.html")


@app.route("/driver")
@guard("driver", page=True)
def driver_page():
    return send_from_directory(".", "driver.html")


# ---------- LOGIN (5 wrong tries = 30 minute lock) ----------
MAX_LOGIN_ATTEMPTS = 5
LOCK_MINUTES = 30


def minutes_text(seconds):
    m = max(1, -(-int(seconds) // 60))  # round up
    return f"{m} minute" + ("" if m == 1 else "s")


def login_key():
    """(username, ip) the attempts are counted for. Lower case, so Admin and admin share one counter."""
    d = request.get_json(silent=True) or {}
    return str(d.get("username") or "").strip().lower()[:30], (request.remote_addr or "unknown")[:45]


@app.route("/api/login", methods=["POST"])
def login():
    d = request.get_json() or {}
    key_user, key_ip = login_key()

    # 1. still locked?
    lock = run(
        """
        SELECT TIMESTAMPDIFF(SECOND, NOW(), locked_until) AS secs
        FROM login_attempts WHERE username = %s AND ip = %s
        """,
        (key_user, key_ip),
        fetch=True
    )
    if lock and lock[0]["secs"] is not None and lock[0]["secs"] > 0:
        return jsonify(error=f"Too many wrong attempts. Try again in {minutes_text(lock[0]['secs'])}."), 429

    rows = run(
        """
        SELECT user_id, username, full_name, role
        FROM users
        WHERE username = %s
        AND password_hash = SHA2(%s, 256)
        AND role = %s
        """,
        (d.get("username"), d.get("password"), d.get("role")),
        fetch=True,
    )

    if not rows:
        # 2. wrong login: count it (unknown usernames are counted too, so nobody can tell which ones exist)
        run(
            """
            INSERT INTO login_attempts (username, ip, failed_count, last_failed)
            VALUES (%s, %s, 1, NOW())
            ON DUPLICATE KEY UPDATE
                failed_count = IF(last_failed < NOW() - INTERVAL %s MINUTE, 1, failed_count + 1),
                last_failed = NOW()
            """,
            (key_user, key_ip, LOCK_MINUTES)
        )
        run("DELETE FROM login_attempts WHERE last_failed < NOW() - INTERVAL 1 DAY")

        tries = run("SELECT failed_count FROM login_attempts WHERE username = %s AND ip = %s",
                    (key_user, key_ip), fetch=True)
        used = int(tries[0]["failed_count"]) if tries else 1

        if used >= MAX_LOGIN_ATTEMPTS:
            run("UPDATE login_attempts SET locked_until = NOW() + INTERVAL %s MINUTE "
                "WHERE username = %s AND ip = %s", (LOCK_MINUTES, key_user, key_ip))
            return jsonify(error=f"Too many wrong attempts. Try again in {LOCK_MINUTES} minutes."), 429

        left = MAX_LOGIN_ATTEMPTS - used
        return jsonify(error=f"Wrong username, password or role. {left} {'attempt' if left == 1 else 'attempts'} left."), 401

    # 3. correct login: reset the counter
    run("DELETE FROM login_attempts WHERE username = %s AND ip = %s", (key_user, key_ip))

    u = rows[0]

    session["user_id"] = u["user_id"]
    session["username"] = u["username"]
    session["full_name"] = u["full_name"]
    session["role"] = u["role"]

    # Drivers also need their driver profile id in the session
    if u["role"] == "driver":
        drv = run(
            "SELECT driver_id, approval_status FROM drivers WHERE user_id = %s",
            (u["user_id"],),
            fetch=True
        )
        if not drv:
            session.clear()
            return jsonify(error="No driver profile is linked to this account. Contact the admin."), 403
        if drv[0]["approval_status"] == "Pending":
            session.clear()
            return jsonify(error="Your driver account is waiting for admin approval. Please try again later."), 403
        if drv[0]["approval_status"] == "Rejected":
            session.clear()
            return jsonify(error="Your driver application was rejected. Please contact the admin."), 403
        session["driver_id"] = drv[0]["driver_id"]

    return jsonify(redirect=home_for(u["role"]))


# ---------- REGISTER (Create Account button on the login page) ----------
@app.route("/api/register", methods=["POST"])
def register():
    d = request.get_json() or {}

    name = (d.get("name") or "").strip()
    username = (d.get("username") or "").strip()
    email = (d.get("email") or "").strip()
    password = d.get("password") or ""

    if not name or not username or not email or not password:
        return jsonify(error="Please fill all the fields."), 400

    if len(username) > 30 or len(name) > 100:
        return jsonify(error="Name or username is too long."), 400

    if "@" not in email:
        return jsonify(error="Please enter a valid email address."), 400

    if len(password) < 8:
        return jsonify(error="Password must be at least 8 characters."), 400

    try:
        # New accounts are always normal users, never admins.
        run(
            """
            INSERT INTO users (username, password_hash, full_name, role)
            VALUES (%s, SHA2(%s, 256), %s, 'user')
            """,
            (username, password, name)
        )
    except mysql.connector.errors.IntegrityError:
        return jsonify(error="This username is already taken."), 409

    return jsonify(message="Account created! Click 'Login Here' and sign in."), 201


# ---------- REGISTER DRIVER (Create Account on the Driver tab) ----------
@app.route("/api/register-driver", methods=["POST"])
def register_driver():
    d = request.get_json() or {}

    name = (d.get("name") or "").strip()
    username = (d.get("username") or "").strip()
    phone = re.sub(r"[\s-]", "", d.get("phone") or "")
    license_no = (d.get("license_no") or "").strip().upper()
    password = d.get("password") or ""

    if not name or not username or not phone or not license_no or not password:
        return jsonify(error="Please fill all the fields."), 400

    if len(username) > 30 or len(name) > 100:
        return jsonify(error="Name or username is too long."), 400

    if not re.fullmatch(r"\d{10,15}", phone):
        return jsonify(error="Enter a valid phone number (10 to 15 digits)."), 400

    if len(license_no) > 30:
        return jsonify(error="License number is too long."), 400

    if len(password) < 8:
        return jsonify(error="Password must be at least 8 characters."), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        cur = conn.cursor(dictionary=True)

        cur.execute("SELECT 1 FROM users WHERE username = %s", (username,))
        if cur.fetchall():
            return jsonify(error="This username is already taken."), 409

        cur.execute("SELECT 1 FROM drivers WHERE phone = %s", (phone,))
        if cur.fetchall():
            return jsonify(error="A driver with this phone number already exists."), 409

        cur.execute("SELECT 1 FROM drivers WHERE license_no = %s", (license_no,))
        if cur.fetchall():
            return jsonify(error="A driver with this license number already exists."), 409

        # Login account (role = driver) + driver profile, saved together
        cur.execute(
            """
            INSERT INTO users (username, password_hash, full_name, role)
            VALUES (%s, SHA2(%s, 256), %s, 'driver')
            """,
            (username, password, name)
        )
        new_user_id = cur.lastrowid

        cur.execute(
            """
            INSERT INTO drivers (name, phone, license_no, user_id, approval_status)
            VALUES (%s, %s, %s, %s, 'Pending')
            """,
            (name, phone, license_no, new_user_id)
        )
        conn.commit()

    except mysql.connector.errors.IntegrityError:
        conn.rollback()
        return jsonify(error="Username, phone or license number is already registered."), 409
    finally:
        conn.close()

    return jsonify(message="Application sent! You can log in once the admin approves your account."), 201


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify(ok=True)


@app.route("/api/me")
@logged_in
def me():
    return jsonify(
        name=session["full_name"],
        role=session["role"]
    )


# ---------- FARE RATES ----------
def get_rates():
    rate = run(
        "SELECT base_fare, per_km FROM charges WHERE charge_id = 1",
        fetch=True
    )

    routes = run(
        """
        SELECT
            l1.location_name AS pickup,
            l2.location_name AS dropoff,
            r.distance_km,
            ROUND(c.base_fare + r.distance_km * c.per_km, 2) AS fare
        FROM routes r
        JOIN locations l1 ON r.pickup_location = l1.location_id
        JOIN locations l2 ON r.drop_location = l2.location_id
        CROSS JOIN charges c
        WHERE c.charge_id = 1
        ORDER BY r.distance_km
        """,
        fetch=True
    )

    return {
        "base_fare": float(rate[0]["base_fare"]),
        "per_km": float(rate[0]["per_km"]),
        "routes": [
            {
                "from": r["pickup"],
                "to": r["dropoff"],
                "km": float(r["distance_km"]),
                "fare": float(r["fare"])
            }
            for r in routes
        ]
    }


@app.route("/api/rates")
@logged_in
def rates():
    return jsonify(get_rates())


@app.route("/api/rates", methods=["PUT"])
@guard("admin")
def update_rates():
    d = request.get_json() or {}

    base = float(d.get("base_fare", 0))
    per_km = float(d.get("per_km", 0))

    if base < 0 or per_km <= 0:
        return jsonify(error="Invalid fare rates."), 400

    run(
        "UPDATE charges SET base_fare=%s, per_km=%s WHERE charge_id=1",
        (base, per_km)
    )

    return jsonify(ok=True)


# ---------- LOCATIONS ----------
@app.route("/api/locations")
@logged_in
def get_locations():
    locations = run(
        "SELECT * FROM locations ORDER BY location_name",
        fetch=True
    )

    return jsonify([
        {
            "id": r["location_id"],
            "name": r["location_name"],
            "district": r["district"]
        }
        for r in locations
    ])


# ---------- VEHICLES ----------
@app.route("/api/vehicles")
@logged_in
def get_vehicles():
    vehicles = run(
        """
        SELECT v.vehicle_id, v.vehicle_name, v.model, v.registration_no,
               v.seats, v.ac, v.base_fare, v.per_km, v.image_url, v.status,
               v.driver_id, dr.name AS driver_name
        FROM vehicles v
        LEFT JOIN drivers dr ON v.driver_id = dr.driver_id
        ORDER BY v.vehicle_id
        """,
        fetch=True
    )

    return jsonify([
        {
            "id": v["vehicle_id"],
            "name": v["vehicle_name"],
            "model": v["model"],
            "registration": v["registration_no"],
            "seats": v["seats"],
            "ac": v["ac"],
            "base_fare": float(v["base_fare"]),
            "per_km": float(v["per_km"]),
            "image": v["image_url"],
            "status": v["status"],
            "driver_id": v["driver_id"],
            "driver": v["driver_name"]
        }
        for v in vehicles
    ])


# ---------- USER BOOKINGS ----------
@app.route("/api/bookings", methods=["POST"])
@guard("user")
def create_booking():
    d = request.get_json() or {}

    required = [
        "vehicle_id", "passenger_name", "phone",
        "pickup_location", "drop_location",
        "journey_date", "journey_time", "distance_km"
    ]

    if any(not d.get(field) for field in required):
        return jsonify(error="Please fill all booking details."), 400

    if d["pickup_location"] == d["drop_location"]:
        return jsonify(error="Pickup and drop locations cannot be the same."), 400

    if len(str(d["phone"]).strip()) > 15:
        return jsonify(error="Phone number is too long."), 400

    try:
        journey_day = datetime.date.fromisoformat(str(d["journey_date"]))
    except ValueError:
        return jsonify(error="Invalid journey date."), 400

    if journey_day < datetime.date.today():
        return jsonify(error="Journey date cannot be in the past."), 400

    try:
        distance = float(d["distance_km"])
    except (TypeError, ValueError):
        return jsonify(error="Invalid journey distance."), 400

    if distance <= 0:
        return jsonify(error="Invalid journey distance."), 400

    # If this pickup/drop pair is a known route, the stored distance is used
    # (so the fare cannot be changed from the browser).
    route = run(
        """
        SELECT distance_km FROM routes
        WHERE (pickup_location = %s AND drop_location = %s)
           OR (pickup_location = %s AND drop_location = %s)
        LIMIT 1
        """,
        (d["pickup_location"], d["drop_location"],
         d["drop_location"], d["pickup_location"]),
        fetch=True
    )

    if route:
        distance = float(route[0]["distance_km"])

    vehicles = run(
        "SELECT * FROM vehicles WHERE vehicle_id=%s AND status='Available'",
        (d["vehicle_id"],),
        fetch=True
    )

    if not vehicles:
        return jsonify(error="This vehicle is not available."), 400

    vehicle = vehicles[0]
    fare = float(vehicle["base_fare"]) + distance * float(vehicle["per_km"])

    booking_id = run(
        """
        INSERT INTO bookings (
            user_id, vehicle_id, passenger_name, phone,
            pickup_location, drop_location,
            journey_date, journey_time,
            distance_km, total_fare, booking_status
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'Pending')
        """,
        (
            session["user_id"],
            d["vehicle_id"],
            d["passenger_name"],
            d["phone"],
            d["pickup_location"],
            d["drop_location"],
            d["journey_date"],
            d["journey_time"],
            distance,
            fare
        )
    )

    return jsonify(
        ok=True,
        booking_id=booking_id,
        total_fare=round(fare, 2),
        status="Pending"
    ), 201


# ---------- VIEW BOOKINGS ----------
@app.route("/api/bookings")
@logged_in
def get_bookings():
    if session["role"] == "admin":
        rows = run(
            """
            SELECT b.*, v.vehicle_name, u.username, dr.name AS driver_name
            FROM bookings b
            JOIN vehicles v ON b.vehicle_id = v.vehicle_id
            JOIN users u ON b.user_id = u.user_id
            LEFT JOIN drivers dr ON v.driver_id = dr.driver_id
            ORDER BY b.booking_date DESC
            """,
            fetch=True
        )
    elif session["role"] == "driver":
        # A driver only sees bookings made for the vehicle(s) assigned to him
        rows = run(
            """
            SELECT b.*, v.vehicle_name, u.username
            FROM bookings b
            JOIN vehicles v ON b.vehicle_id = v.vehicle_id
            JOIN users u ON b.user_id = u.user_id
            WHERE v.driver_id = %s
            ORDER BY b.journey_date, b.journey_time
            """,
            (session["driver_id"],),
            fetch=True
        )
    else:
        rows = run(
            """
            SELECT b.*, v.vehicle_name, v.registration_no,
                   dr.name AS driver_name, dr.phone AS driver_phone
            FROM bookings b
            JOIN vehicles v ON b.vehicle_id = v.vehicle_id
            LEFT JOIN drivers dr ON v.driver_id = dr.driver_id
            WHERE b.user_id = %s
            ORDER BY b.booking_date DESC
            """,
            (session["user_id"],),
            fetch=True
        )

    result = []

    for b in rows:
        result.append({
            "id": b["booking_id"],
            "vehicle": b["vehicle_name"],
            "passenger": b["passenger_name"],
            "phone": b["phone"],
            "pickup": b["pickup_location"],
            "drop": b["drop_location"],
            "date": str(b["journey_date"]),
            "time": str(b["journey_time"]),
            "distance": float(b["distance_km"]),
            "fare": float(b["total_fare"]),
            "status": b["booking_status"],
            "username": b.get("username"),
            "driver": b.get("driver_name"),
            "driver_phone": b.get("driver_phone"),
            "vehicle_reg": b.get("registration_no"),
            "arrived": b.get("arrived_at") is not None
        })

    return jsonify(result)


# ---------- ADMIN: UPDATE BOOKING STATUS ----------
@app.route("/api/bookings/<int:booking_id>/status", methods=["PUT"])
@guard("admin")
def update_booking_status(booking_id):
    d = request.get_json() or {}
    status = d.get("status")

    allowed = ["Pending", "Confirmed", "Cancelled", "Completed"]

    if status not in allowed:
        return jsonify(error="Invalid booking status."), 400

    before = run("SELECT booking_status FROM bookings WHERE booking_id=%s",
                 (booking_id,), fetch=True)
    if not before:
        return jsonify(error="Booking not found."), 404

    run(
        "UPDATE bookings SET booking_status=%s WHERE booking_id=%s",
        (status, booking_id)
    )
    if before[0]["booking_status"] != status:
        notify_booking(booking_id, status)

    return jsonify(ok=True)


# ---------- DRIVER: OWN PROFILE ----------
@app.route("/api/driver/profile")
@guard("driver")
def driver_profile():
    rows = run(
        "SELECT driver_id, name, phone, license_no, status FROM drivers WHERE driver_id = %s",
        (session["driver_id"],),
        fetch=True
    )

    vehicles = run(
        """
        SELECT vehicle_name, model, registration_no, seats, ac, status
        FROM vehicles WHERE driver_id = %s ORDER BY vehicle_id
        """,
        (session["driver_id"],),
        fetch=True
    )

    my_routes = run(
        """
        SELECT l1.location_name AS pickup, l2.location_name AS dropoff, r.distance_km
        FROM driver_routes dr
        JOIN routes r ON dr.route_id = r.route_id
        JOIN locations l1 ON r.pickup_location = l1.location_id
        JOIN locations l2 ON r.drop_location = l2.location_id
        WHERE dr.driver_id = %s
        ORDER BY r.distance_km
        """,
        (session["driver_id"],),
        fetch=True
    )

    rt = run(
        "SELECT ROUND(AVG(stars), 1) AS avg_stars, COUNT(*) AS n FROM ratings WHERE driver_id = %s",
        (session["driver_id"],),
        fetch=True
    )[0]

    p = rows[0]
    return jsonify(
        rating=float(rt["avg_stars"]) if rt["avg_stars"] is not None else None,
        rating_count=int(rt["n"]),
        id=p["driver_id"],
        name=p["name"],
        phone=p["phone"],
        license_no=p["license_no"],
        status=p["status"],
        routes=[
            {"from": r["pickup"], "to": r["dropoff"], "km": float(r["distance_km"])}
            for r in my_routes
        ],
        vehicles=[
            {
                "name": v["vehicle_name"],
                "model": v["model"],
                "registration": v["registration_no"],
                "seats": v["seats"],
                "ac": v["ac"],
                "status": v["status"]
            }
            for v in vehicles
        ]
    )


# ---------- DRIVER: CONFIRM / DECLINE / COMPLETE HIS OWN BOOKINGS ----------
@app.route("/api/driver/bookings/<int:booking_id>/status", methods=["PUT"])
@guard("driver")
def driver_update_booking(booking_id):
    d = request.get_json() or {}
    status = d.get("status")

    rows = run(
        """
        SELECT b.booking_status
        FROM bookings b
        JOIN vehicles v ON b.vehicle_id = v.vehicle_id
        WHERE b.booking_id = %s AND v.driver_id = %s
        """,
        (booking_id, session["driver_id"]),
        fetch=True
    )

    if not rows:
        return jsonify(error="This booking is not assigned to you."), 404

    current = rows[0]["booking_status"]
    allowed = {
        "Pending": ["Confirmed", "Cancelled"],
        "Confirmed": ["Completed", "Cancelled"],
    }

    if status not in allowed.get(current, []):
        return jsonify(error=f"A {current} booking cannot be changed to {status}."), 400

    run(
        "UPDATE bookings SET booking_status=%s WHERE booking_id=%s",
        (status, booking_id)
    )
    notify_booking(booking_id, status)

    return jsonify(ok=True)


# ---------- ADMIN: ALL USER ACCOUNTS ----------
@app.route("/api/users")
@guard("admin")
def get_users():
    # password_hash is deliberately NOT selected - it never leaves the server
    rows = run(
        """
        SELECT u.user_id, u.username, u.full_name, u.role,
               COUNT(b.booking_id) AS bookings,
               (SELECT COUNT(*) FROM login_attempts la
                 WHERE la.username = LOWER(u.username) AND la.locked_until > NOW()) AS locked
        FROM users u
        LEFT JOIN bookings b ON b.user_id = u.user_id
        GROUP BY u.user_id, u.username, u.full_name, u.role
        ORDER BY u.user_id
        """,
        fetch=True
    )

    return jsonify([
        {
            "id": r["user_id"],
            "username": r["username"],
            "name": r["full_name"],
            "role": r["role"],
            "bookings": int(r["bookings"]),
            "locked": int(r["locked"]) > 0
        }
        for r in rows
    ])


# ---------- ADMIN: UNLOCK A LOCKED-OUT ACCOUNT ----------
@app.route("/api/users/<int:user_id>/unlock", methods=["PUT"])
@guard("admin")
def unlock_user(user_id):
    rows = run("SELECT username FROM users WHERE user_id=%s", (user_id,), fetch=True)
    if not rows:
        return jsonify(error="User not found."), 404
    run("DELETE FROM login_attempts WHERE username = %s", (rows[0]["username"].lower(),))
    return jsonify(ok=True)


# ---------- ADMIN DATA ----------
@app.route("/api/data")
@guard("admin")
def get_data():
    locations = run(
        "SELECT * FROM locations ORDER BY location_id",
        fetch=True
    )

    drivers = run(
        """
        SELECT d.driver_id, d.name, d.phone, d.license_no, d.status, d.approval_status,
               (SELECT username FROM users u WHERE u.user_id = d.user_id) AS username,
               (SELECT ROUND(AVG(r.stars), 1) FROM ratings r WHERE r.driver_id = d.driver_id) AS rating,
               (SELECT COUNT(*) FROM ratings r WHERE r.driver_id = d.driver_id) AS rating_count,
               (SELECT GROUP_CONCAT(v.vehicle_name SEPARATOR ', ')
                  FROM vehicles v WHERE v.driver_id = d.driver_id) AS vehicles
        FROM drivers d
        ORDER BY d.driver_id
        """,
        fetch=True
    )

    # routes assigned to each driver (driver_routes table)
    assigned = run(
        """
        SELECT dr.driver_id, r.route_id, l1.location_name AS pickup, l2.location_name AS dropoff
        FROM driver_routes dr
        JOIN routes r ON dr.route_id = r.route_id
        JOIN locations l1 ON r.pickup_location = l1.location_id
        JOIN locations l2 ON r.drop_location = l2.location_id
        ORDER BY dr.driver_id, r.route_id
        """,
        fetch=True
    )
    for d in drivers:
        mine = [a for a in assigned if a["driver_id"] == d["driver_id"]]
        d["route_ids"] = [a["route_id"] for a in mine]
        d["routes"] = ", ".join(f'{a["pickup"]} - {a["dropoff"]}' for a in mine)
        v = run("SELECT vehicle_id FROM vehicles WHERE driver_id=%s LIMIT 1",
                (d["driver_id"],), fetch=True)
        d["vehicle_id"] = v[0]["vehicle_id"] if v else None

    vehicles = run(
        "SELECT * FROM vehicles ORDER BY vehicle_id",
        fetch=True
    )

    bookings = run(
        """
        SELECT b.*, v.vehicle_name, u.username
        FROM bookings b
        JOIN vehicles v ON b.vehicle_id = v.vehicle_id
        JOIN users u ON b.user_id = u.user_id
        ORDER BY b.booking_date DESC
        """,
        fetch=True
    )

    return jsonify(
        locations=locations,
        drivers=drivers,
        vehicles=vehicles,
        bookings=bookings,
        rates=get_rates(),
        me=session["full_name"]
    )


# ---------- ADMIN: VEHICLE STATUS ----------
@app.route("/api/vehicles/<int:vehicle_id>/status", methods=["PUT"])
@guard("admin")
def update_vehicle_status(vehicle_id):
    d = request.get_json() or {}
    status = d.get("status")

    if status not in ["Available", "Booked", "Maintenance"]:
        return jsonify(error="Invalid vehicle status."), 400

    run(
        "UPDATE vehicles SET status=%s WHERE vehicle_id=%s",
        (status, vehicle_id)
    )

    return jsonify(ok=True)


# ---------- ADMIN: ASSIGN A DRIVER TO A VEHICLE ----------
@app.route("/api/vehicles/<int:vehicle_id>/driver", methods=["PUT"])
@guard("admin")
def update_vehicle_driver(vehicle_id):
    d = request.get_json() or {}
    driver_id = d.get("driver_id") or None

    if driver_id is not None:
        found = run(
            "SELECT 1 FROM drivers WHERE driver_id=%s AND approval_status='Approved'",
            (driver_id,),
            fetch=True
        )
        if not found:
            return jsonify(error="Driver not found or not approved yet."), 404

    run(
        "UPDATE vehicles SET driver_id=%s WHERE vehicle_id=%s",
        (driver_id, vehicle_id)
    )

    return jsonify(ok=True)


# ---------- ADMIN: LIST ALL ROUTES (with ids) ----------
@app.route("/api/admin/routes")
@guard("admin")
def admin_routes():
    rows = run(
        """
        SELECT r.route_id, l1.location_name AS pickup, l2.location_name AS dropoff, r.distance_km
        FROM routes r
        JOIN locations l1 ON r.pickup_location = l1.location_id
        JOIN locations l2 ON r.drop_location = l2.location_id
        ORDER BY r.route_id
        """,
        fetch=True
    )
    return jsonify([
        {"id": r["route_id"], "from": r["pickup"], "to": r["dropoff"], "km": float(r["distance_km"])}
        for r in rows
    ])


# ---------- ADMIN: ASSIGN A VEHICLE TO A DRIVER ----------
@app.route("/api/drivers/<int:driver_id>/vehicle", methods=["PUT"])
@guard("admin")
def assign_driver_vehicle(driver_id):
    d = request.get_json() or {}
    vehicle_id = d.get("vehicle_id") or None

    if not run("SELECT 1 FROM drivers WHERE driver_id=%s AND approval_status='Approved'", (driver_id,), fetch=True):
        return jsonify(error="Driver not found or not approved yet."), 404

    if vehicle_id is not None:
        if not run("SELECT 1 FROM vehicles WHERE vehicle_id=%s", (vehicle_id,), fetch=True):
            return jsonify(error="Vehicle not found."), 404

    # a driver drives one vehicle: free his old one, then give him the new one
    run("UPDATE vehicles SET driver_id=NULL WHERE driver_id=%s", (driver_id,))
    if vehicle_id is not None:
        run("UPDATE vehicles SET driver_id=%s WHERE vehicle_id=%s", (driver_id, vehicle_id))

    return jsonify(ok=True)


# ---------- ADMIN: APPROVE / REJECT A DRIVER APPLICATION ----------
@app.route("/api/drivers/<int:driver_id>/approval", methods=["PUT"])
@guard("admin")
def update_driver_approval(driver_id):
    status = (request.get_json() or {}).get("status")
    if status not in ("Approved", "Rejected"):
        return jsonify(error="Invalid approval status."), 400

    if not run("SELECT 1 FROM drivers WHERE driver_id=%s", (driver_id,), fetch=True):
        return jsonify(error="Driver not found."), 404

    run("UPDATE drivers SET approval_status=%s WHERE driver_id=%s", (status, driver_id))

    # a rejected driver must not keep a vehicle
    if status == "Rejected":
        run("UPDATE vehicles SET driver_id=NULL WHERE driver_id=%s", (driver_id,))

    return jsonify(ok=True)


# ---------- ADMIN: REMOVE A DRIVER ----------
@app.route("/api/drivers/<int:driver_id>", methods=["DELETE"])
@guard("admin")
def remove_driver(driver_id):
    rows = run("SELECT user_id FROM drivers WHERE driver_id=%s", (driver_id,), fetch=True)
    if not rows:
        return jsonify(error="Driver not found."), 404
    user_id = rows[0]["user_id"]

    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        cur = conn.cursor()
        # his vehicle becomes unassigned
        cur.execute("UPDATE vehicles SET driver_id=NULL WHERE driver_id=%s", (driver_id,))
        # rides still waiting to be driven go back to the admin queue
        cur.execute("UPDATE ride_requests SET status='Pending', driver_id=NULL "
                    "WHERE driver_id=%s AND status='Assigned'", (driver_id,))
        cur.execute("DELETE FROM driver_routes WHERE driver_id=%s", (driver_id,))
        cur.execute("DELETE FROM drivers WHERE driver_id=%s", (driver_id,))
        conn.commit()
    except mysql.connector.errors.IntegrityError:
        conn.rollback()
        return jsonify(error="This driver has trip records and cannot be removed."), 409
    finally:
        conn.close()

    # delete the login account too, so he can no longer sign in
    if user_id:
        try:
            run("DELETE FROM users WHERE user_id=%s AND role='driver'", (user_id,))
        except mysql.connector.errors.IntegrityError:
            pass  # account is linked to other records; the driver profile is already gone

    return jsonify(ok=True)


# ---------- ADMIN: REMOVE A USER ACCOUNT ----------
@app.route("/api/users/<int:user_id>", methods=["DELETE"])
@guard("admin")
def remove_user(user_id):
    rows = run("SELECT role FROM users WHERE user_id=%s", (user_id,), fetch=True)
    if not rows:
        return jsonify(error="User not found."), 404
    if user_id == session["user_id"]:
        return jsonify(error="You cannot remove your own account."), 400
    if rows[0]["role"] == "admin":
        return jsonify(error="Admin accounts cannot be removed."), 400
    if rows[0]["role"] == "driver":
        return jsonify(error="Remove drivers from the Drivers tab."), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        cur = conn.cursor()
        # the user's own bookings and custom rides go with the account
        cur.execute("DELETE FROM trips WHERE booking_id IN (SELECT booking_id FROM bookings WHERE user_id=%s)", (user_id,))
        cur.execute("DELETE FROM bookings WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM ride_requests WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM users WHERE user_id=%s AND role='user'", (user_id,))
        conn.commit()
    except mysql.connector.Error as e:
        conn.rollback()
        return jsonify(error="Could not remove this user: " + str(e)), 409
    finally:
        conn.close()

    return jsonify(ok=True)


# ---------- DRIVER: GO ONLINE / OFFLINE ----------
@app.route("/api/driver/availability", methods=["PUT"])
@guard("driver")
def driver_availability():
    status = (request.get_json() or {}).get("status")
    if status not in ("Available", "Inactive"):
        return jsonify(error="Invalid status."), 400
    run("UPDATE drivers SET status=%s WHERE driver_id=%s", (status, session["driver_id"]))
    return jsonify(ok=True, status=status)


# ---------- DRIVER: UPDATE OWN PHONE NUMBER ----------
@app.route("/api/driver/phone", methods=["PUT"])
@guard("driver")
def driver_update_phone():
    phone = re.sub(r"[\s-]", "", str((request.get_json() or {}).get("phone") or ""))
    if not re.fullmatch(r"\d{10,15}", phone):
        return jsonify(error="Enter a valid phone number (10 to 15 digits)."), 400
    if run("SELECT 1 FROM drivers WHERE phone=%s AND driver_id<>%s",
           (phone, session["driver_id"]), fetch=True):
        return jsonify(error="This phone number is used by another driver."), 409
    run("UPDATE drivers SET phone=%s WHERE driver_id=%s", (phone, session["driver_id"]))
    return jsonify(ok=True)


# ---------- DRIVER: CHANGE OWN PASSWORD ----------
@app.route("/api/driver/password", methods=["PUT"])
@guard("driver")
def driver_change_password():
    d = request.get_json() or {}
    old, new = d.get("old_password") or "", d.get("new_password") or ""
    if len(new) < 8:
        return jsonify(error="New password must be at least 8 characters."), 400
    ok = run("SELECT 1 FROM users WHERE user_id=%s AND password_hash=SHA2(%s,256)",
             (session["user_id"], old), fetch=True)
    if not ok:
        return jsonify(error="Current password is wrong."), 400
    run("UPDATE users SET password_hash=SHA2(%s,256) WHERE user_id=%s",
        (new, session["user_id"]))
    return jsonify(ok=True)


# ---------- ADMIN: ASSIGN ROUTES TO A DRIVER ----------
@app.route("/api/drivers/<int:driver_id>/routes", methods=["PUT"])
@guard("admin")
def assign_driver_routes(driver_id):
    d = request.get_json() or {}
    try:
        route_ids = sorted({int(x) for x in d.get("route_ids", [])})
    except (TypeError, ValueError):
        return jsonify(error="Invalid route list."), 400

    if not run("SELECT 1 FROM drivers WHERE driver_id=%s", (driver_id,), fetch=True):
        return jsonify(error="Driver not found."), 404

    if route_ids:
        marks = ",".join(["%s"] * len(route_ids))
        found = run(f"SELECT route_id FROM routes WHERE route_id IN ({marks})",
                    tuple(route_ids), fetch=True)
        if len(found) != len(route_ids):
            return jsonify(error="One of the routes does not exist."), 404

    run("DELETE FROM driver_routes WHERE driver_id=%s", (driver_id,))
    for rid in route_ids:
        run("INSERT INTO driver_routes (driver_id, route_id) VALUES (%s, %s)",
            (driver_id, rid))

    return jsonify(ok=True)


# ---------- CUSTOM RIDES (user types pickup / drop / km by hand) ----------
def fmt_ride(r):
    return {
        "id": r["request_id"],
        "user": r.get("username"),
        "passenger": r["passenger_name"],
        "phone": r["phone"],
        "pickup": r["pickup_place"],
        "drop": r["drop_place"],
        "date": str(r["journey_date"]),
        "time": str(r["journey_time"])[:5] if ":" in str(r["journey_time"]) and len(str(r["journey_time"])) > 5 else str(r["journey_time"]),
        "distance": float(r["distance_km"]),
        "fare": float(r["total_fare"]),
        "status": r["status"],
        "driver_id": r["driver_id"],
        "driver": r.get("driver_name"),
        "driver_phone": r.get("driver_phone"),
        "arrived": r.get("arrived_at") is not None,
    }


RIDE_SELECT = """
    SELECT rr.*, u.username, d.name AS driver_name, d.phone AS driver_phone
    FROM ride_requests rr
    JOIN users u ON rr.user_id = u.user_id
    LEFT JOIN drivers d ON rr.driver_id = d.driver_id
"""


@app.route("/api/ride-requests", methods=["POST"])
@guard("user")
def create_ride_request():
    d = request.get_json() or {}

    passenger = (d.get("passenger_name") or "").strip()
    phone = re.sub(r"[\s-]", "", str(d.get("phone") or ""))
    pickup = (d.get("pickup") or "").strip()
    drop = (d.get("drop") or "").strip()

    if not passenger or not phone or not pickup or not drop \
            or not d.get("journey_date") or not d.get("journey_time"):
        return jsonify(error="Please fill all ride details."), 400

    if len(passenger) > 100 or len(pickup) > 150 or len(drop) > 150:
        return jsonify(error="A name or location is too long."), 400

    if not re.fullmatch(r"\+?\d{10,15}", phone):
        return jsonify(error="Enter a valid phone number."), 400

    if pickup.lower() == drop.lower():
        return jsonify(error="Pickup and drop cannot be the same."), 400

    try:
        day = datetime.date.fromisoformat(str(d["journey_date"]))
    except ValueError:
        return jsonify(error="Invalid journey date."), 400
    if day < datetime.date.today():
        return jsonify(error="Journey date cannot be in the past."), 400

    try:
        km = float(d.get("distance_km"))
    except (TypeError, ValueError):
        return jsonify(error="Enter a valid distance in km."), 400
    if km <= 0 or km > 2000:
        return jsonify(error="Distance must be between 0 and 2000 km."), 400

    # fare is always calculated here, never trusted from the browser
    rate = get_rates()
    fare = round(rate["base_fare"] + km * rate["per_km"], 2)

    rid = run(
        """
        INSERT INTO ride_requests
        (user_id, passenger_name, phone, pickup_place, drop_place,
         journey_date, journey_time, distance_km, total_fare)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (session["user_id"], passenger, phone, pickup, drop,
         d["journey_date"], d["journey_time"], km, fare)
    )

    return jsonify(ok=True, request_id=rid, total_fare=fare, status="Pending"), 201


@app.route("/api/ride-requests")
@logged_in
def list_ride_requests():
    role = session["role"]
    if role == "admin":
        rows = run(RIDE_SELECT + " ORDER BY rr.created_at DESC", fetch=True)
    elif role == "driver":
        rows = run(RIDE_SELECT + " WHERE rr.driver_id = %s ORDER BY rr.journey_date, rr.journey_time",
                   (session["driver_id"],), fetch=True)
    else:
        rows = run(RIDE_SELECT + " WHERE rr.user_id = %s ORDER BY rr.created_at DESC",
                   (session["user_id"],), fetch=True)
    return jsonify([fmt_ride(r) for r in rows])


# admin: choose the driver for a ride
@app.route("/api/ride-requests/<int:rid>/driver", methods=["PUT"])
@guard("admin")
def assign_ride_driver(rid):
    d = request.get_json() or {}
    driver_id = d.get("driver_id") or None

    rows = run("SELECT status, driver_id FROM ride_requests WHERE request_id=%s", (rid,), fetch=True)
    if not rows:
        return jsonify(error="Ride request not found."), 404
    if rows[0]["status"] in ("Completed", "Cancelled"):
        return jsonify(error=f"A {rows[0]['status']} ride cannot be changed."), 400

    if driver_id is not None:
        if not run("SELECT 1 FROM drivers WHERE driver_id=%s AND approval_status='Approved'", (driver_id,), fetch=True):
            return jsonify(error="Driver not found or not approved yet."), 404

    run("UPDATE ride_requests SET driver_id=%s, status=%s, arrived_at=NULL WHERE request_id=%s",
        (driver_id, "Assigned" if driver_id else "Pending", rid))

    if driver_id and str(rows[0]["driver_id"]) != str(driver_id):
        drv = run("SELECT name, phone FROM drivers WHERE driver_id=%s", (driver_id,), fetch=True)[0]
        notify_ride(rid, f"A driver is assigned to your ride #{rid}: {drv['name']} ({drv['phone']}).")
    return jsonify(ok=True)


# admin: change the status (Cancelled / Completed / back to Pending)
@app.route("/api/ride-requests/<int:rid>/status", methods=["PUT"])
@guard("admin")
def update_ride_status(rid):
    status = (request.get_json() or {}).get("status")
    if status not in ("Pending", "Assigned", "Completed", "Cancelled"):
        return jsonify(error="Invalid status."), 400

    rows = run("SELECT driver_id, status FROM ride_requests WHERE request_id=%s", (rid,), fetch=True)
    if not rows:
        return jsonify(error="Ride request not found."), 404
    if status == "Assigned" and not rows[0]["driver_id"]:
        return jsonify(error="Choose a driver first."), 400

    if status == "Pending":
        run("UPDATE ride_requests SET status='Pending', driver_id=NULL, arrived_at=NULL WHERE request_id=%s", (rid,))
    else:
        run("UPDATE ride_requests SET status=%s WHERE request_id=%s", (status, rid))
    if rows[0]["status"] != status and status in RIDE_NOTE:
        notify_ride(rid, RIDE_NOTE[status].format(id=rid))
    return jsonify(ok=True)


# driver: finish a ride, or decline it (goes back to the admin)
@app.route("/api/driver/ride-requests/<int:rid>/status", methods=["PUT"])
@guard("driver")
def driver_update_ride(rid):
    status = (request.get_json() or {}).get("status")
    rows = run("SELECT status FROM ride_requests WHERE request_id=%s AND driver_id=%s",
               (rid, session["driver_id"]), fetch=True)
    if not rows:
        return jsonify(error="This ride is not assigned to you."), 404
    if rows[0]["status"] != "Assigned":
        return jsonify(error=f"A {rows[0]['status']} ride cannot be changed."), 400

    if status == "Completed":
        run("UPDATE ride_requests SET status='Completed' WHERE request_id=%s", (rid,))
        notify_ride(rid, RIDE_NOTE["Completed"].format(id=rid))
    elif status == "Declined":
        run("UPDATE ride_requests SET status='Pending', driver_id=NULL, arrived_at=NULL WHERE request_id=%s", (rid,))
    else:
        return jsonify(error="Invalid status."), 400
    return jsonify(ok=True)


# ---------- ADMIN: ADD A VEHICLE ----------
@app.route("/api/vehicles", methods=["POST"])
@guard("admin")
def add_vehicle():
    d = request.get_json() or {}

    name = (d.get("name") or "").strip()
    model = (d.get("model") or "").strip()
    reg = (d.get("registration") or "").strip().upper() or None
    ac = d.get("ac") if d.get("ac") in ("Yes", "No") else "Yes"

    try:
        seats = int(d.get("seats"))
        base = float(d.get("base_fare"))
        per_km = float(d.get("per_km"))
    except (TypeError, ValueError):
        return jsonify(error="Seats, base fare and per km must be numbers."), 400

    if not name or not model:
        return jsonify(error="Vehicle name and model are required."), 400
    if len(name) > 50 or len(model) > 60 or (reg and len(reg) > 20):
        return jsonify(error="A value is too long."), 400
    if seats < 1 or seats > 60 or base < 0 or per_km <= 0:
        return jsonify(error="Check seats (1-60), base fare (0 or more) and per km (more than 0)."), 400

    try:
        vid = run(
            """
            INSERT INTO vehicles (vehicle_name, model, registration_no, seats, ac, base_fare, per_km)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (name, model, reg, seats, ac, base, per_km)
        )
    except mysql.connector.errors.IntegrityError:
        return jsonify(error="A vehicle with this registration number already exists."), 409

    return jsonify(ok=True, id=vid), 201


# ---------- ADMIN: ADD A LOCATION ----------
@app.route("/api/locations", methods=["POST"])
@guard("admin")
def add_location():
    d = request.get_json() or {}
    name = (d.get("name") or "").strip()
    district = (d.get("district") or "").strip()

    if not name or not district:
        return jsonify(error="Location name and district are required."), 400
    if len(name) > 100 or len(district) > 50:
        return jsonify(error="Name or district is too long."), 400

    try:
        lid = run("INSERT INTO locations (location_name, district) VALUES (%s, %s)", (name, district))
    except mysql.connector.errors.IntegrityError:
        return jsonify(error="This location already exists."), 409

    return jsonify(ok=True, id=lid), 201


# ---------- ADMIN: ADD A ROUTE ----------
@app.route("/api/admin/routes", methods=["POST"])
@guard("admin")
def add_route():
    d = request.get_json() or {}

    try:
        pickup = int(d.get("pickup_id"))
        drop = int(d.get("drop_id"))
        km = float(d.get("km"))
    except (TypeError, ValueError):
        return jsonify(error="Choose pickup, drop and enter the distance."), 400

    if pickup == drop:
        return jsonify(error="Pickup and drop cannot be the same."), 400
    if km <= 0 or km > 2000:
        return jsonify(error="Distance must be between 0 and 2000 km."), 400

    if len(run("SELECT location_id FROM locations WHERE location_id IN (%s, %s)",
               (pickup, drop), fetch=True)) != 2:
        return jsonify(error="Location not found."), 404

    # the user page treats a route as two-way, so block a reverse duplicate too
    if run("""SELECT 1 FROM routes
              WHERE (pickup_location=%s AND drop_location=%s)
                 OR (pickup_location=%s AND drop_location=%s)""",
           (pickup, drop, drop, pickup), fetch=True):
        return jsonify(error="This route already exists."), 409

    rid = run("INSERT INTO routes (pickup_location, drop_location, distance_km) VALUES (%s, %s, %s)",
              (pickup, drop, km))
    return jsonify(ok=True, id=rid), 201


# ---------- DRIVER: "I HAVE ARRIVED" (notifies the passenger) ----------
@app.route("/api/driver/bookings/<int:booking_id>/arrived", methods=["PUT"])
@guard("driver")
def driver_arrived_booking(booking_id):
    rows = run(
        """
        SELECT b.user_id, b.booking_status, b.arrived_at,
               l.location_name AS pickup, v.vehicle_name, v.registration_no,
               dr.name AS driver_name
        FROM bookings b
        JOIN vehicles v ON b.vehicle_id = v.vehicle_id
        JOIN drivers dr ON v.driver_id = dr.driver_id
        JOIN locations l ON b.pickup_location = l.location_id
        WHERE b.booking_id = %s AND v.driver_id = %s
        """,
        (booking_id, session["driver_id"]),
        fetch=True
    )
    if not rows:
        return jsonify(error="This booking is not assigned to you."), 404

    b = rows[0]
    if b["booking_status"] != "Confirmed":
        return jsonify(error="Confirm the booking first."), 400
    if b["arrived_at"] is not None:
        return jsonify(error="You already marked this trip as arrived."), 400

    run("UPDATE bookings SET arrived_at=NOW() WHERE booking_id=%s", (booking_id,))

    car = b["vehicle_name"] + (f" ({b['registration_no']})" if b["registration_no"] else "")
    notify(b["user_id"], f"Your driver {b['driver_name']} has arrived at {b['pickup']} in {car}.")
    return jsonify(ok=True)


@app.route("/api/driver/ride-requests/<int:rid>/arrived", methods=["PUT"])
@guard("driver")
def driver_arrived_ride(rid):
    rows = run(
        """
        SELECT rr.user_id, rr.status, rr.arrived_at, rr.pickup_place, d.name AS driver_name
        FROM ride_requests rr
        JOIN drivers d ON rr.driver_id = d.driver_id
        WHERE rr.request_id = %s AND rr.driver_id = %s
        """,
        (rid, session["driver_id"]),
        fetch=True
    )
    if not rows:
        return jsonify(error="This ride is not assigned to you."), 404

    r = rows[0]
    if r["status"] != "Assigned":
        return jsonify(error=f"A {r['status']} ride cannot be marked as arrived."), 400
    if r["arrived_at"] is not None:
        return jsonify(error="You already marked this ride as arrived."), 400

    run("UPDATE ride_requests SET arrived_at=NOW() WHERE request_id=%s", (rid,))

    veh = run("SELECT vehicle_name, registration_no FROM vehicles WHERE driver_id=%s LIMIT 1",
              (session["driver_id"],), fetch=True)
    car = ""
    if veh:
        car = " in " + veh[0]["vehicle_name"] + (f" ({veh[0]['registration_no']})" if veh[0]["registration_no"] else "")
    notify(r["user_id"], f"Your driver {r['driver_name']} has arrived at {r['pickup_place']}{car}.")
    return jsonify(ok=True)


# ---------- USER: CANCEL OWN BOOKING / CUSTOM RIDE ----------
@app.route("/api/bookings/<int:booking_id>/cancel", methods=["PUT"])
@guard("user")
def user_cancel_booking(booking_id):
    rows = run("SELECT booking_status FROM bookings WHERE booking_id=%s AND user_id=%s",
               (booking_id, session["user_id"]), fetch=True)
    if not rows:
        return jsonify(error="Booking not found."), 404
    if rows[0]["booking_status"] not in ("Pending", "Confirmed"):
        return jsonify(error=f"A {rows[0]['booking_status']} booking cannot be cancelled."), 400

    run("UPDATE bookings SET booking_status='Cancelled' WHERE booking_id=%s", (booking_id,))
    return jsonify(ok=True)


@app.route("/api/ride-requests/<int:rid>/cancel", methods=["PUT"])
@guard("user")
def user_cancel_ride(rid):
    rows = run("SELECT status FROM ride_requests WHERE request_id=%s AND user_id=%s",
               (rid, session["user_id"]), fetch=True)
    if not rows:
        return jsonify(error="Ride not found."), 404
    if rows[0]["status"] not in ("Pending", "Assigned"):
        return jsonify(error=f"A {rows[0]['status']} ride cannot be cancelled."), 400

    run("UPDATE ride_requests SET status='Cancelled' WHERE request_id=%s", (rid,))
    return jsonify(ok=True)


# ---------- NOTIFICATIONS ----------
@app.route("/api/notifications")
@logged_in
def get_notifications():
    rows = run(
        """
        SELECT notification_id, message, is_read, created_at
        FROM notifications WHERE user_id = %s
        ORDER BY notification_id DESC LIMIT 30
        """,
        (session["user_id"],),
        fetch=True
    )
    unread = run("SELECT COUNT(*) AS n FROM notifications WHERE user_id=%s AND is_read=0",
                 (session["user_id"],), fetch=True)[0]["n"]
    return jsonify(
        unread=int(unread),
        items=[
            {
                "id": r["notification_id"],
                "message": r["message"],
                "read": bool(r["is_read"]),
                "time": r["created_at"].strftime("%d %b, %I:%M %p")
            }
            for r in rows
        ]
    )


@app.route("/api/notifications/read", methods=["PUT"])
@logged_in
def read_notifications():
    run("UPDATE notifications SET is_read=1 WHERE user_id=%s", (session["user_id"],))
    return jsonify(ok=True)


# ---------- RATINGS ----------
@app.route("/api/ratings", methods=["POST"])
@guard("user")
def create_rating():
    d = request.get_json() or {}
    kind = d.get("type")
    try:
        trip_id = int(d.get("trip_id"))
        stars = int(d.get("stars"))
    except (TypeError, ValueError):
        return jsonify(error="Choose a star rating."), 400

    if kind not in ("booking", "ride") or not 1 <= stars <= 5:
        return jsonify(error="Choose between 1 and 5 stars."), 400
    comment = (d.get("comment") or "").strip()[:300] or None

    if kind == "booking":
        rows = run(
            """
            SELECT b.booking_status AS status, v.driver_id
            FROM bookings b JOIN vehicles v ON b.vehicle_id = v.vehicle_id
            WHERE b.booking_id = %s AND b.user_id = %s
            """,
            (trip_id, session["user_id"]), fetch=True)
    else:
        rows = run("SELECT status, driver_id FROM ride_requests WHERE request_id=%s AND user_id=%s",
                   (trip_id, session["user_id"]), fetch=True)

    if not rows:
        return jsonify(error="Trip not found."), 404
    if rows[0]["status"] != "Completed":
        return jsonify(error="You can rate a trip after it is completed."), 400
    if not rows[0]["driver_id"]:
        return jsonify(error="This trip has no driver to rate."), 400
    if run("SELECT 1 FROM ratings WHERE trip_type=%s AND trip_id=%s", (kind, trip_id), fetch=True):
        return jsonify(error="You already rated this trip."), 409

    try:
        run(
            """
            INSERT INTO ratings (trip_type, trip_id, user_id, driver_id, stars, comment)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (kind, trip_id, session["user_id"], rows[0]["driver_id"], stars, comment))
    except mysql.connector.errors.IntegrityError:
        return jsonify(error="Could not save the rating."), 409

    return jsonify(ok=True), 201


@app.route("/api/my-ratings")
@guard("user")
def my_ratings():
    rows = run("SELECT trip_type, trip_id, stars FROM ratings WHERE user_id=%s",
               (session["user_id"],), fetch=True)
    return jsonify([{"type": r["trip_type"], "trip_id": r["trip_id"], "stars": int(r["stars"])} for r in rows])


# ---------- COMPLAINT BOX ----------
@app.route("/api/complaints", methods=["POST"])
@guard("user")
def create_complaint():
    d = request.get_json() or {}
    subject = (d.get("subject") or "").strip()
    message = (d.get("message") or "").strip()

    if not subject or not message:
        return jsonify(error="Please write a subject and a message."), 400
    if len(subject) > 100:
        return jsonify(error="The subject is too long (100 characters at most)."), 400
    if len(message) > 1000:
        return jsonify(error="The message is too long (1000 characters at most)."), 400

    cid = run("INSERT INTO complaints (user_id, subject, message) VALUES (%s, %s, %s)",
              (session["user_id"], subject, message))
    return jsonify(ok=True, id=cid), 201


@app.route("/api/complaints")
@logged_in
def list_complaints():
    base = """
        SELECT c.*, u.username, u.full_name
        FROM complaints c JOIN users u ON c.user_id = u.user_id
    """
    if session["role"] == "admin":
        rows = run(base + " ORDER BY c.status = 'Resolved', c.complaint_id DESC", fetch=True)
    else:
        rows = run(base + " WHERE c.user_id = %s ORDER BY c.complaint_id DESC",
                   (session["user_id"],), fetch=True)

    return jsonify([
        {
            "id": c["complaint_id"],
            "username": c["username"],
            "name": c["full_name"],
            "subject": c["subject"],
            "message": c["message"],
            "status": c["status"],
            "reply": c["admin_reply"],
            "date": c["created_at"].strftime("%d %b %Y, %I:%M %p")
        }
        for c in rows
    ])


@app.route("/api/complaints/<int:cid>", methods=["PUT"])
@guard("admin")
def answer_complaint(cid):
    d = request.get_json() or {}
    status = d.get("status")
    reply = (d.get("reply") or "").strip()

    if status not in ("Open", "Resolved"):
        return jsonify(error="Invalid status."), 400
    if len(reply) > 1000:
        return jsonify(error="The reply is too long (1000 characters at most)."), 400

    rows = run("SELECT user_id, subject, status, admin_reply FROM complaints WHERE complaint_id=%s",
               (cid,), fetch=True)
    if not rows:
        return jsonify(error="Complaint not found."), 404
    c = rows[0]

    new_reply = reply or c["admin_reply"]
    run("UPDATE complaints SET status=%s, admin_reply=%s WHERE complaint_id=%s",
        (status, new_reply, cid))

    if reply and reply != (c["admin_reply"] or ""):
        notify(c["user_id"], f"The admin replied to your complaint: {c['subject']}")
    elif status == "Resolved" and c["status"] != "Resolved":
        notify(c["user_id"], f"Your complaint was marked resolved: {c['subject']}")

    return jsonify(ok=True)


# ---------- USER: OWN PROFILE ----------
@app.route("/api/user/profile")
@guard("user")
def user_profile():
    uid = session["user_id"]
    b = run(
        """
        SELECT COUNT(*) AS total,
               SUM(booking_status='Completed') AS done,
               COALESCE(SUM(CASE WHEN booking_status='Completed' THEN total_fare END), 0) AS spent
        FROM bookings WHERE user_id = %s
        """, (uid,), fetch=True)[0]
    r = run(
        """
        SELECT COUNT(*) AS total,
               SUM(status='Completed') AS done,
               COALESCE(SUM(CASE WHEN status='Completed' THEN total_fare END), 0) AS spent
        FROM ride_requests WHERE user_id = %s
        """, (uid,), fetch=True)[0]

    return jsonify(
        username=session["username"],
        name=session["full_name"],
        trips=int(b["total"]) + int(r["total"]),
        completed=int(b["done"] or 0) + int(r["done"] or 0),
        spent=float(b["spent"]) + float(r["spent"])
    )


@app.route("/api/user/profile", methods=["PUT"])
@guard("user")
def update_user_profile():
    name = ((request.get_json() or {}).get("name") or "").strip()
    if not name:
        return jsonify(error="Please enter your name."), 400
    if len(name) > 100:
        return jsonify(error="The name is too long."), 400

    run("UPDATE users SET full_name=%s WHERE user_id=%s", (name, session["user_id"]))
    session["full_name"] = name
    return jsonify(ok=True, name=name)


@app.route("/api/user/password", methods=["PUT"])
@guard("user")
def user_change_password():
    d = request.get_json() or {}
    old, new = d.get("old_password") or "", d.get("new_password") or ""
    if len(new) < 8:
        return jsonify(error="New password must be at least 8 characters."), 400
    if not run("SELECT 1 FROM users WHERE user_id=%s AND password_hash=SHA2(%s,256)",
               (session["user_id"], old), fetch=True):
        return jsonify(error="Current password is wrong."), 400
    run("UPDATE users SET password_hash=SHA2(%s,256) WHERE user_id=%s",
        (new, session["user_id"]))
    return jsonify(ok=True)


# ---------- ERROR HANDLING ----------
@app.errorhandler(Exception)
def handle_error(e):
    if isinstance(e, HTTPException):
        return e
    return jsonify(error=str(e)), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)