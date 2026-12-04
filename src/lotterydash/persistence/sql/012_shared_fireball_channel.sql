-- Shared Fireball channel, derived from immutable published results.
-- Never count the same Fireball drawing once per Pick game.
CREATE VIEW lottery.fireball_observations AS
SELECT g.jurisdiction_id, c.draw_date, c.draw_period,
       c.game_id, c.draw_id, c.revision_id, n.number_value AS digit
FROM lottery.current_draw_results c
JOIN lottery.games g ON g.id = c.game_id
JOIN lottery.jurisdictions j ON j.id = g.jurisdiction_id
JOIN lottery.draw_numbers n ON n.revision_id = c.revision_id
WHERE j.code = 'US-FL'
  AND g.code IN ('pick2', 'pick3', 'pick4', 'pick5')
  AND c.draw_period IN ('midday', 'evening')
  AND c.verification_status IN ('official', 'reconciled')
  AND c.bonus_status IN ('official', 'reconciled')
  AND n.pool_code = 'fireball'
  AND n.number_role = 'bonus'
  AND n.position = 1;

CREATE VIEW lottery.fireball_results AS
SELECT jurisdiction_id, draw_date, draw_period,
       CASE WHEN count(DISTINCT digit) = 1
                 AND bool_and(digit BETWEEN 0 AND 9)
            THEN min(digit) END AS digit,
       CASE WHEN count(DISTINCT digit) = 1
                 AND bool_and(digit BETWEEN 0 AND 9)
            THEN 'available' ELSE 'conflicting' END AS status,
       count(DISTINCT game_id) AS contributing_games,
       array_agg(DISTINCT revision_id ORDER BY revision_id) AS source_revision_ids
FROM lottery.fireball_observations
GROUP BY jurisdiction_id, draw_date, draw_period;

COMMENT ON VIEW lottery.fireball_results IS
'One shared Florida Fireball result per date and session; conflicting values withheld, missing observations absent, corrections follow current published revisions.';
