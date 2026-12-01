"""
Tuk Tuk Management System (Kashmir) - connects the web pages to MySQL.

Setup:
    pip install flask mysql-connector-python
    (first load the database in MySQL Shell:  \\source tuktuk_management.sql)
Run:
    python server.py
Then open:  http://localhost:5000

Demo logins:   admin / admin123   (Admin)
               user  / user123    (User)
"""
from functools import wraps

from flask import (Flask, jsonify, redirect, request, send_from_directory,
                   session)
from werkzeug.exceptions import HTTPException
import mysql.connector

# ---------- Edit these to match your MySQL ----------
DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "QIWPS2414G",          # <-- put your MySQL password here
    "database": "tuktuk_kashmir",
}
# ----------------------------------------------------

app = Flask(__name__, static_folder=None)
app.secret_key = "tuktuk-kashmir-dbms-project"   # needed for login sessions


def run(sql, params=(), fetch=False):
    """Open a connection, run one query, return rows (if fetch) and close."""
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


# ---------- Login protection ----------
def guard(role, page=False):
    """Allow only logged-in users with the given role.
    page=True redirects to the login page, otherwise returns a 401 error."""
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


# ---------- Pages ----------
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


# ---------- Login / logout ----------
@app.route("/api/login", methods=["POST"])
def login():
    d = request.get_json()
    rows = run(
        "SELECT user_id, username, full_name, role FROM users "
        "WHERE username = %s AND password_hash = SHA2(%s, 256) AND role = %s",
        (d["username"], d["password"], d["role"]),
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


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify(ok=True)


@app.route("/api/me")
@logged_in
def me():
    return jsonify(name=session["full_name"], role=session["role"])


# ---------- Fare rates (visible to users and admin) ----------
def get_rates():
    rate = run("SELECT base_fare, per_km FROM charges WHERE charge_id = 1", fetch=True)[0]
    routes = run(
        "SELECT s1.stand_name AS pickup, s2.stand_name AS dropoff, r.distance_km, "
        "       ROUND(c.base_fare + r.distance_km * c.per_km) AS fare "
        "FROM routes r "
        "JOIN stands s1 ON r.from_stand = s1.stand_id "
        "JOIN stands s2 ON r.to_stand   = s2.stand_id "
        "CROSS JOIN charges c WHERE c.charge_id = 1 "
        "ORDER BY r.distance_km",
        fetch=True,
    )
    return {
        "base_fare": float(rate["base_fare"]),
        "per_km": float(rate["per_km"]),
        "routes": [
            {"from": r["pickup"], "to": r["dropoff"],
             "km": float(r["distance_km"]), "fare": float(r["fare"])}
            for r in routes
        ],
    }


@app.route("/api/rates")
@logged_in
def rates():
    return jsonify(get_rates())


@app.route("/api/rates", methods=["PUT"])
@guard("admin")
def update_rates():
    d = request.get_json()
    base, per_km = float(d["base_fare"]), float(d["per_km"])
    if base < 0 or per_km <= 0:
        return jsonify(error="Base fare cannot be negative and charge per km must be above 0."), 400
    run("UPDATE charges SET base_fare = %s, per_km = %s WHERE charge_id = 1", (base, per_km))
    return jsonify(ok=True)


# ---------- Admin data ----------
@app.route("/api/data")
@guard("admin")
def get_data():
    stands = [
        {"id": r["stand_id"], "name": r["stand_name"], "district": r["district"]}
        for r in run("SELECT * FROM stands ORDER BY stand_id", fetch=True)
    ]
    drivers = [
        {"id": r["driver_id"], "name": r["name"], "phone": r["phone"],
         "license": r["license_no"], "stand": r["stand_id"]}
        for r in run("SELECT * FROM drivers ORDER BY driver_id", fetch=True)
    ]
    tuktuks = [
        {"id": r["tuktuk_id"], "reg": r["reg_no"], "model": r["model"],
         "fuel": r["fuel_type"], "status": r["status"], "driver": r["driver_id"]}
        for r in run("SELECT * FROM tuktuks ORDER BY tuktuk_id", fetch=True)
    ]
    trips = [
        {"id": r["trip_id"], "tuktuk": r["tuktuk_id"], "passenger": r["passenger_name"],
         "from": r["pickup_stand"], "to": r["drop_stand"],
         "fare": float(r["fare"]), "date": r["trip_date"].isoformat()}
        for r in run("SELECT * FROM trips ORDER BY trip_id", fetch=True)
    ]
    return jsonify(stands=stands, drivers=drivers, tuktuks=tuktuks, trips=trips,
                   rates=get_rates(), me=session["full_name"])


@app.route("/api/trips", methods=["POST"])
@guard("admin")
def add_trip():
    d = request.get_json()
    if d["from"] == d["to"]:
        return jsonify(error="Pickup and drop stand cannot be the same."), 400
    if float(d["fare"]) <= 0:
        return jsonify(error="Fare must be greater than 0."), 400
    new_id = run(
        "INSERT INTO trips (tuktuk_id, passenger_name, pickup_stand, drop_stand, fare, trip_date) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (d["tuktuk"], d["passenger"], d["from"], d["to"], d["fare"], d["date"]),
    )
    return jsonify(id=new_id), 201


@app.route("/api/trips/<int:trip_id>", methods=["DELETE"])
@guard("admin")
def delete_trip(trip_id):
    run("DELETE FROM trips WHERE trip_id = %s", (trip_id,))
    return jsonify(ok=True)


@app.route("/api/tuktuks/<int:tuktuk_id>/toggle", methods=["PUT"])
@guard("admin")
def toggle_status(tuktuk_id):
    run(
        "UPDATE tuktuks SET status = IF(status = 'Active', 'Maintenance', 'Active') "
        "WHERE tuktuk_id = %s",
        (tuktuk_id,),
    )
    return jsonify(ok=True)


@app.errorhandler(Exception)
def handle_error(e):
    if isinstance(e, HTTPException):
        return e
    return jsonify(error=str(e)), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
