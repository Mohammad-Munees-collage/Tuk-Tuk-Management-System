-- =============================================
-- KASHMIR CABS MANAGEMENT SYSTEM
-- Complete Database
-- =============================================

DROP DATABASE IF EXISTS kashmir_cabs;

CREATE DATABASE kashmir_cabs;

USE kashmir_cabs;


-- =============================================
-- 1. USERS
-- =============================================

CREATE TABLE users (
    user_id INT PRIMARY KEY AUTO_INCREMENT,
    username VARCHAR(30) NOT NULL UNIQUE,
    password_hash CHAR(64) NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    role ENUM('admin','user','driver') NOT NULL
);


-- =============================================
-- 2. LOCATIONS
-- =============================================

CREATE TABLE locations (
    location_id INT PRIMARY KEY AUTO_INCREMENT,
    location_name VARCHAR(100) NOT NULL UNIQUE,
    district VARCHAR(50) NOT NULL
);


-- =============================================
-- 3. DRIVERS
-- =============================================

CREATE TABLE drivers (
    driver_id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    phone VARCHAR(15) NOT NULL UNIQUE,
    license_no VARCHAR(30) NOT NULL UNIQUE,
    status ENUM('Available','Assigned','Inactive')
    DEFAULT 'Available',
    user_id INT UNIQUE,          -- login account of this driver
    approval_status ENUM('Pending','Approved','Rejected')
    DEFAULT 'Approved',          -- new sign-ups are saved as Pending by server.py

    FOREIGN KEY (user_id)
    REFERENCES users(user_id)
);


-- =============================================
-- 4. VEHICLES
-- =============================================

CREATE TABLE vehicles (
    vehicle_id INT PRIMARY KEY AUTO_INCREMENT,
    vehicle_name VARCHAR(50) NOT NULL,
    model VARCHAR(60) NOT NULL,
    registration_no VARCHAR(20) UNIQUE,
    seats INT NOT NULL,
    ac ENUM('Yes','No') DEFAULT 'Yes',
    base_fare DECIMAL(10,2) NOT NULL,
    per_km DECIMAL(10,2) NOT NULL,
    image_url VARCHAR(255),
    status ENUM('Available','Booked','Maintenance')
    DEFAULT 'Available',
    driver_id INT,

    FOREIGN KEY (driver_id)
    REFERENCES drivers(driver_id)
);


-- =============================================
-- 5. CHARGES
-- =============================================

CREATE TABLE charges (
    charge_id INT PRIMARY KEY,
    base_fare DECIMAL(10,2) NOT NULL,
    per_km DECIMAL(10,2) NOT NULL
);


-- =============================================
-- 6. ROUTES
-- =============================================

CREATE TABLE routes (
    route_id INT PRIMARY KEY AUTO_INCREMENT,
    pickup_location INT NOT NULL,
    drop_location INT NOT NULL,
    distance_km DECIMAL(8,2) NOT NULL,

    FOREIGN KEY (pickup_location)
    REFERENCES locations(location_id),

    FOREIGN KEY (drop_location)
    REFERENCES locations(location_id),

    UNIQUE (pickup_location, drop_location),

    CHECK (pickup_location <> drop_location),
    CHECK (distance_km > 0)
);


-- =============================================
-- 7. BOOKINGS
-- =============================================

CREATE TABLE bookings (
    booking_id INT PRIMARY KEY AUTO_INCREMENT,

    user_id INT NOT NULL,
    vehicle_id INT NOT NULL,

    passenger_name VARCHAR(100) NOT NULL,
    phone VARCHAR(15) NOT NULL,

    pickup_location INT NOT NULL,
    drop_location INT NOT NULL,

    journey_date DATE NOT NULL,
    journey_time TIME NOT NULL,

    distance_km DECIMAL(8,2) NOT NULL,
    total_fare DECIMAL(10,2) NOT NULL,

    booking_status ENUM(
        'Pending',
        'Confirmed',
        'Cancelled',
        'Completed'
    ) DEFAULT 'Pending',

    booking_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    arrived_at DATETIME NULL,         -- set when the driver taps "I have arrived"

    FOREIGN KEY (user_id)
    REFERENCES users(user_id),

    FOREIGN KEY (vehicle_id)
    REFERENCES vehicles(vehicle_id),

    FOREIGN KEY (pickup_location)
    REFERENCES locations(location_id),

    FOREIGN KEY (drop_location)
    REFERENCES locations(location_id),

    CHECK (pickup_location <> drop_location),
    CHECK (total_fare > 0)
);


