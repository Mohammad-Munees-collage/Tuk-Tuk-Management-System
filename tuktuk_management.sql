-- =====================================================
--  TUK TUK MANAGEMENT SYSTEM (Kashmir)
--  DBMS Project - Backend (MySQL / MySQL Shell)
--  Run in MySQL Shell:   \sql   then   \source tuktuk_management.sql
-- =====================================================

DROP DATABASE IF EXISTS tuktuk_kashmir;
CREATE DATABASE tuktuk_kashmir;
USE tuktuk_kashmir;

-- -----------------------------------------------------
-- 1. STANDS  (tuk tuk stands in Kashmir)
-- -----------------------------------------------------
CREATE TABLE stands (
    stand_id   INT PRIMARY KEY AUTO_INCREMENT,
    stand_name VARCHAR(50) NOT NULL UNIQUE,
    district   VARCHAR(30) NOT NULL
);

-- -----------------------------------------------------
-- 2. DRIVERS
-- -----------------------------------------------------
CREATE TABLE drivers (
    driver_id  INT PRIMARY KEY AUTO_INCREMENT,
    name       VARCHAR(50) NOT NULL,
    phone      VARCHAR(15) NOT NULL UNIQUE,
    license_no VARCHAR(20) NOT NULL UNIQUE,
    stand_id   INT NOT NULL,
    FOREIGN KEY (stand_id) REFERENCES stands(stand_id)
);

-- -----------------------------------------------------
-- 3. TUK TUKS  (each tuk tuk is assigned to one driver)
-- -----------------------------------------------------
CREATE TABLE tuktuks (
    tuktuk_id  INT PRIMARY KEY AUTO_INCREMENT,
    reg_no     VARCHAR(15) NOT NULL UNIQUE,
    model      VARCHAR(30) NOT NULL,
    fuel_type  ENUM('CNG','Petrol','Electric') NOT NULL,
    status     ENUM('Active','Maintenance') NOT NULL DEFAULT 'Active',
    driver_id  INT UNIQUE,
    FOREIGN KEY (driver_id) REFERENCES drivers(driver_id)
);

-- -----------------------------------------------------
-- 4. TRIPS
-- -----------------------------------------------------
CREATE TABLE trips (
    trip_id        INT PRIMARY KEY AUTO_INCREMENT,
    tuktuk_id      INT NOT NULL,
    passenger_name VARCHAR(50) NOT NULL,
    pickup_stand   INT NOT NULL,
    drop_stand     INT NOT NULL,
    fare           DECIMAL(8,2) NOT NULL CHECK (fare > 0),
    trip_date      DATE NOT NULL,
    FOREIGN KEY (tuktuk_id)    REFERENCES tuktuks(tuktuk_id),
    FOREIGN KEY (pickup_stand) REFERENCES stands(stand_id),
    FOREIGN KEY (drop_stand)   REFERENCES stands(stand_id),
    CHECK (pickup_stand <> drop_stand)
);

-- -----------------------------------------------------
-- 5. USERS  (login accounts: role is either 'admin' or 'user')
-- -----------------------------------------------------
CREATE TABLE users (
    user_id       INT PRIMARY KEY AUTO_INCREMENT,
    username      VARCHAR(30) NOT NULL UNIQUE,
    password_hash CHAR(64) NOT NULL,          -- SHA2-256 of the password
    full_name     VARCHAR(50) NOT NULL,
    role          ENUM('admin','user') NOT NULL
);

-- -----------------------------------------------------
-- 6. CHARGES  (one row: base fare and charge per km)
-- -----------------------------------------------------
CREATE TABLE charges (
    charge_id INT PRIMARY KEY,
    base_fare DECIMAL(6,2) NOT NULL CHECK (base_fare >= 0),
    per_km    DECIMAL(6,2) NOT NULL CHECK (per_km > 0)
);

-- -----------------------------------------------------
-- 7. ROUTES  (common routes with distance; fare = base + km * per_km)
-- -----------------------------------------------------
CREATE TABLE routes (
    route_id    INT PRIMARY KEY AUTO_INCREMENT,
    from_stand  INT NOT NULL,
    to_stand    INT NOT NULL,
    distance_km DECIMAL(5,1) NOT NULL CHECK (distance_km > 0),
    FOREIGN KEY (from_stand) REFERENCES stands(stand_id),
    FOREIGN KEY (to_stand)   REFERENCES stands(stand_id),
    CHECK (from_stand <> to_stand)
);

