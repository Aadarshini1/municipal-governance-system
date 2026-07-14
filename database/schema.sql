-- ============================================================================
-- Smart Municipal Governance & Civic Complaint Management System
-- PostgreSQL 15+ Schema  |  Requires PostGIS extension
-- Module 3: Database Design
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 0. EXTENSIONS
-- ----------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- fuzzy text search (complaint description search)

-- ----------------------------------------------------------------------------
-- 0.1 SHARED: updated_at auto-touch trigger function
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ----------------------------------------------------------------------------
-- 0.2 ENUM TYPES
-- ----------------------------------------------------------------------------
CREATE TYPE user_status AS ENUM ('ACTIVE', 'INACTIVE', 'SUSPENDED');

CREATE TYPE complaint_status AS ENUM (
    'PENDING_CLASSIFICATION', 'OPEN', 'ASSIGNED', 'IN_PROGRESS',
    'PENDING_APPROVAL', 'RESOLVED', 'CLOSED', 'ESCALATED', 'REOPENED', 'REJECTED'
);

CREATE TYPE complaint_priority AS ENUM ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL');

CREATE TYPE image_type AS ENUM ('CITIZEN_UPLOAD', 'WORKER_BEFORE', 'WORKER_AFTER');

CREATE TYPE assignment_status AS ENUM ('ACTIVE', 'COMPLETED', 'REASSIGNED', 'CANCELLED');

CREATE TYPE notification_channel AS ENUM ('PUSH', 'SMS', 'EMAIL', 'IN_APP');

CREATE TYPE notification_status AS ENUM ('QUEUED', 'SENT', 'FAILED', 'READ');

CREATE TYPE otp_purpose AS ENUM ('WORKER_ARRIVAL', 'PHONE_VERIFICATION', 'PASSWORD_RESET');

CREATE TYPE escalation_status AS ENUM ('OPEN', 'ACKNOWLEDGED', 'RESOLVED');

-- ============================================================================
-- 1. IDENTITY & ACCESS
-- ============================================================================

CREATE TABLE roles (
    id              SERIAL PRIMARY KEY,
    name            VARCHAR(50) NOT NULL,
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_roles_name UNIQUE (name)
);
CREATE TRIGGER trg_roles_updated_at BEFORE UPDATE ON roles
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE permissions (
    id              SERIAL PRIMARY KEY,
    code            VARCHAR(100) NOT NULL,
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_permissions_code UNIQUE (code)
);
CREATE TRIGGER trg_permissions_updated_at BEFORE UPDATE ON permissions
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE role_permissions (
    role_id         INT NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_id   INT NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (role_id, permission_id)
);
CREATE INDEX idx_role_permissions_permission_id ON role_permissions(permission_id);

CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email           VARCHAR(255),
    phone           VARCHAR(20),
    password_hash   VARCHAR(255) NOT NULL,
    role_id         INT NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    status          user_status NOT NULL DEFAULT 'ACTIVE',
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT uq_users_phone UNIQUE (phone),
    CONSTRAINT chk_users_contact CHECK (email IS NOT NULL OR phone IS NOT NULL)
);
CREATE INDEX idx_users_role_id ON users(role_id);
CREATE INDEX idx_users_active ON users(id) WHERE deleted_at IS NULL;
CREATE TRIGGER trg_users_updated_at BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE refresh_tokens (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash      VARCHAR(255) NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_refresh_tokens_hash UNIQUE (token_hash)
);
CREATE INDEX idx_refresh_tokens_user_id ON refresh_tokens(user_id);
CREATE INDEX idx_refresh_tokens_active ON refresh_tokens(user_id) WHERE revoked_at IS NULL;

