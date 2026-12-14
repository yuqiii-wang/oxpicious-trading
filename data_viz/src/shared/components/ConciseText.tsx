/**
 * ConciseText — concise rendering for long explanation text in table
 * cells (the config pages' Schedule / Notes columns): text at or under
 * `SHORT` characters renders plain; longer text clamps to `lines` lines
 * with an ellipsis, hover shows the FULL text in a Tooltip, and click
 * toggles the clamp. The click stops propagation, so a cell inside a
 * clickable row (the Service page's row click opens the edit dialog)
 * expands in place without triggering the row action.
 */
import { useState, type MouseEvent } from "react";
import { Tooltip, Typography } from "@mui/material";

/** Texts at or under this length render plain — no clamp machinery.
 *  Small on purpose: at a config-table column's width even a ~90-char
 *  text wraps past 2 lines, so anything longer than a sentence clamps. */
const SHORT = 60;

interface ConciseTextProps {
  /** The cell text (null/empty renders the placeholder). */
  text: string | null | undefined;
  /** Collapsed line clamp (default 2). */
  lines?: number;
  /** Rendered when text is null/empty (default "—"). */
  placeholder?: string;
}

export default function ConciseText({
  text,
  lines = 2,
  placeholder = "—",
}: ConciseTextProps) {
  const [expanded, setExpanded] = useState(false);
  if (text == null || text === "") {
    return (
      <Typography variant="body2" sx={{ color: "text.disabled" }}>
        {placeholder}
      </Typography>
    );
  }
  if (text.length <= SHORT) {
    return <Typography variant="body2">{text}</Typography>;
  }
  const toggle = (e: MouseEvent) => {
    e.stopPropagation();
    setExpanded((x) => !x);
  };
  return (
    <Tooltip title={expanded ? "" : text}>
      <Typography
        variant="body2"
        onClick={toggle}
        sx={{
          cursor: "pointer",
          display: "-webkit-box",
          WebkitBoxOrient: "vertical",
          WebkitLineClamp: expanded ? "none" : lines,
          overflow: "hidden",
        }}
      >
        {text}
      </Typography>
    </Tooltip>
  );
}
