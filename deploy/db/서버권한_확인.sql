-- 서버 DB 권한 확인 (2026-12-07) — DBeaver 에서 서버(hdbp_dev) 연결로 실행
-- [1]~[5] 는 조회만 함. [6] 은 시험 후 ROLLBACK 이라 서버에 아무것도 남지 않음

-- [1] 나는 누구 · 어떤 서버
SELECT current_database() AS db, current_user AS usr, session_user AS sess_usr, current_setting('server_version') AS ver,
       current_setting('search_path') AS search_path;

-- [2] 계정 속성 (슈퍼유저 · DB 생성 · 역할 생성 가능 여부)
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolcanlogin, rolconnlimit
  FROM pg_roles WHERE rolname = current_user;

-- [3] 내가 속한 역할 (다른 역할 권한을 물려받는지)
SELECT r.rolname AS member_of, m.inherit_option, m.set_option, m.admin_option
  FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid
 WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = current_user);

-- [4] DB 권한 (스키마 생성 = CREATE) · 이미 있는 스키마와 그 권한 · 소유자
SELECT has_database_privilege(current_user, current_database(), 'CREATE')  AS db_create,
       has_database_privilege(current_user, current_database(), 'TEMP')    AS db_temp,
       (SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = current_database()) AS db_owner;
SELECT n.nspname AS sch, pg_get_userbyid(n.nspowner) AS owner,
       has_schema_privilege(current_user, n.oid, 'USAGE')  AS usage,
       has_schema_privilege(current_user, n.oid, 'CREATE') AS create
  FROM pg_namespace n
 WHERE n.nspname NOT LIKE 'pg\_%' AND n.nspname <> 'information_schema'
 ORDER BY 1;

-- [5] 확장: 설치된 것 · 설치 가능한 것(trusted = DB CREATE 권한만 있으면 일반 계정도 설치 가능)
SELECT e.extname, e.extversion, e.extnamespace::regnamespace AS sch FROM pg_extension e ORDER BY 1;
SELECT a.name, a.default_version, a.installed_version, v.trusted
  FROM pg_available_extensions a
  JOIN pg_available_extension_versions v ON v.name = a.name AND v.version = a.default_version
 WHERE a.name IN ('vector', 'pg_trgm') ORDER BY 1;

-- [6] 실제로 해보기 — 블록 전체를 스크립트 실행(Alt+X). 오류가 나면 그 줄이 권한 없는 것 → ROLLBACK; 한 번 실행
BEGIN;
CREATE SCHEMA zz_perm_test;                         -- 스키마 생성
CREATE TABLE zz_perm_test.t (id int);               -- 그 안에 테이블
SELECT 'OK — 스키마 · 테이블 생성 가능' AS result;
ROLLBACK;