-- =============================================
-- 8. TRIPS
-- =============================================

CREATE TABLE trips (
    trip_id INT PRIMARY KEY AUTO_INCREMENT,

    booking_id INT NOT NULL UNIQUE,
    driver_id INT NOT NULL,

    actual_fare DECIMAL(10,2) NOT NULL,
    trip_status ENUM(
        'Started',
        'Completed'
    ) DEFAULT 'Started',

    trip_start DATETIME,
    trip_end DATETIME,

    FOREIGN KEY (booking_id)
    REFERENCES bookings(booking_id),

    FOREIGN KEY (driver_id)
    REFERENCES drivers(driver_id)
);


-- =============================================
-- 9. DRIVER ROUTES (routes the admin assigns to a driver)
-- =============================================

CREATE TABLE driver_routes (
    driver_id INT NOT NULL,
    route_id INT NOT NULL,

    PRIMARY KEY (driver_id, route_id),

    FOREIGN KEY (driver_id)
    REFERENCES drivers(driver_id) ON DELETE CASCADE,

    FOREIGN KEY (route_id)
    REFERENCES routes(route_id) ON DELETE CASCADE
);


-- =============================================
-- 10. RIDE REQUESTS (custom pickup / drop rides)
-- =============================================

CREATE TABLE ride_requests (
    request_id INT PRIMARY KEY AUTO_INCREMENT,

    user_id INT NOT NULL,

    passenger_name VARCHAR(100) NOT NULL,
    phone VARCHAR(15) NOT NULL,

    pickup_place VARCHAR(150) NOT NULL,
    drop_place VARCHAR(150) NOT NULL,

    journey_date DATE NOT NULL,
    journey_time TIME NOT NULL,

    distance_km DECIMAL(8,2) NOT NULL,
    total_fare DECIMAL(10,2) NOT NULL,

    status ENUM('Pending','Assigned','Completed','Cancelled')
    DEFAULT 'Pending',

    driver_id INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    arrived_at DATETIME NULL,         -- set when the driver taps "I have arrived"

    FOREIGN KEY (user_id)
    REFERENCES users(user_id),

    FOREIGN KEY (driver_id)
    REFERENCES drivers(driver_id) ON DELETE SET NULL
);


-- =============================================
-- 11. NOTIFICATIONS (bell icon on the user dashboard)
-- =============================================

CREATE TABLE notifications (
    notification_id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT NOT NULL,
    message VARCHAR(255) NOT NULL,
    is_read TINYINT(1) NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (user_id)
    REFERENCES users(user_id) ON DELETE CASCADE
);


-- =============================================
-- 12. COMPLAINTS (complaint box, answered by the admin)
-- =============================================

CREATE TABLE complaints (
    complaint_id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT NOT NULL,
    subject VARCHAR(100) NOT NULL,
    message TEXT NOT NULL,
    status ENUM('Open','Resolved') NOT NULL DEFAULT 'Open',
    admin_reply TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (user_id)
    REFERENCES users(user_id) ON DELETE CASCADE
);


-- =============================================
-- 13. RATINGS (a user rates the driver after a completed trip)
-- =============================================

CREATE TABLE ratings (
    rating_id INT PRIMARY KEY AUTO_INCREMENT,
    trip_type ENUM('booking','ride') NOT NULL,
    trip_id INT NOT NULL,
    user_id INT NOT NULL,
    driver_id INT NOT NULL,
    stars TINYINT NOT NULL,
    comment VARCHAR(300) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    UNIQUE (trip_type, trip_id),
    CHECK (stars BETWEEN 1 AND 5),

    FOREIGN KEY (user_id)
    REFERENCES users(user_id) ON DELETE CASCADE,

    FOREIGN KEY (driver_id)
    REFERENCES drivers(driver_id) ON DELETE CASCADE
);


-- =============================================
-- 14. LOGIN ATTEMPTS (5 wrong passwords = 30 minute lock)
-- =============================================

