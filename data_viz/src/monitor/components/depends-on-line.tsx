/**
 * DependsOnLine — the service_config `dependent_prev_task` read-out for
 * an expanded process row (2026-12-13, user-directed: clicking a daily
 * process should show what it depends on): the tasks whose DATA must be
 * loaded before this one starts. Entries are service names, rooted
 * dotted prefixes, or bare orchestration tier names (`downloads_daily`
 * = every task of that tier file — the full daily downloads). The
 * nightly task engine starts the task once every entry is loaded; empty
 * = starts on its own verdict.
 */
import Box from "@mui/material/Box";
import Typography from "@mui/material/Typography";

export default function DependsOnLine({ list }: { list: string[] }) {
  return (
    <Typography
      variant="caption"
      color="text.secondary"
      sx={{ display: "block", mb: 0.5 }}
    >
      Depends on:{" "}
      {list.length > 0 ? (
        <Box
          component="span"
          sx={{ fontFamily: "monospace", color: "text.primary" }}
        >
          {list.join(", ")}
        </Box>
      ) : (
        <Box component="span">— (empty dependent_prev_task)</Box>
      )}
      {list.length > 0
        ? " — starts once their data is loaded"
        : " — starts on its own verdict"}{" "}
      (service_config dependent_prev_task)
    </Typography>
  );
}
