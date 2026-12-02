-- LotteryDash persistence bootstrap.

CREATE SCHEMA IF NOT EXISTS system;
CREATE SCHEMA IF NOT EXISTS lottery;
CREATE SCHEMA IF NOT EXISTS workspace;
CREATE SCHEMA IF NOT EXISTS playslip;
CREATE SCHEMA IF NOT EXISTS printing;
CREATE SCHEMA IF NOT EXISTS ingestion;
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS simulation;
CREATE SCHEMA IF NOT EXISTS account;

COMMENT ON SCHEMA system IS
    'Migration history and application infrastructure';

COMMENT ON SCHEMA lottery IS
    'Lottery games, rules and official drawings';

COMMENT ON SCHEMA workspace IS
    'Projects, revisions and saved play selections';

COMMENT ON SCHEMA playslip IS
    'Playslip templates, geometry and field mappings';

COMMENT ON SCHEMA printing IS
    'Printers, calibration profiles and print history';

COMMENT ON SCHEMA ingestion IS
    'External data sources and import processing';

COMMENT ON SCHEMA analytics IS
    'Statistical analysis and calculated metrics';

COMMENT ON SCHEMA simulation IS
    'Simulation models and execution results';

COMMENT ON SCHEMA account IS
    'Optional application accounts and preferences';
