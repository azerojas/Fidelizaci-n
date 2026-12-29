CREATE ROLE booking_owner LOGIN PASSWORD 'dev_owner' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE booking_app LOGIN PASSWORD 'dev_app' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE booking_customer LOGIN PASSWORD 'dev_customer' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE booking_publisher LOGIN PASSWORD 'dev_publisher' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE booking_worker LOGIN PASSWORD 'dev_worker' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE db_booking OWNER booking_owner;
REVOKE ALL ON DATABASE db_booking FROM PUBLIC;
GRANT CONNECT ON DATABASE db_booking TO booking_app, booking_customer, booking_publisher, booking_worker;
