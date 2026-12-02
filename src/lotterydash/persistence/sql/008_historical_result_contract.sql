-- P10B.4C.3C.2A.2 candidate only
-- Separate winning-result validation from ticket selection.

CREATE OR REPLACE FUNCTION
lottery.validate_explicit_historical_result_v1(
    target_revision bigint,
    definition jsonb
)
RETURNS void
LANGUAGE plpgsql
AS $function$
DECLARE
    document jsonb;
    configured jsonb;
    actual jsonb;
    field_name text;
    pool_code text;
    pool_role text;
    lower_bound integer;
    upper_bound integer;
    expected_count integer;
    actual_count integer;
    distinct_count integer;
    main_count integer := 0;
    bonus_count integer := 0;
    required_bonus_count integer := 0;
BEGIN
    IF jsonb_typeof(definition)
       IS DISTINCT FROM 'object'
    THEN
        RAISE EXCEPTION 'Invalid result definition'
            USING ERRCODE = '23514';
    END IF;

    IF jsonb_typeof(definition -> 'version')
       IS DISTINCT FROM 'number'
       OR (definition ->> 'version')
          IS DISTINCT FROM '1'
    THEN
        RAISE EXCEPTION 'Unsupported result definition version'
            USING ERRCODE = '23514';
    END IF;

    IF jsonb_typeof(definition -> 'pools')
       IS DISTINCT FROM 'array'
    THEN
        RAISE EXCEPTION 'Invalid result definition pools'
            USING ERRCODE = '23514';
    END IF;

    IF jsonb_array_length(definition -> 'pools') = 0
    THEN
        RAISE EXCEPTION 'Empty result definition pools'
            USING ERRCODE = '23514';
    END IF;

    IF jsonb_typeof(definition -> 'bonus_states')
       IS DISTINCT FROM 'array'
    THEN
        RAISE EXCEPTION 'Invalid result bonus policy'
            USING ERRCODE = '23514';
    END IF;

    IF jsonb_array_length(
        definition -> 'bonus_states'
    ) = 0
    THEN
        RAISE EXCEPTION 'Empty result bonus policy'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM jsonb_array_elements(
            definition -> 'bonus_states'
        ) AS b(value)
        WHERE jsonb_typeof(b.value) <> 'string'
           OR b.value NOT IN (
               '"unknown"'::jsonb,
               '"not_applicable"'::jsonb,
               '"present"'::jsonb
           )
    ) THEN
        RAISE EXCEPTION 'Unsupported result bonus policy'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT b.value
        FROM jsonb_array_elements(
            definition -> 'bonus_states'
        ) AS b(value)
        GROUP BY b.value
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION 'Duplicate result bonus state'
            USING ERRCODE = '23514';
    END IF;

    document :=
        lottery.result_document_v1(target_revision);

    IF jsonb_typeof(document)
       IS DISTINCT FROM 'object'
       OR jsonb_typeof(document -> 'pools')
          IS DISTINCT FROM 'array'
    THEN
        RAISE EXCEPTION 'Invalid historical result document'
            USING ERRCODE = '23514';
    END IF;

    IF jsonb_array_length(document -> 'pools') = 0 THEN
        RAISE EXCEPTION 'Empty historical result pools'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM jsonb_array_elements(
            document -> 'pools'
        ) AS p(value)
        WHERE jsonb_typeof(p.value)
              IS DISTINCT FROM 'object'
           OR jsonb_typeof(p.value -> 'code')
              IS DISTINCT FROM 'string'
           OR COALESCE(
               btrim(p.value ->> 'code', U&'\0009\000A\000B\000C\000D\001C\001D\001E\001F\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000'), ''
           ) = ''
           OR COALESCE(p.value ->> 'role', '')
              NOT IN ('main', 'bonus')
           OR jsonb_typeof(p.value -> 'values')
              IS DISTINCT FROM 'array'
    ) THEN
        RAISE EXCEPTION 'Invalid historical result pool'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT p.value ->> 'code'
        FROM jsonb_array_elements(
            document -> 'pools'
        ) AS p(value)
        GROUP BY p.value ->> 'code'
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION 'Duplicate historical result pool'
            USING ERRCODE = '23514';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM jsonb_array_elements(
            document -> 'pools'
        ) AS p(value)
        WHERE p.value ->> 'role' = 'main'
    ) THEN
        RAISE EXCEPTION 'Historical result requires main pool'
            USING ERRCODE = '23514';
    END IF;

    IF COALESCE(document ->> 'bonus_state', '')
       NOT IN ('unknown', 'not_applicable', 'present')
    THEN
        RAISE EXCEPTION 'Invalid historical result bonus state'
            USING ERRCODE = '23514';
    END IF;

    IF (
        document ->> 'bonus_state' = 'present'
    ) IS DISTINCT FROM (
        EXISTS (
            SELECT 1
            FROM jsonb_array_elements(
                document -> 'pools'
            ) AS p(value)
            WHERE p.value ->> 'role' = 'bonus'
        )
    ) THEN
        RAISE EXCEPTION 'Historical result bonus inconsistency'
            USING ERRCODE = '23514';
    END IF;

    IF NOT (
        definition -> 'bonus_states'
        @> jsonb_build_array(document -> 'bonus_state')
    ) THEN
        RAISE EXCEPTION 'Result bonus state not allowed'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT p.value ->> 'code'
        FROM jsonb_array_elements(
            definition -> 'pools'
        ) AS p(value)
        GROUP BY p.value ->> 'code'
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION 'Duplicate result definition pool'
            USING ERRCODE = '23514';
    END IF;

    FOR configured IN
        SELECT value
        FROM jsonb_array_elements(
            definition -> 'pools'
        )
    LOOP
        IF jsonb_typeof(configured)
           IS DISTINCT FROM 'object'
        THEN
            RAISE EXCEPTION 'Invalid result pool definition'
                USING ERRCODE = '23514';
        END IF;

        IF jsonb_typeof(configured -> 'code')
           IS DISTINCT FROM 'string'
           OR COALESCE(
               btrim(
                    configured ->> 'code',
                    U&'\0009\000A\000B\000C\000D\001C\001D\001E\001F\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000'
                ), ''
           ) = ''
        THEN
            RAISE EXCEPTION 'Invalid result pool code'
                USING ERRCODE = '23514';
        END IF;

        pool_code := configured ->> 'code';
        pool_role := configured ->> 'role';

        IF pool_role IS NULL
           OR pool_role NOT IN ('main', 'bonus')
        THEN
            RAISE EXCEPTION 'Invalid result pool role'
                USING ERRCODE = '23514';
        END IF;

        FOREACH field_name IN ARRAY ARRAY[
            'allow_duplicates',
            'order_matters',
            'required'
        ]
        LOOP
            IF jsonb_typeof(configured -> field_name)
               IS DISTINCT FROM 'boolean'
            THEN
                RAISE EXCEPTION
                    'Invalid result pool boolean: %',
                    field_name
                    USING ERRCODE = '23514';
            END IF;
        END LOOP;

        FOREACH field_name IN ARRAY ARRAY[
            'minimum', 'maximum', 'count'
        ]
        LOOP
            IF jsonb_typeof(configured -> field_name)
               IS DISTINCT FROM 'number'
               OR COALESCE(
                   configured ->> field_name, ''
               ) !~ '^[0-9]{1,5}$'
            THEN
                RAISE EXCEPTION
                    'Invalid result pool integer: %',
                    field_name
                    USING ERRCODE = '23514';
            END IF;
        END LOOP;

        lower_bound :=
            (configured ->> 'minimum')::integer;

        upper_bound :=
            (configured ->> 'maximum')::integer;

        expected_count :=
            (configured ->> 'count')::integer;

        IF lower_bound > upper_bound
           OR upper_bound > 32767
           OR expected_count < 1
           OR expected_count > 32767
        THEN
            RAISE EXCEPTION 'Invalid result pool bounds'
                USING ERRCODE = '23514';
        END IF;

        IF NOT (configured ->> 'allow_duplicates')::boolean
           AND expected_count >
               upper_bound - lower_bound + 1
        THEN
            RAISE EXCEPTION 'Impossible result pool count'
                USING ERRCODE = '23514';
        END IF;

        IF pool_role = 'main'
           AND (configured ->> 'required')::boolean
        THEN
            main_count := main_count + 1;
        END IF;

        IF pool_role = 'bonus' THEN
            bonus_count := bonus_count + 1;

            IF (configured ->> 'required')::boolean THEN
                required_bonus_count :=
                    required_bonus_count + 1;
            END IF;
        END IF;

        SELECT p.value
        INTO actual
        FROM jsonb_array_elements(
            document -> 'pools'
        ) AS p(value)
        WHERE p.value ->> 'code' = pool_code;

        IF NOT FOUND THEN
            IF (configured ->> 'required')::boolean THEN
                RAISE EXCEPTION
                    'Required result pool missing: %',
                    pool_code
                    USING ERRCODE = '23514';
            END IF;

            CONTINUE;
        END IF;

        IF actual ->> 'role'
           IS DISTINCT FROM pool_role
        THEN
            RAISE EXCEPTION
                'Historical result pool role mismatch'
                USING ERRCODE = '23514';
        END IF;

        IF EXISTS (
            SELECT 1
            FROM jsonb_array_elements(
                actual -> 'values'
            ) AS n(value)
            WHERE jsonb_typeof(n.value)
                  IS DISTINCT FROM 'number'
               OR COALESCE(n.value #>> '{}', '')
                  !~ '^[0-9]{1,5}$'
        ) THEN
            RAISE EXCEPTION 'Invalid historical result integer'
                USING ERRCODE = '23514';
        END IF;

        SELECT count(*),
               count(DISTINCT n.value)
        INTO actual_count, distinct_count
        FROM jsonb_array_elements(
            actual -> 'values'
        ) AS n(value);

        IF actual_count <> expected_count THEN
            RAISE EXCEPTION
                'Historical result pool count mismatch'
                USING ERRCODE = '23514';
        END IF;

        IF EXISTS (
            SELECT 1
            FROM jsonb_array_elements(
                actual -> 'values'
            ) AS n(value)
            WHERE (n.value #>> '{}')::integer
                  NOT BETWEEN lower_bound AND upper_bound
        ) THEN
            RAISE EXCEPTION
                'Historical result number outside range'
                USING ERRCODE = '23514';
        END IF;

        IF NOT (configured ->> 'allow_duplicates')::boolean
           AND actual_count <> distinct_count
        THEN
            RAISE EXCEPTION
                'Historical result duplicate prohibited'
                USING ERRCODE = '23514';
        END IF;
    END LOOP;

    IF bonus_count = 0
       AND (definition -> 'bonus_states')
           @> '["present"]'::jsonb
    THEN
        RAISE EXCEPTION
            'Present bonus policy requires a bonus pool'
            USING ERRCODE = '23514';
    END IF;

    IF required_bonus_count > 0
       AND (
           jsonb_array_length(
               definition -> 'bonus_states'
           ) <> 1
           OR NOT (
               (definition -> 'bonus_states')
               @> '["present"]'::jsonb
           )
       )
    THEN
        RAISE EXCEPTION
            'Required bonus pool requires present-only policy'
            USING ERRCODE = '23514';
    END IF;

    IF main_count = 0 THEN
        RAISE EXCEPTION 'No configured main result pool'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM jsonb_array_elements(
            document -> 'pools'
        ) AS a(value)
        WHERE NOT EXISTS (
            SELECT 1
            FROM jsonb_array_elements(
                definition -> 'pools'
            ) AS p(value)
            WHERE p.value ->> 'code' =
                  a.value ->> 'code'
        )
    ) THEN
        RAISE EXCEPTION 'Unknown historical result pool'
            USING ERRCODE = '23514';
    END IF;
END;
$function$;


CREATE OR REPLACE FUNCTION lottery.validate_result_content(target_revision bigint)
 RETURNS void
 LANGUAGE plpgsql
AS $function$
DECLARE
    result_row lottery.draw_revisions%ROWTYPE;
    pool_row RECORD;
    actual_count BIGINT;
    distinct_count BIGINT;
    minimum_position INTEGER;
    maximum_position INTEGER;
    configured_role TEXT;
    explicit_definition JSONB;
BEGIN
    SELECT *
      INTO STRICT result_row
      FROM lottery.draw_revisions
     WHERE id = target_revision;

    -- Even unresolved historical results must have
    -- at least one main number.

    IF NOT EXISTS (
        SELECT 1
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
           AND number_role = 'main'
    ) THEN
        RAISE EXCEPTION 'Result contains no main numbers'
            USING ERRCODE = '23514';
    END IF;

    -- Preserve the distinction between missing bonus
    -- information and an actual bonus value of zero.

    IF result_row.bonus_status IN (
        'unknown', 'not_applicable'
    ) AND EXISTS (
        SELECT 1
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
           AND number_role = 'bonus'
    ) THEN
        RAISE EXCEPTION
            'Bonus values inconsistent with bonus status'
            USING ERRCODE = '23514';
    END IF;

    IF result_row.bonus_status IN (
        'official', 'reconciled'
    ) AND NOT EXISTS (
        SELECT 1
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
           AND number_role = 'bonus'
    ) THEN
        RAISE EXCEPTION 'Verified bonus value missing'
            USING ERRCODE = '23514';
    END IF;

    -- Positions must be consecutive within every pool.

    IF EXISTS (
        SELECT pool_code
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
         GROUP BY pool_code
        HAVING min(position) <> 1
            OR max(position) <> count(*)
            OR count(DISTINCT number_role) <> 1
    ) THEN
        RAISE EXCEPTION 'Invalid number pool positions or roles'
            USING ERRCODE = '23514';
    END IF;

    -- Unresolved historical rules are supported.
    -- Game-specific validation cannot be claimed
    -- when the historical rule version is unknown.

    IF result_row.rule_version_id IS NULL THEN
        RETURN;
    END IF;

    -- Historical winning-result definitions are
    -- independent of ticket selection number pools.
    SELECT metadata -> 'historical_result_definition'
      INTO STRICT explicit_definition
      FROM lottery.game_rule_versions
     WHERE id = result_row.rule_version_id;

    IF explicit_definition IS NOT NULL THEN
        PERFORM lottery.validate_explicit_historical_result_v1(
            target_revision,
            explicit_definition
        );

        RETURN;
    END IF;

    IF NOT EXISTS (
        SELECT 1
          FROM lottery.number_pools
         WHERE rule_version_id = result_row.rule_version_id
    ) THEN
        RAISE EXCEPTION 'Rule contains no number pools'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM lottery.draw_numbers n
         WHERE n.revision_id = target_revision
           AND NOT EXISTS (
               SELECT 1
                 FROM lottery.number_pools p
                WHERE p.rule_version_id =
                      result_row.rule_version_id
                  AND p.code = n.pool_code
           )
    ) THEN
        RAISE EXCEPTION 'Unknown number pool'
            USING ERRCODE = '23514';
    END IF;

    FOR pool_row IN
        SELECT *
          FROM lottery.number_pools
         WHERE rule_version_id = result_row.rule_version_id
         ORDER BY id
    LOOP
        configured_role :=
            pool_row.metadata ->> 'number_role';

        IF configured_role IS NULL
           OR configured_role NOT IN ('main', 'bonus')
        THEN
            RAISE EXCEPTION
                'Pool % requires explicit number_role metadata',
                pool_row.code
                USING ERRCODE = '23514';
        END IF;

        SELECT count(*),
               count(DISTINCT number_value),
               min(position),
               max(position)
          INTO actual_count,
               distinct_count,
               minimum_position,
               maximum_position
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
           AND pool_code = pool_row.code;

        IF EXISTS (
            SELECT 1
              FROM lottery.draw_numbers
             WHERE revision_id = target_revision
               AND pool_code = pool_row.code
               AND (
                   number_value < pool_row.minimum_number
                   OR number_value > pool_row.maximum_number
                   OR number_role <> configured_role
               )
        ) THEN
            RAISE EXCEPTION
                'Invalid number range or role in pool %',
                pool_row.code
                USING ERRCODE = '23514';
        END IF;

        IF NOT pool_row.allow_duplicates
           AND actual_count <> distinct_count
        THEN
            RAISE EXCEPTION
                'Duplicate values in pool %',
                pool_row.code
                USING ERRCODE = '23514';
        END IF;

        IF configured_role = 'bonus'
           AND result_row.bonus_status = 'unknown'
        THEN
            IF actual_count <> 0 THEN
                RAISE EXCEPTION
                    'Unknown bonus pool contains values'
                    USING ERRCODE = '23514';
            END IF;

            CONTINUE;
        END IF;

        IF configured_role = 'bonus'
           AND result_row.bonus_status = 'not_applicable'
        THEN
            RAISE EXCEPTION
                'Configured bonus pool contradicts bonus status'
                USING ERRCODE = '23514';
        END IF;

        IF actual_count <> pool_row.selection_count THEN
            RAISE EXCEPTION
                'Pool % expected % numbers but received %',
                pool_row.code,
                pool_row.selection_count,
                actual_count
                USING ERRCODE = '23514';
        END IF;

        IF minimum_position <> 1
           OR maximum_position <> actual_count
        THEN
            RAISE EXCEPTION
                'Invalid positions in pool %',
                pool_row.code
                USING ERRCODE = '23514';
        END IF;
    END LOOP;
END;
$function$;
