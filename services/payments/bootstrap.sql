CREATE ROLE payments_owner LOGIN PASSWORD 'dev_owner' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE payments_app LOGIN PASSWORD 'dev_app' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE payments_customer LOGIN PASSWORD 'dev_customer' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE payments_publisher LOGIN PASSWORD 'dev_publisher' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE payments_worker LOGIN PASSWORD 'dev_worker' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE db_payments OWNER payments_owner;
REVOKE ALL ON DATABASE db_payments FROM PUBLIC;
GRANT CONNECT ON DATABASE db_payments TO payments_app, payments_customer, payments_publisher, payments_worker;
