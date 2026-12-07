import datetime
import decimal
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
    "password": "QIWPS2414G",  # Apna MySQL password yahan likho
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
    return "/admin" if role == "admin" else "/user"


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


# ---------- LOGIN ----------
@app.route("/api/login", methods=["POST"])
def login():
    d = request.get_json() or {}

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
        return jsonify(error="Wrong username, password or role."), 401

    u = rows[0]

    session["user_id"] = u["user_id"]
    session["username"] = u["username"]
    session["full_name"] = u["full_name"]
    session["role"] = u["role"]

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
        SELECT vehicle_id, vehicle_name, model, registration_no,
               seats, ac, base_fare, per_km, image_url, status
        FROM vehicles
        ORDER BY vehicle_id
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
            "status": v["status"]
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
            SELECT b.*, v.vehicle_name, u.username
            FROM bookings b
            JOIN vehicles v ON b.vehicle_id = v.vehicle_id
            JOIN users u ON b.user_id = u.user_id
            ORDER BY b.booking_date DESC
            """,
            fetch=True
        )
    else:
        rows = run(
            """
            SELECT b.*, v.vehicle_name
            FROM bookings b
            JOIN vehicles v ON b.vehicle_id = v.vehicle_id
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
            "username": b.get("username")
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

    run(
        "UPDATE bookings SET booking_status=%s WHERE booking_id=%s",
        (status, booking_id)
    )

    return jsonify(ok=True)


# ---------- ADMIN: ALL USER ACCOUNTS ----------
@app.route("/api/users")
@guard("admin")
def get_users():
    # password_hash is deliberately NOT selected - it never leaves the server
    rows = run(
        """
        SELECT u.user_id, u.username, u.full_name, u.role,
               COUNT(b.booking_id) AS bookings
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
            "bookings": int(r["bookings"])
        }
        for r in rows
    ])


# ---------- ADMIN DATA ----------
@app.route("/api/data")
@guard("admin")
def get_data():
    locations = run(
        "SELECT * FROM locations ORDER BY location_id",
        fetch=True
    )

    drivers = run(
        "SELECT * FROM drivers ORDER BY driver_id",
        fetch=True
    )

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


# ---------- ERROR HANDLING ----------
@app.errorhandler(Exception)
def handle_error(e):
    if isinstance(e, HTTPException):
        return e
    return jsonify(error=str(e)), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)