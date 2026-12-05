<<<<<<< HEAD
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
    role ENUM('admin','user') NOT NULL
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
    DEFAULT 'Available'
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
-- SAMPLE DATA
-- =============================================


-- USERS

INSERT INTO users
(username, password_hash, full_name, role)
VALUES
('admin', SHA2('admin123',256), 'System Admin', 'admin'),
('user', SHA2('user123',256), 'Guest User', 'user'),
('aamir', SHA2('aamir123',256), 'Aamir Hussain', 'user');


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
(name, phone, license_no)
VALUES
('Bilal Ahmad Dar', '9000000001', 'JK01-2018-0412'),
('Mushtaq Ahmad Bhat', '9000000002', 'JK01-2016-0873'),
('Irfan Mir', '9000000003', 'JK01-2020-1190'),
('Showkat Lone', '9000000004', 'JK01-2019-0655');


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

=======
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
    role ENUM('admin','user') NOT NULL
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
    DEFAULT 'Available'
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
-- SAMPLE DATA
-- =============================================


-- USERS

INSERT INTO users
(username, password_hash, full_name, role)
VALUES
('admin', SHA2('admin123',256), 'System Admin', 'admin'),
('user', SHA2('user123',256), 'Guest User', 'user'),
('aamir', SHA2('aamir123',256), 'Aamir Hussain', 'user');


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
(name, phone, license_no)
VALUES
('Bilal Ahmad Dar', '9000000001', 'JK01-2018-0412'),
('Mushtaq Ahmad Bhat', '9000000002', 'JK01-2016-0873'),
('Irfan Mir', '9000000003', 'JK01-2020-1190'),
('Showkat Lone', '9000000004', 'JK01-2019-0655');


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

>>>>>>> 59e54a1585b520c3db39133155ec75c3afbe0689
SELECT * FROM bookings;