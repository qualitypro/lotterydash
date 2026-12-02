-- LotteryDash printer calibration and printing.

CREATE TABLE printing.printers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    device_key TEXT NOT NULL UNIQUE
        CHECK (btrim(device_key) <> ''),
    name TEXT NOT NULL
        CHECK (btrim(name) <> ''),
    manufacturer TEXT,
    model TEXT,
    driver_name TEXT,
    device_uri TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(configuration) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE printing.calibration_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    printer_id UUID NOT NULL
        REFERENCES printing.printers(id),

    template_version_id UUID NOT NULL
        REFERENCES playslip.template_versions(id),

    mapping_revision_id UUID NOT NULL,

    profile_name TEXT NOT NULL
        CHECK (btrim(profile_name) <> ''),

    version_number INTEGER NOT NULL
        CHECK (version_number > 0),

    x_offset_mm NUMERIC(12,6) NOT NULL DEFAULT 0
        CHECK (abs(x_offset_mm) < 10000),

    y_offset_mm NUMERIC(12,6) NOT NULL DEFAULT 0
        CHECK (abs(y_offset_mm) < 10000),

    x_scale NUMERIC(12,8) NOT NULL DEFAULT 1
        CHECK (x_scale > 0 AND x_scale < 100),

    y_scale NUMERIC(12,8) NOT NULL DEFAULT 1
        CHECK (y_scale > 0 AND y_scale < 100),

    rotation_degrees NUMERIC(10,6) NOT NULL DEFAULT 0
        CHECK (rotation_degrees BETWEEN -360 AND 360),

    mark_diameter_mm NUMERIC(10,4) NOT NULL DEFAULT 2
        CHECK (
            mark_diameter_mm > 0
            AND mark_diameter_mm < 100
        ),

    coordinate_system TEXT NOT NULL DEFAULT 'physical_mm'
        CHECK (coordinate_system = 'physical_mm'),

    is_verified BOOLEAN NOT NULL DEFAULT FALSE,

    verified_at TIMESTAMPTZ,

    source_document JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(source_document) = 'object'),

    source_checksum CHAR(64)
        CHECK (source_checksum ~ '^[0-9a-f]{64}$'),

    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    FOREIGN KEY (
        mapping_revision_id,
        template_version_id
    )
        REFERENCES playslip.mapping_revisions (
            id, template_version_id
        ),

    CHECK (
        NOT is_verified OR verified_at IS NOT NULL
    ),

    UNIQUE (
        printer_id,
        mapping_revision_id,
        profile_name,
        version_number
    ),

    UNIQUE (id, mapping_revision_id),

    UNIQUE (
        id,
        printer_id,
        mapping_revision_id
    )
);

CREATE TABLE printing.calibration_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    profile_id UUID NOT NULL,

    mapping_revision_id UUID NOT NULL,

    run_name TEXT NOT NULL,

    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (
            status IN (
                'pending',
                'running',
                'completed',
                'failed',
                'cancelled'
            )
        ),

    expected_field_count INTEGER
        CHECK (expected_field_count >= 0),

    measured_field_count INTEGER NOT NULL DEFAULT 0
        CHECK (measured_field_count >= 0),

    max_error_mm NUMERIC(12,6)
        CHECK (max_error_mm >= 0
            AND max_error_mm < 10000),

    rms_error_mm NUMERIC(12,6)
        CHECK (rms_error_mm >= 0
            AND rms_error_mm < 10000),

    source_document JSONB NOT NULL DEFAULT '{}'::jsonb,

    notes TEXT,

    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    completed_at TIMESTAMPTZ,

    FOREIGN KEY (
        profile_id,
        mapping_revision_id
    )
        REFERENCES printing.calibration_profiles (
            id, mapping_revision_id
        ),

    CHECK (
        expected_field_count IS NULL
        OR measured_field_count <= expected_field_count
    ),

    CHECK (
        completed_at IS NULL
        OR completed_at >= started_at
    ),

    UNIQUE (id, mapping_revision_id)
);

