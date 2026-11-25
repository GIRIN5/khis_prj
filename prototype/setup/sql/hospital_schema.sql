-- =====================================================================
-- 가상 병원 DB : OMOP CDM v5.4 일부 테이블 (스키마 cdm)
-- 실제 CDM의 컬럼 중 프로토타입에 필요한 것만 남김
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS cdm;

CREATE TABLE cdm.cdm_source (
    cdm_source_name          VARCHAR(255) NOT NULL,
    cdm_source_abbreviation  VARCHAR(25)  NOT NULL,
    cdm_holder               VARCHAR(255) NOT NULL,
    source_description       TEXT,
    source_release_date      DATE,
    cdm_release_date         DATE,
    cdm_version              VARCHAR(10),
    vocabulary_version       VARCHAR(20)
);

CREATE TABLE cdm.concept (
    concept_id        BIGINT PRIMARY KEY,
    concept_name      VARCHAR(255) NOT NULL,
    domain_id         VARCHAR(20)  NOT NULL,
    vocabulary_id     VARCHAR(20)  NOT NULL,
    concept_class_id  VARCHAR(20),
    standard_concept  VARCHAR(1),
    concept_code      VARCHAR(50)  NOT NULL,
    valid_start_date  DATE,
    valid_end_date    DATE,
    invalid_reason    VARCHAR(1)
);

CREATE TABLE cdm.person (
    person_id            BIGINT PRIMARY KEY,
    gender_concept_id    INTEGER NOT NULL,
    year_of_birth        INTEGER NOT NULL,
    month_of_birth       INTEGER,
    race_concept_id      INTEGER DEFAULT 0,
    ethnicity_concept_id INTEGER DEFAULT 0,
    location_id          INTEGER,
    person_source_value  VARCHAR(50),      -- 원내 환자번호 (식별자! 반출 금지)
    gender_source_value  VARCHAR(50)
);

CREATE TABLE cdm.observation_period (
    observation_period_id          BIGINT PRIMARY KEY,
    person_id                      BIGINT NOT NULL,
    observation_period_start_date  DATE NOT NULL,
    observation_period_end_date    DATE NOT NULL,
    period_type_concept_id         INTEGER NOT NULL
);

CREATE TABLE cdm.visit_occurrence (
    visit_occurrence_id    BIGINT PRIMARY KEY,
    person_id              BIGINT NOT NULL,
    visit_concept_id       INTEGER NOT NULL,
    visit_start_date       DATE NOT NULL,
    visit_end_date         DATE NOT NULL,
    visit_type_concept_id  INTEGER NOT NULL,
    care_site_id           INTEGER,
    visit_source_value     VARCHAR(50)
);

CREATE TABLE cdm.condition_occurrence (
    condition_occurrence_id    BIGINT PRIMARY KEY,
    person_id                  BIGINT NOT NULL,
    condition_concept_id       INTEGER NOT NULL,
    condition_start_date       DATE NOT NULL,
    condition_end_date         DATE,
    condition_type_concept_id  INTEGER NOT NULL,
    visit_occurrence_id        BIGINT,
    condition_source_value     VARCHAR(50)        -- 원천 상병코드(KCD)
);

CREATE TABLE cdm.measurement (
    measurement_id               BIGINT PRIMARY KEY,
    person_id                    BIGINT NOT NULL,
    measurement_concept_id       INTEGER NOT NULL,
    measurement_date             DATE NOT NULL,
    measurement_type_concept_id  INTEGER NOT NULL,
    value_as_number              NUMERIC,
    unit_concept_id              INTEGER,
    range_low                    NUMERIC,
    range_high                   NUMERIC,
    visit_occurrence_id          BIGINT,
    measurement_source_value     VARCHAR(50),     -- 원내 검사코드 (병원마다 다름)
    unit_source_value            VARCHAR(50)
);

CREATE TABLE cdm.drug_exposure (
    drug_exposure_id             BIGINT PRIMARY KEY,
    person_id                    BIGINT NOT NULL,
    drug_concept_id              INTEGER NOT NULL,
    drug_exposure_start_date     DATE NOT NULL,
    drug_exposure_end_date       DATE NOT NULL,
    drug_type_concept_id         INTEGER NOT NULL,
    quantity                     NUMERIC,
    days_supply                  INTEGER,
    visit_occurrence_id          BIGINT,
    drug_source_value            VARCHAR(50)      -- 원내 약품코드
);

CREATE TABLE cdm.procedure_occurrence (
    procedure_occurrence_id      BIGINT PRIMARY KEY,
    person_id                    BIGINT NOT NULL,
    procedure_concept_id         BIGINT NOT NULL,
    procedure_date               DATE NOT NULL,
    procedure_type_concept_id    INTEGER NOT NULL,
    visit_occurrence_id          BIGINT,
    procedure_source_value       VARCHAR(50)      -- 원내 처치·수술 코드
);

CREATE INDEX ix_cond_person   ON cdm.condition_occurrence (person_id, condition_concept_id);
CREATE INDEX ix_cond_concept  ON cdm.condition_occurrence (condition_concept_id);
CREATE INDEX ix_meas_concept  ON cdm.measurement (measurement_concept_id, person_id);
CREATE INDEX ix_drug_concept  ON cdm.drug_exposure (drug_concept_id, person_id);
CREATE INDEX ix_visit_person  ON cdm.visit_occurrence (person_id);
CREATE INDEX ix_proc_concept  ON cdm.procedure_occurrence (procedure_concept_id, person_id);
CREATE INDEX ix_visit_concept ON cdm.visit_occurrence (visit_concept_id, person_id);