CREATE TABLE login_attempts (
    username VARCHAR(30) NOT NULL,       -- lower case
    ip VARCHAR(45) NOT NULL,
    failed_count INT NOT NULL DEFAULT 0,
    last_failed DATETIME NOT NULL,
    locked_until DATETIME NULL,

    PRIMARY KEY (username, ip)
);


-- =============================================
-- SAMPLE DATA
-- =============================================


-- USERS

INSERT INTO users
(username, password_hash, full_name, role)
VALUES
('admin', SHA2('admin123',256), 'System Admin', 'admin'),
('user', SHA2('user123',256), 'Guest User', 'user'),
('aamir', SHA2('aamir123',256), 'Aamir Hussain', 'user'),
('bilal', SHA2('bilal123',256), 'Bilal Ahmad Dar', 'driver'),
('mushtaq', SHA2('mushtaq123',256), 'Mushtaq Ahmad Bhat', 'driver'),
('irfan', SHA2('irfan123',256), 'Irfan Mir', 'driver'),
('showkat', SHA2('showkat123',256), 'Showkat Lone', 'driver');


-- LOCATIONS

INSERT INTO locations (location_name, district)
VALUES
('Lal Chowk', 'Srinagar'),
('Dal Gate', 'Srinagar'),
('Nishat Bagh', 'Srinagar'),
('Hazratbal', 'Srinagar'),
('Batamaloo', 'Srinagar'),
('Pahalgam Market', 'Anantnag'),
('Gulmarg Gondola', 'Baramulla'),
('Sopore Bus Stand', 'Baramulla');


-- DRIVERS

INSERT INTO drivers
(name, phone, license_no, user_id)
VALUES
('Bilal Ahmad Dar', '9000000001', 'JK01-2018-0412',
 (SELECT user_id FROM users WHERE username='bilal')),
('Mushtaq Ahmad Bhat', '9000000002', 'JK01-2016-0873',
 (SELECT user_id FROM users WHERE username='mushtaq')),
('Irfan Mir', '9000000003', 'JK01-2020-1190',
 (SELECT user_id FROM users WHERE username='irfan')),
('Showkat Lone', '9000000004', 'JK01-2019-0655',
 (SELECT user_id FROM users WHERE username='showkat'));


-- VEHICLES

INSERT INTO vehicles
(vehicle_name, model, seats, ac, base_fare,
per_km, image_url, driver_id)
VALUES

('Swift Dzire',
 'Maruti Suzuki Dzire',
 4, 'Yes', 100, 18,
 'images/dzire.jpg', 1),

('Toyota Etios',
 'Toyota Etios',
 4, 'Yes', 100, 18,
 'images/etios.jpg', 2),

('Toyota Innova',
 'Toyota Innova Crysta',
 7, 'Yes', 200, 25,
 'images/innova.jpg', 3),

('Tempo Traveller',
 'Force Traveller',
 12, 'Yes', 300, 35,
 'images/tempo.jpg', 4);


-- CHARGES

INSERT INTO charges
(charge_id, base_fare, per_km)
VALUES
(1, 100, 18);


-- ROUTES

INSERT INTO routes
(pickup_location, drop_location, distance_km)
VALUES
(1, 2, 2.5),
(1, 5, 4.0),
(2, 5, 5.5),
(2, 3, 7.0),
(3, 4, 5.0),
(1, 4, 9.5),
(2, 4, 9.0),
(1, 3, 11.0),
(1, 8, 48.0);


-- =============================================
-- VIEW: BOOKING DETAILS
-- =============================================

CREATE VIEW booking_details AS

SELECT
    b.booking_id,
    u.full_name AS customer,
    v.vehicle_name,
    b.passenger_name,
    b.phone,
    l1.location_name AS pickup,
    l2.location_name AS dropoff,
    b.journey_date,
    b.journey_time,
    b.distance_km,
    b.total_fare,
    b.booking_status

FROM bookings b

JOIN users u
ON b.user_id = u.user_id

JOIN vehicles v
ON b.vehicle_id = v.vehicle_id

JOIN locations l1
ON b.pickup_location = l1.location_id

JOIN locations l2
ON b.drop_location = l2.location_id;


-- =============================================
-- CHECK DATABASE
-- =============================================

SHOW TABLES;

SELECT * FROM users;

SELECT * FROM locations;

SELECT * FROM drivers;

SELECT * FROM vehicles;

SELECT * FROM charges;

SELECT * FROM routes;

SELECT * FROM bookings;