CREATE TABLE printing.calibration_measurements (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,

    run_id UUID NOT NULL,

    mapping_revision_id UUID NOT NULL,

    field_id UUID NOT NULL,

    sample_number INTEGER NOT NULL DEFAULT 1
        CHECK (sample_number > 0),

    expected_x_mm NUMERIC(12,6) NOT NULL
        CHECK (abs(expected_x_mm) < 10000),

    expected_y_mm NUMERIC(12,6) NOT NULL
        CHECK (abs(expected_y_mm) < 10000),

    measured_x_mm NUMERIC(12,6) NOT NULL
        CHECK (abs(measured_x_mm) < 10000),

    measured_y_mm NUMERIC(12,6) NOT NULL
        CHECK (abs(measured_y_mm) < 10000),

    error_x_mm NUMERIC(12,6)
        GENERATED ALWAYS AS (
            measured_x_mm - expected_x_mm
        ) STORED,

    error_y_mm NUMERIC(12,6)
        GENERATED ALWAYS AS (
            measured_y_mm - expected_y_mm
        ) STORED,

    confidence NUMERIC(7,6)
        CHECK (confidence BETWEEN 0 AND 1),

    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    FOREIGN KEY (
        run_id,
        mapping_revision_id
    )
        REFERENCES printing.calibration_runs (
            id, mapping_revision_id
        ),

    FOREIGN KEY (
        field_id,
        mapping_revision_id
    )
        REFERENCES playslip.fields (
            id, mapping_revision_id
        ),

    UNIQUE (run_id, field_id, sample_number)
);

CREATE TABLE printing.field_offsets (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,

    profile_id UUID NOT NULL,

    mapping_revision_id UUID NOT NULL,

    field_id UUID NOT NULL,

    x_offset_mm NUMERIC(12,6) NOT NULL DEFAULT 0
        CHECK (abs(x_offset_mm) < 10000),

    y_offset_mm NUMERIC(12,6) NOT NULL DEFAULT 0
        CHECK (abs(y_offset_mm) < 10000),

    is_measured BOOLEAN NOT NULL DEFAULT FALSE,

    confidence NUMERIC(7,6)
        CHECK (confidence BETWEEN 0 AND 1),

    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    FOREIGN KEY (
        profile_id,
        mapping_revision_id
    )
        REFERENCES printing.calibration_profiles (
            id, mapping_revision_id
        ),

    FOREIGN KEY (
        field_id,
        mapping_revision_id
    )
        REFERENCES playslip.fields (
            id, mapping_revision_id
        ),

    UNIQUE (profile_id, field_id)
);

ALTER TABLE workspace.project_revisions
    ADD CONSTRAINT project_revision_mapping_unique
    UNIQUE (id, mapping_revision_id);

CREATE TABLE printing.print_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    project_revision_id UUID NOT NULL,

    mapping_revision_id UUID NOT NULL,

    printer_id UUID NOT NULL
        REFERENCES printing.printers(id),

    calibration_profile_id UUID NOT NULL,

    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (
            status IN (
                'queued',
                'rendering',
                'rendered',
                'submitted',
                'completed',
                'failed',
                'cancelled'
            )
        ),

    copies INTEGER NOT NULL DEFAULT 1
        CHECK (copies BETWEEN 1 AND 1000),

    is_test BOOLEAN NOT NULL DEFAULT FALSE,

    renderer_version TEXT,

    spooler_job_id TEXT,

    print_settings JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(print_settings) = 'object'),

    render_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(render_snapshot) = 'object'),

    error_message TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    submitted_at TIMESTAMPTZ,

    completed_at TIMESTAMPTZ,

    FOREIGN KEY (
        project_revision_id,
        mapping_revision_id
    )
        REFERENCES workspace.project_revisions (
            id, mapping_revision_id
        ),

    FOREIGN KEY (
        calibration_profile_id,
        printer_id,
        mapping_revision_id
    )
        REFERENCES printing.calibration_profiles (
            id, printer_id, mapping_revision_id
        ),

    CHECK (
        completed_at IS NULL
        OR completed_at >= created_at
    )
);

CREATE TABLE printing.print_artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    print_job_id UUID NOT NULL
        REFERENCES printing.print_jobs(id),

    artifact_type TEXT NOT NULL
        CHECK (btrim(artifact_type) <> ''),

    filename TEXT NOT NULL
        CHECK (btrim(filename) <> ''),

    media_type TEXT NOT NULL DEFAULT 'application/pdf',

    storage_uri TEXT,

    content BYTEA,

    checksum CHAR(64) NOT NULL
        CHECK (checksum ~ '^[0-9a-f]{64}$'),

    size_bytes BIGINT NOT NULL
        CHECK (size_bytes >= 0),

    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    CHECK (
        storage_uri IS NOT NULL
        OR content IS NOT NULL
    ),

    CHECK (
        content IS NULL
        OR size_bytes = octet_length(content)
    ),

    CHECK (
        content IS NULL
        OR checksum = encode(sha256(content), 'hex')
    )
);

CREATE TABLE printing.print_job_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,

    print_job_id UUID NOT NULL
        REFERENCES printing.print_jobs(id),

    event_type TEXT NOT NULL,

    previous_status TEXT,

    new_status TEXT,

    message TEXT,

    details JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_calibration_profiles_printer
    ON printing.calibration_profiles (
        printer_id, created_at DESC
    );