CREATE TABLE otp_verifications (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    complaint_id    UUID,  -- FK added after complaints table is created
    citizen_id      UUID,  -- FK added after citizens table is created
    otp_code_hash   VARCHAR(255) NOT NULL,
    purpose         otp_purpose NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    verified_at     TIMESTAMPTZ,
    attempt_count   SMALLINT NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================================
-- 2. ORG STRUCTURE
-- ============================================================================

CREATE TABLE departments (
    id              SERIAL PRIMARY KEY,
    name            VARCHAR(100) NOT NULL,
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_departments_name UNIQUE (name)
);
CREATE TRIGGER trg_departments_updated_at BEFORE UPDATE ON departments
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE wards (
    id              SERIAL PRIMARY KEY,
    name            VARCHAR(100) NOT NULL,
    code            VARCHAR(20) NOT NULL,
    municipality    VARCHAR(100) NOT NULL,
    councillor_id   UUID,  -- FK added after councillors table is created
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_wards_code_municipality UNIQUE (code, municipality)
);
CREATE TRIGGER trg_wards_updated_at BEFORE UPDATE ON wards
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE ward_boundaries (
    id              SERIAL PRIMARY KEY,
    ward_id         INT NOT NULL REFERENCES wards(id) ON DELETE CASCADE,
    geom            GEOMETRY(MultiPolygon, 4326) NOT NULL,
    source_format   VARCHAR(10) NOT NULL CHECK (source_format IN ('GEOJSON', 'KML')),
    source_file     VARCHAR(255),
    imported_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX idx_ward_boundaries_ward_id ON ward_boundaries(ward_id);
CREATE INDEX idx_ward_boundaries_geom ON ward_boundaries USING GIST(geom);
CREATE TRIGGER trg_ward_boundaries_updated_at BEFORE UPDATE ON ward_boundaries
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

-- ============================================================================
-- 3. ROLE PROFILES
-- ============================================================================

CREATE TABLE citizens (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    full_name       VARCHAR(150) NOT NULL,
    address         TEXT,
    default_ward_id INT REFERENCES wards(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_citizens_user_id UNIQUE (user_id)
);
CREATE INDEX idx_citizens_ward_id ON citizens(default_ward_id);
CREATE TRIGGER trg_citizens_updated_at BEFORE UPDATE ON citizens
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE councillors (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ward_id         INT NOT NULL REFERENCES wards(id) ON DELETE RESTRICT,
    full_name       VARCHAR(150) NOT NULL,
    avg_rating      NUMERIC(3,2) NOT NULL DEFAULT 0.00,   -- cached aggregate, recomputed by job
    term_start      DATE,
    term_end        DATE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_councillors_user_id UNIQUE (user_id),
    CONSTRAINT uq_councillors_ward_active UNIQUE (ward_id, deleted_at)
);
CREATE INDEX idx_councillors_ward_id ON councillors(ward_id);
CREATE TRIGGER trg_councillors_updated_at BEFORE UPDATE ON councillors
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

ALTER TABLE wards ADD CONSTRAINT fk_wards_councillor
    FOREIGN KEY (councillor_id) REFERENCES councillors(id) ON DELETE SET NULL;
CREATE INDEX idx_wards_councillor_id ON wards(councillor_id);

CREATE TABLE workers (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    department_id       INT NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
    full_name           VARCHAR(150) NOT NULL,
    skill_category      VARCHAR(100),
    availability_status VARCHAR(20) NOT NULL DEFAULT 'AVAILABLE'
                         CHECK (availability_status IN ('AVAILABLE','BUSY','OFF_DUTY')),
    avg_rating          NUMERIC(3,2) NOT NULL DEFAULT 0.00,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ,
    CONSTRAINT uq_workers_user_id UNIQUE (user_id)
);
CREATE INDEX idx_workers_department_id ON workers(department_id);
CREATE INDEX idx_workers_availability ON workers(availability_status) WHERE deleted_at IS NULL;
CREATE TRIGGER trg_workers_updated_at BEFORE UPDATE ON workers
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

-- ============================================================================
-- 4. COMPLAINT DOMAIN
-- ============================================================================

CREATE TABLE complaint_categories (
    id              SERIAL PRIMARY KEY,
    name            VARCHAR(100) NOT NULL,
    description     TEXT,
    department_id   INT NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
    icon_key        VARCHAR(50),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_complaint_categories_name UNIQUE (name)
);
CREATE INDEX idx_complaint_categories_department_id ON complaint_categories(department_id);
CREATE TRIGGER trg_complaint_categories_updated_at BEFORE UPDATE ON complaint_categories
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE sla_configurations (
    id                  SERIAL PRIMARY KEY,
    category_id         INT NOT NULL REFERENCES complaint_categories(id) ON DELETE CASCADE,
    priority            complaint_priority NOT NULL,
    sla_hours           INT NOT NULL CHECK (sla_hours > 0),
    escalation_hours     INT NOT NULL CHECK (escalation_hours > 0),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ,
    CONSTRAINT uq_sla_category_priority UNIQUE (category_id, priority)
);
CREATE TRIGGER trg_sla_configurations_updated_at BEFORE UPDATE ON sla_configurations
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE complaints (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    citizen_id      UUID NOT NULL REFERENCES citizens(id) ON DELETE RESTRICT,
    category_id     INT REFERENCES complaint_categories(id) ON DELETE RESTRICT,  -- nullable until AI/citizen confirms
    ward_id         INT REFERENCES wards(id) ON DELETE RESTRICT,                  -- nullable until GIS resolves it
    description     TEXT NOT NULL,
    latitude        NUMERIC(9,6) NOT NULL,
    longitude       NUMERIC(9,6) NOT NULL,
    geom            GEOMETRY(Point, 4326),
    ai_confidence   NUMERIC(4,3),                       -- 0.000–1.000
    priority        complaint_priority NOT NULL DEFAULT 'MEDIUM',
    status          complaint_status NOT NULL DEFAULT 'PENDING_CLASSIFICATION',
    ai_summary      TEXT,
    sla_due_at      TIMESTAMPTZ,
    resolved_at     TIMESTAMPTZ,
    closed_at       TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX idx_complaints_citizen_id ON complaints(citizen_id, created_at DESC);
CREATE INDEX idx_complaints_ward_status ON complaints(ward_id, status);
CREATE INDEX idx_complaints_status_sla ON complaints(status, sla_due_at);
CREATE INDEX idx_complaints_category_id ON complaints(category_id);
CREATE INDEX idx_complaints_geom ON complaints USING GIST(geom);
CREATE INDEX idx_complaints_description_trgm ON complaints USING GIN (description gin_trgm_ops);
CREATE TRIGGER trg_complaints_updated_at BEFORE UPDATE ON complaints
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

-- keep geom in sync with lat/lon automatically
CREATE OR REPLACE FUNCTION trg_complaints_set_geom()
RETURNS TRIGGER AS $$
BEGIN
    NEW.geom = ST_SetSRID(ST_MakePoint(NEW.longitude, NEW.latitude), 4326);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_complaints_geom_sync BEFORE INSERT OR UPDATE OF latitude, longitude ON complaints
    FOR EACH ROW EXECUTE FUNCTION trg_complaints_set_geom();

-- now that complaints/citizens exist, complete the otp_verifications FKs
ALTER TABLE otp_verifications
    ADD CONSTRAINT fk_otp_complaint FOREIGN KEY (complaint_id) REFERENCES complaints(id) ON DELETE CASCADE,
    ADD CONSTRAINT fk_otp_citizen FOREIGN KEY (citizen_id) REFERENCES citizens(id) ON DELETE CASCADE;
CREATE INDEX idx_otp_complaint_id ON otp_verifications(complaint_id);
CREATE INDEX idx_otp_citizen_id ON otp_verifications(citizen_id);

CREATE TABLE complaint_images (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    complaint_id    UUID NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    image_url       VARCHAR(500) NOT NULL,
    image_type      image_type NOT NULL,
    uploaded_by     UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    ai_labels       JSONB,   -- raw AI classification output for this image
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX idx_complaint_images_complaint_id ON complaint_images(complaint_id);
CREATE TRIGGER trg_complaint_images_updated_at BEFORE UPDATE ON complaint_images
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE complaint_videos (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    complaint_id    UUID NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    video_url       VARCHAR(500) NOT NULL,
    uploaded_by     UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    duration_seconds INT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX idx_complaint_videos_complaint_id ON complaint_videos(complaint_id);
CREATE TRIGGER trg_complaint_videos_updated_at BEFORE UPDATE ON complaint_videos
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE complaint_status_history (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    complaint_id    UUID NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    old_status      complaint_status,
    new_status      complaint_status NOT NULL,
    changed_by      UUID REFERENCES users(id) ON DELETE SET NULL,  -- NULL = system/automated
    remarks         TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_complaint_status_history_complaint_id ON complaint_status_history(complaint_id, created_at);

CREATE TABLE complaint_duplicates (
    id                      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    complaint_id            UUID NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    duplicate_of_complaint_id UUID NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    confidence              NUMERIC(4,3) NOT NULL,
    confirmed_by            UUID REFERENCES users(id) ON DELETE SET NULL,
    confirmed_at            TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_complaint_duplicate_pair UNIQUE (complaint_id, duplicate_of_complaint_id),
    CONSTRAINT chk_no_self_duplicate CHECK (complaint_id != duplicate_of_complaint_id)
);
CREATE INDEX idx_complaint_duplicates_complaint_id ON complaint_duplicates(complaint_id);

-- ============================================================================
-- 5. WORKFLOW
-- ============================================================================

CREATE TABLE assignments (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    complaint_id    UUID NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    worker_id       UUID NOT NULL REFERENCES workers(id) ON DELETE RESTRICT,
    assigned_by     UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    status          assignment_status NOT NULL DEFAULT 'ACTIVE',
    assigned_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX idx_assignments_worker_id ON assignments(worker_id);
CREATE UNIQUE INDEX uq_assignments_one_active_per_complaint
    ON assignments(complaint_id) WHERE status = 'ACTIVE';
CREATE TRIGGER trg_assignments_updated_at BEFORE UPDATE ON assignments
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE ratings (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    complaint_id        UUID NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    citizen_id          UUID NOT NULL REFERENCES citizens(id) ON DELETE CASCADE,
    worker_stars        SMALLINT CHECK (worker_stars BETWEEN 1 AND 5),
    councillor_stars    SMALLINT CHECK (councillor_stars BETWEEN 1 AND 5),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ,
    CONSTRAINT uq_ratings_complaint UNIQUE (complaint_id)
);
CREATE INDEX idx_ratings_citizen_id ON ratings(citizen_id);
CREATE TRIGGER trg_ratings_updated_at BEFORE UPDATE ON ratings
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE reviews (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    rating_id       UUID NOT NULL REFERENCES ratings(id) ON DELETE CASCADE,
    review_text     TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_reviews_rating_id UNIQUE (rating_id)
);
CREATE TRIGGER trg_reviews_updated_at BEFORE UPDATE ON reviews
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE notifications (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title           VARCHAR(150) NOT NULL,
    message         TEXT NOT NULL,
    channel         notification_channel NOT NULL,
    status          notification_status NOT NULL DEFAULT 'QUEUED',
    related_complaint_id UUID REFERENCES complaints(id) ON DELETE SET NULL,
    read_at         TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX idx_notifications_user_unread ON notifications(user_id, read_at);
CREATE INDEX idx_notifications_complaint_id ON notifications(related_complaint_id);
CREATE TRIGGER trg_notifications_updated_at BEFORE UPDATE ON notifications
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE escalations (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    complaint_id    UUID NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    escalated_to    UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,  -- commissioner
    reason          TEXT NOT NULL,
    status          escalation_status NOT NULL DEFAULT 'OPEN',
    escalated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX idx_escalations_complaint_id ON escalations(complaint_id);
CREATE INDEX idx_escalations_status ON escalations(status);
CREATE TRIGGER trg_escalations_updated_at BEFORE UPDATE ON escalations
    FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

-- ============================================================================
-- 6. GOVERNANCE
-- ============================================================================

CREATE TABLE audit_logs (
    id              BIGSERIAL PRIMARY KEY,
    user_id         UUID REFERENCES users(id) ON DELETE SET NULL,  -- NULL = system action
    action          VARCHAR(100) NOT NULL,          -- e.g. 'COMPLAINT_STATUS_CHANGE', 'USER_ROLE_UPDATE'
    entity_type     VARCHAR(50) NOT NULL,
    entity_id       VARCHAR(100) NOT NULL,           -- text to accommodate UUID or int PKs uniformly
    old_value       JSONB,
    new_value       JSONB,
    ip_address      INET,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_audit_logs_entity ON audit_logs(entity_type, entity_id);
CREATE INDEX idx_audit_logs_user_id ON audit_logs(user_id);
CREATE INDEX idx_audit_logs_created_at ON audit_logs(created_at);

-- ============================================================================
-- 7. SEED: base roles & permissions (minimal bootstrap — extended in Module 8)
-- ============================================================================

INSERT INTO roles (name, description) VALUES
    ('CITIZEN', 'Reports and tracks civic complaints'),
    ('COUNCILLOR', 'Manages complaints within a ward'),
    ('WORKER', 'Executes field resolution work'),
    ('COMMISSIONER', 'Oversees all wards and escalations'),
    ('ADMIN', 'Manages system configuration and users');

-- ============================================================================
-- END OF SCHEMA
-- ============================================================================