-- =====================================================
--  SAMPLE DATA
-- =====================================================
INSERT INTO stands (stand_name, district) VALUES
('Lal Chowk',        'Srinagar'),
('Dal Gate',         'Srinagar'),
('Nishat Bagh',      'Srinagar'),
('Hazratbal',        'Srinagar'),
('Batamaloo',        'Srinagar'),
('Pahalgam Market',  'Anantnag'),
('Gulmarg Gondola',  'Baramulla'),
('Sopore Bus Stand', 'Baramulla');

INSERT INTO drivers (name, phone, license_no, stand_id) VALUES
('Bilal Ahmad Dar',   '9000000001', 'JK01-2018-0412', 1),
('Mushtaq Ahmad Bhat','9000000002', 'JK01-2016-0873', 2),
('Irfan Mir',         '9000000003', 'JK01-2020-1190', 3),
('Showkat Lone',      '9000000004', 'JK01-2019-0655', 4),
('Tariq Wani',        '9000000005', 'JK03-2017-0321', 6),
('Zahoor Malik',      '9000000006', 'JK05-2015-0748', 7),
('Aijaz Khan',        '9000000007', 'JK05-2021-0099', 8),
('Fayaz Ganie',       '9000000008', 'JK01-2022-1402', 5);

INSERT INTO tuktuks (reg_no, model, fuel_type, status, driver_id) VALUES
('JK01-AB-1234', 'Bajaj RE',        'CNG',      'Active',      1),
('JK01-CD-5678', 'Piaggio Ape',     'Petrol',   'Active',      2),
('JK01-EF-2468', 'Mahindra Treo',   'Electric', 'Active',      3),
('JK01-GH-1357', 'Bajaj RE',        'CNG',      'Maintenance', 4),
('JK03-IJ-9876', 'Piaggio Ape',     'Petrol',   'Active',      5),
('JK05-KL-3344', 'Mahindra Treo',   'Electric', 'Active',      6),
('JK05-MN-7788', 'Bajaj RE',        'CNG',      'Active',      7),
('JK01-OP-1122', 'Piaggio Ape',     'Petrol',   'Active',      8);

INSERT INTO trips (tuktuk_id, passenger_name, pickup_stand, drop_stand, fare, trip_date) VALUES
(1, 'Adil Rashid',   1, 2, 120.00, '2026-11-24'),
(2, 'Sana Mir',      2, 3,  90.00, '2026-11-24'),
(3, 'Umar Farooq',   3, 4, 150.00, '2026-11-25'),
(1, 'Insha Jan',     1, 4, 180.00, '2026-11-25'),
(5, 'Rayees Ahmad',  6, 7, 600.00, '2026-11-26'),
(6, 'Nusrat Bano',   7, 8, 450.00, '2026-11-26'),
(7, 'Hilal Ahmad',   8, 1, 500.00, '2026-11-27'),
(8, 'Mehvish Qadir', 5, 1, 100.00, '2026-11-28'),
(3, 'Danish Bashir', 4, 2, 110.00, '2026-11-29'),
(2, 'Shabnum Akhter',2, 1,  80.00, '2026-11-30');

-- Login accounts (demo passwords: admin123 / user123 / aamir123)
INSERT INTO users (username, password_hash, full_name, role) VALUES
('admin', SHA2('admin123', 256), 'System Admin',   'admin'),
('user',  SHA2('user123', 256),  'Guest User',     'user'),
('aamir', SHA2('aamir123', 256), 'Aamir Hussain',  'user');

-- Charges: base fare Rs 30 + Rs 15 per km
INSERT INTO charges (charge_id, base_fare, per_km) VALUES (1, 30.00, 15.00);

