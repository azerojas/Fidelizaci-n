CREATE ROLE identity_owner LOGIN PASSWORD 'dev_owner' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE identity_app LOGIN PASSWORD 'dev_app' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE identity_auth LOGIN PASSWORD 'dev_auth' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE identity_customer LOGIN PASSWORD 'dev_customer' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE identity_publisher LOGIN PASSWORD 'dev_publisher' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE db_identity OWNER identity_owner;
REVOKE ALL ON DATABASE db_identity FROM PUBLIC;
GRANT CONNECT ON DATABASE db_identity
  TO identity_app, identity_auth, identity_customer, identity_publisher;