CREATE INDEX idx_calibration_profiles_mapping
    ON printing.calibration_profiles (
        mapping_revision_id
    );

CREATE INDEX idx_calibration_runs_profile
    ON printing.calibration_runs (profile_id);

CREATE INDEX idx_field_offsets_field
    ON printing.field_offsets (field_id);

CREATE INDEX idx_print_jobs_project
    ON printing.print_jobs (project_revision_id);

CREATE INDEX idx_print_jobs_printer
    ON printing.print_jobs (
        printer_id, created_at DESC
    );

CREATE INDEX idx_print_jobs_status
    ON printing.print_jobs (status, created_at);

CREATE INDEX idx_print_artifacts_job
    ON printing.print_artifacts (print_job_id);

CREATE INDEX idx_print_job_events_job
    ON printing.print_job_events (
        print_job_id, id
    );

CREATE TRIGGER printers_updated_at
    BEFORE UPDATE ON printing.printers
    FOR EACH ROW
    EXECUTE FUNCTION lottery.set_updated_at();

CREATE TRIGGER print_jobs_updated_at
    BEFORE UPDATE ON printing.print_jobs
    FOR EACH ROW
    EXECUTE FUNCTION lottery.set_updated_at();

CREATE FUNCTION printing.validate_job_transition()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status = NEW.status THEN
        RETURN NEW;
    END IF;

    IF NOT (
        (OLD.status = 'queued'
            AND NEW.status IN (
                'rendering', 'cancelled', 'failed'
            ))
        OR
        (OLD.status = 'rendering'
            AND NEW.status IN (
                'rendered', 'failed', 'cancelled'
            ))
        OR
        (OLD.status = 'rendered'
            AND NEW.status IN (
                'submitted', 'failed', 'cancelled'
            ))
        OR
        (OLD.status = 'submitted'
            AND NEW.status IN (
                'completed', 'failed', 'cancelled'
            ))
    ) THEN
        RAISE EXCEPTION
            'Invalid print job transition: % -> %',
            OLD.status, NEW.status
            USING ERRCODE = '23514';
    END IF;

    IF NEW.status = 'submitted' THEN
        NEW.submitted_at = clock_timestamp();
    END IF;

    IF NEW.status IN (
        'completed', 'failed', 'cancelled'
    ) THEN
        NEW.completed_at = clock_timestamp();
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_print_job_transition
    BEFORE UPDATE OF status
    ON printing.print_jobs
    FOR EACH ROW
    EXECUTE FUNCTION printing.validate_job_transition();

CREATE FUNCTION printing.record_job_event()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN

        INSERT INTO printing.print_job_events (
            print_job_id,
            event_type,
            new_status
        )
        VALUES (
            NEW.id,
            'created',
            NEW.status
        );

    ELSIF OLD.status IS DISTINCT FROM NEW.status THEN

        INSERT INTO printing.print_job_events (
            print_job_id,
            event_type,
            previous_status,
            new_status
        )
        VALUES (
            NEW.id,
            'status_changed',
            OLD.status,
            NEW.status
        );

    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER record_print_job_event
    AFTER INSERT OR UPDATE
    ON printing.print_jobs
    FOR EACH ROW
    EXECUTE FUNCTION printing.record_job_event();

CREATE VIEW printing.calibration_summary AS
SELECT
    p.id AS profile_id,
    p.profile_name,
    p.version_number,
    p.printer_id,
    p.mapping_revision_id,
    p.is_verified,
    count(f.id) AS corrected_fields,
    count(f.id) FILTER (
        WHERE f.is_measured
    ) AS measured_fields
FROM printing.calibration_profiles p
LEFT JOIN printing.field_offsets f
    ON f.profile_id = p.id
GROUP BY p.id;

CREATE VIEW printing.print_job_history AS
SELECT
    j.id,
    j.status,
    j.project_revision_id,
    j.mapping_revision_id,
    j.calibration_profile_id,
    p.name AS printer_name,
    j.copies,
    j.is_test,
    j.created_at,
    j.submitted_at,
    j.completed_at,
    j.error_message
FROM printing.print_jobs j
JOIN printing.printers p
    ON p.id = j.printer_id;

COMMENT ON TABLE printing.calibration_profiles IS
    'Versioned physical printer calibration settings';

COMMENT ON TABLE printing.field_offsets IS
    'Individual field corrections in physical millimeters';

COMMENT ON TABLE printing.print_jobs IS
    'Print history with exact project, mapping and profile references';

COMMENT ON TABLE printing.print_artifacts IS
    'Generated print documents with SHA-256 verification';