-- Common routes (distances are approximate)
INSERT INTO routes (from_stand, to_stand, distance_km) VALUES
(1, 2,  2.5),   -- Lal Chowk   -> Dal Gate
(1, 5,  4.0),   -- Lal Chowk   -> Batamaloo
(2, 5,  5.5),   -- Dal Gate    -> Batamaloo
(2, 3,  7.0),   -- Dal Gate    -> Nishat Bagh
(3, 4,  5.0),   -- Nishat Bagh -> Hazratbal
(1, 4,  9.5),   -- Lal Chowk   -> Hazratbal
(2, 4,  9.0),   -- Dal Gate    -> Hazratbal
(1, 3, 11.0),   -- Lal Chowk   -> Nishat Bagh
(1, 8, 48.0);   -- Lal Chowk   -> Sopore Bus Stand

-- =====================================================
--  VIEW : full trip details (joins all tables)
-- =====================================================
CREATE VIEW trip_details AS
SELECT t.trip_id, t.trip_date, t.passenger_name,
       d.name AS driver, k.reg_no,
       s1.stand_name AS pickup, s2.stand_name AS dropoff, t.fare
FROM trips t
JOIN tuktuks k ON t.tuktuk_id    = k.tuktuk_id
JOIN drivers d ON k.driver_id    = d.driver_id
JOIN stands s1 ON t.pickup_stand = s1.stand_id
JOIN stands s2 ON t.drop_stand   = s2.stand_id;

-- =====================================================
--  QUERIES  (run these one by one in MySQL Shell)
-- =====================================================

-- Show all tables
SHOW TABLES;

-- 1. All drivers with their stand and district
SELECT d.driver_id, d.name, d.phone, s.stand_name, s.district
FROM drivers d JOIN stands s ON d.stand_id = s.stand_id;

-- 2. All tuk tuks with their driver
SELECT k.reg_no, k.model, k.fuel_type, k.status, d.name AS driver
FROM tuktuks k LEFT JOIN drivers d ON k.driver_id = d.driver_id;

-- 3. All trips (using the view)
SELECT * FROM trip_details ORDER BY trip_date;

-- 4. Total earnings of each driver
SELECT driver, COUNT(*) AS total_trips, SUM(fare) AS total_earnings
FROM trip_details
GROUP BY driver
ORDER BY total_earnings DESC;

-- 5. Total earnings per day
SELECT trip_date, SUM(fare) AS daily_earnings
FROM trips GROUP BY trip_date ORDER BY trip_date;

-- 6. Tuk tuks that are under maintenance
SELECT reg_no, model FROM tuktuks WHERE status = 'Maintenance';

-- 7. Number of drivers in each district
SELECT s.district, COUNT(d.driver_id) AS drivers
FROM stands s LEFT JOIN drivers d ON s.stand_id = d.stand_id
GROUP BY s.district;

-- 8. Trips with fare above the average fare
SELECT * FROM trip_details
WHERE fare > (SELECT AVG(fare) FROM trips);

-- 9. Login check (returns a row only if username, password and role match)
SELECT user_id, full_name, role FROM users
WHERE username = 'admin' AND password_hash = SHA2('admin123', 256) AND role = 'admin';

-- 10. Fare list shown to users (fare = base fare + distance * charge per km)
SELECT s1.stand_name AS pickup, s2.stand_name AS dropoff, r.distance_km,
       ROUND(c.base_fare + r.distance_km * c.per_km) AS fare
FROM routes r
JOIN stands s1 ON r.from_stand = s1.stand_id
JOIN stands s2 ON r.to_stand   = s2.stand_id
CROSS JOIN charges c
ORDER BY r.distance_km;

-- 11. Admin changes the charge per km (all route fares update automatically)
UPDATE charges SET per_km = 18.00 WHERE charge_id = 1;
UPDATE charges SET per_km = 15.00 WHERE charge_id = 1;   -- set it back

-- =====================================================
--  INSERT / UPDATE / DELETE EXAMPLES
-- =====================================================

-- Add a new trip
INSERT INTO trips (tuktuk_id, passenger_name, pickup_stand, drop_stand, fare, trip_date)
VALUES (1, 'Peerzada Imran', 1, 5, 130.00, '2026-11-30');

-- Send a tuk tuk for maintenance
UPDATE tuktuks SET status = 'Maintenance' WHERE reg_no = 'JK01-AB-1234';

-- Bring it back to service
UPDATE tuktuks SET status = 'Active' WHERE reg_no = 'JK01-AB-1234';

-- Delete a trip
DELETE FROM trips WHERE passenger_name = 'Peerzada Imran';
