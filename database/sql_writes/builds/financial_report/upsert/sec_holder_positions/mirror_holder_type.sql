-- SQL write action — stats.sec_holder_positions UPDATE (mirror the holder
-- registry's type). Executed by builds/financial_report/reclassify.py
-- (HolderReclassifier) through HolderUpsert.mirror_position_types, right
-- after the re-derived stats.sec_holders rows are upserted: the position
-- rows carry a denormalized copy of the holder's type / sub_type
-- (holder_type / sub_type — the column the Security Owners table reads),
-- so a re-derivation of the rule database/sec_statics/holder_type_rules.json
-- must land on both tables. Set-based: every position row of the given
-- holders that differs from its registry row is rewritten in one statement;
-- rows already matching the registry are left untouched.
--
-- Params (asyncpg $n, in order):
--   $1 holder_ids  TEXT[] — the holders whose position rows are re-mirrored
UPDATE stats.sec_holder_positions AS p
   SET holder_type = h.type,
       sub_type    = h.sub_type
  FROM stats.sec_holders AS h
 WHERE p.holder_id = h.holder_id
   AND p.holder_id = ANY($1::text[])
   AND (p.holder_type IS DISTINCT FROM h.type
        OR p.sub_type IS DISTINCT FROM h.sub_type)
