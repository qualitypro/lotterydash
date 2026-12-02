-- LotteryDash playslip and AutoMap persistence.

CREATE TABLE playslip.templates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    game_id BIGINT
        REFERENCES lottery.games(id),
    code TEXT NOT NULL UNIQUE
        CHECK (btrim(code) <> ''),
    name TEXT NOT NULL
        CHECK (btrim(name) <> ''),
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE playslip.template_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_id UUID NOT NULL
        REFERENCES playslip.templates(id),
    version_number INTEGER NOT NULL
        CHECK (version_number > 0),
    paper_width_mm NUMERIC(10,4)
        CHECK (paper_width_mm > 0
            AND paper_width_mm < 10000),
    paper_height_mm NUMERIC(10,4)
        CHECK (paper_height_mm > 0
            AND paper_height_mm < 10000),
    scan_width_px INTEGER
        CHECK (scan_width_px > 0),
    scan_height_px INTEGER
        CHECK (scan_height_px > 0),
    scan_dpi NUMERIC(10,3)
        CHECK (scan_dpi > 0 AND scan_dpi < 100000),
    orientation TEXT NOT NULL DEFAULT 'portrait'
        CHECK (
            orientation IN (
                'portrait', 'landscape', 'unknown'
            )
        ),
    dimensions_verified BOOLEAN NOT NULL DEFAULT FALSE,
    slip_corners JSONB,
    source_document JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_checksum CHAR(64)
        CHECK (source_checksum ~ '^[0-9a-f]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        NOT dimensions_verified
        OR (
            paper_width_mm IS NOT NULL
            AND paper_height_mm IS NOT NULL
        )
    ),
    CHECK (
        (scan_width_px IS NULL) =
        (scan_height_px IS NULL)
    ),
    UNIQUE (template_id, version_number)
);

CREATE TABLE playslip.template_assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_version_id UUID NOT NULL
        REFERENCES playslip.template_versions(id),
    asset_type TEXT NOT NULL,
    filename TEXT NOT NULL,
    media_type TEXT,
    storage_uri TEXT,
    content BYTEA,
    checksum CHAR(64)
        CHECK (checksum ~ '^[0-9a-f]{64}$'),
    size_bytes BIGINT CHECK (size_bytes >= 0),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        storage_uri IS NOT NULL
        OR content IS NOT NULL
    ),
    CHECK (
        content IS NULL
        OR size_bytes IS NULL
        OR size_bytes = octet_length(content)
    ),
    CHECK (
        content IS NULL
        OR checksum IS NULL
        OR checksum = encode(sha256(content), 'hex')
    )
);

CREATE TABLE playslip.mapping_revisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_version_id UUID NOT NULL
        REFERENCES playslip.template_versions(id),
    revision_number INTEGER NOT NULL
        CHECK (revision_number > 0),
    parent_revision_id UUID,
    mapping_method TEXT NOT NULL DEFAULT 'manual'
        CHECK (
            mapping_method IN (
                'manual', 'automap', 'hybrid', 'imported'
            )
        ),
    coordinate_system TEXT NOT NULL
        CHECK (
            coordinate_system IN (
                'image_px', 'physical_mm', 'normalized'
            )
        ),
    algorithm_version TEXT,
    source_document JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_checksum CHAR(64)
        CHECK (source_checksum ~ '^[0-9a-f]{64}$'),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (template_version_id, revision_number),
    UNIQUE (id, template_version_id),
    FOREIGN KEY (
        parent_revision_id, template_version_id
    )
        REFERENCES playslip.mapping_revisions (
            id, template_version_id
        ),
    CHECK (
        parent_revision_id IS NULL
        OR parent_revision_id <> id
    )
);

CREATE TABLE playslip.panels (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mapping_revision_id UUID NOT NULL
        REFERENCES playslip.mapping_revisions(id),
    panel_index INTEGER NOT NULL
        CHECK (panel_index >= 0),
    label TEXT,
    x DOUBLE PRECISION NOT NULL
        CHECK (x >= 0 AND x < 'Infinity'::float8),
    y DOUBLE PRECISION NOT NULL
        CHECK (y >= 0 AND y < 'Infinity'::float8),
    width DOUBLE PRECISION NOT NULL
        CHECK (width > 0 AND width < 'Infinity'::float8),
    height DOUBLE PRECISION NOT NULL
        CHECK (height > 0 AND height < 'Infinity'::float8),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (mapping_revision_id, panel_index),
    UNIQUE (id, mapping_revision_id)
);

CREATE TABLE playslip.fields (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mapping_revision_id UUID NOT NULL
        REFERENCES playslip.mapping_revisions(id),
    panel_id UUID,
    field_key TEXT NOT NULL
        CHECK (btrim(field_key) <> ''),
    field_type TEXT NOT NULL
        CHECK (btrim(field_type) <> ''),
    label TEXT,
    x DOUBLE PRECISION NOT NULL
        CHECK (x >= 0 AND x < 'Infinity'::float8),
    y DOUBLE PRECISION NOT NULL
        CHECK (y >= 0 AND y < 'Infinity'::float8),
    width DOUBLE PRECISION
        CHECK (width > 0 AND width < 'Infinity'::float8),
    height DOUBLE PRECISION
        CHECK (height > 0 AND height < 'Infinity'::float8),
    confidence NUMERIC(7,6)
        CHECK (confidence BETWEEN 0 AND 1),
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    FOREIGN KEY (panel_id, mapping_revision_id)
        REFERENCES playslip.panels (
            id, mapping_revision_id
        ),
    UNIQUE (mapping_revision_id, field_key),
    UNIQUE (id, mapping_revision_id)
);

