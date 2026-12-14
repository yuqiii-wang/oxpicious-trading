-- The holder registry as the build's matcher reads it (HolderUpsert.
-- load_holder_registry): every stats.sec_holders row. The type / sub_type
-- are not reused for a verdict (the rule re-derives them each run); only
-- the stored aliases carry over. No args.
SELECT holder_id, name, type, sub_type, aliases
  FROM stats.sec_holders
