CREATE ROLE engagement_owner LOGIN PASSWORD 'dev_owner' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE engagement_app LOGIN PASSWORD 'dev_app' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE engagement_customer LOGIN PASSWORD 'dev_customer' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE engagement_publisher LOGIN PASSWORD 'dev_publisher' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE engagement_worker LOGIN PASSWORD 'dev_worker' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE db_engagement OWNER engagement_owner;
REVOKE ALL ON DATABASE db_engagement FROM PUBLIC;
GRANT CONNECT ON DATABASE db_engagement TO engagement_app, engagement_customer, engagement_publisher, engagement_worker;