CREATE TABLE playslip.field_mappings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    field_id UUID NOT NULL
        REFERENCES playslip.fields(id),
    logical_key TEXT NOT NULL
        CHECK (btrim(logical_key) <> ''),
    logical_value JSONB NOT NULL,
    number_pool_id BIGINT
        REFERENCES lottery.number_pools(id),
    selection_position SMALLINT
        CHECK (selection_position > 0),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (field_id, logical_key)
);

CREATE TABLE playslip.mapping_diagnostics (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mapping_revision_id UUID NOT NULL
        REFERENCES playslip.mapping_revisions(id),
    field_id UUID,
    diagnostic_code TEXT NOT NULL,
    severity TEXT NOT NULL
        CHECK (
            severity IN ('info', 'warning', 'error')
        ),
    message TEXT NOT NULL,
    measurements JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (field_id, mapping_revision_id)
        REFERENCES playslip.fields (
            id, mapping_revision_id
        )
);

CREATE TABLE playslip.mapping_approvals (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    mapping_revision_id UUID NOT NULL
        REFERENCES playslip.mapping_revisions(id),
    decision TEXT NOT NULL
        CHECK (
            decision IN (
                'approved', 'rejected', 'revoked'
            )
        ),
    approved_by TEXT NOT NULL DEFAULT CURRENT_USER,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE workspace.project_revisions
    ADD COLUMN mapping_revision_id UUID
        REFERENCES playslip.mapping_revisions(id);

CREATE INDEX idx_template_assets_version
    ON playslip.template_assets (template_version_id);

CREATE INDEX idx_mapping_fields_panel
    ON playslip.fields (panel_id);

CREATE INDEX idx_mapping_diagnostics_revision
    ON playslip.mapping_diagnostics (
        mapping_revision_id
    );

CREATE INDEX idx_mapping_approvals_revision
    ON playslip.mapping_approvals (
        mapping_revision_id, id DESC
    );

CREATE INDEX idx_project_revision_mapping
    ON workspace.project_revisions (
        mapping_revision_id
    );

CREATE TRIGGER templates_updated_at
    BEFORE UPDATE ON playslip.templates
    FOR EACH ROW
    EXECUTE FUNCTION lottery.set_updated_at();

CREATE FUNCTION playslip.validate_geometry()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    max_x DOUBLE PRECISION;
    max_y DOUBLE PRECISION;
BEGIN
    SELECT
        CASE m.coordinate_system
            WHEN 'image_px'
                THEN t.scan_width_px::float8
            WHEN 'physical_mm'
                THEN t.paper_width_mm::float8
            WHEN 'normalized'
                THEN 1::float8
        END,
        CASE m.coordinate_system
            WHEN 'image_px'
                THEN t.scan_height_px::float8
            WHEN 'physical_mm'
                THEN t.paper_height_mm::float8
            WHEN 'normalized'
                THEN 1::float8
        END
    INTO max_x, max_y
    FROM playslip.mapping_revisions m
    JOIN playslip.template_versions t
        ON t.id = m.template_version_id
    WHERE m.id = NEW.mapping_revision_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Mapping revision not found'
            USING ERRCODE = '23503';
    END IF;

    IF max_x IS NOT NULL
       AND NEW.x + COALESCE(NEW.width, 0) > max_x THEN
        RAISE EXCEPTION 'Geometry exceeds horizontal bounds'
            USING ERRCODE = '23514';
    END IF;

    IF max_y IS NOT NULL
       AND NEW.y + COALESCE(NEW.height, 0) > max_y THEN
        RAISE EXCEPTION 'Geometry exceeds vertical bounds'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_panel_geometry
    BEFORE INSERT OR UPDATE ON playslip.panels
    FOR EACH ROW
    EXECUTE FUNCTION playslip.validate_geometry();

CREATE TRIGGER validate_field_geometry
    BEFORE INSERT OR UPDATE ON playslip.fields
    FOR EACH ROW
    EXECUTE FUNCTION playslip.validate_geometry();

CREATE VIEW playslip.mapping_status AS
SELECT
    m.id AS mapping_revision_id,
    m.template_version_id,
    m.revision_number,
    m.mapping_method,
    m.coordinate_system,
    COALESCE(a.decision, 'pending') AS approval_status,
    a.created_at AS decision_at
FROM playslip.mapping_revisions m
LEFT JOIN LATERAL (
    SELECT decision, created_at
    FROM playslip.mapping_approvals
    WHERE mapping_revision_id = m.id
    ORDER BY id DESC
    LIMIT 1
) a ON TRUE;

COMMENT ON TABLE playslip.mapping_revisions IS
    'Versioned mappings independent of printer calibration';

COMMENT ON TABLE playslip.fields IS
    'Markable fields and mapping coordinates';

COMMENT ON TABLE playslip.mapping_approvals IS
    'Mapping approval decision history';
