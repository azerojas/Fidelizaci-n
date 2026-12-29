CREATE ROLE loyalty_owner LOGIN PASSWORD 'dev_owner' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE loyalty_app LOGIN PASSWORD 'dev_app' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE loyalty_customer LOGIN PASSWORD 'dev_customer' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE loyalty_publisher LOGIN PASSWORD 'dev_publisher' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE loyalty_auditor LOGIN PASSWORD 'dev_auditor' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE loyalty_network LOGIN PASSWORD 'dev_network' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE loyalty_worker LOGIN PASSWORD 'dev_worker' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE db_loyalty OWNER loyalty_owner;
REVOKE ALL ON DATABASE db_loyalty FROM PUBLIC;
GRANT CONNECT ON DATABASE db_loyalty
  TO loyalty_app, loyalty_customer, loyalty_publisher, loyalty_auditor,
  loyalty_network, loyalty_worker;
