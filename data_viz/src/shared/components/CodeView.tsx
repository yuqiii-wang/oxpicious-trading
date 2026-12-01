/**
 * CodeView — the shared programming-code display block: a monospace <pre>
 * on the theme's muted surface (action.hover bg + divider border, correct
 * in both theme modes), horizontal scroll, optional max-height viewport and
 * a copy-to-clipboard button. `language="sql"` adds a lightweight keyword /
 * string / number / comment highlight (one regex tokenizer, no external
 * dependency — colors ride palette paths so both themes stay legible).
 *
 * Use wherever raw code is surfaced in the UI (the DB audit's full SQL
 * statements, future config / script viewers) instead of hand-rolled
 * <pre> blocks.
 */
import { memo, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Box, IconButton, Tooltip } from "@mui/material";
import {
  Check as CheckIcon,
  ContentCopy as CopyIcon,
} from "@mui/icons-material";

export type CodeLanguage = "sql" | "text";

export interface CodeViewProps {
  /** The raw source text (rendered verbatim, whitespace preserved). */
  code: string;
  /** Highlighter to apply — "text" (default) renders plain. */
  language?: CodeLanguage;
  /** Scroll-viewport max height (CSS px number or any CSS length);
   *  default unbounded (grows with content). */
  maxHeight?: number | string;
  /** Copy-to-clipboard button in the corner. Default true. */
  copyable?: boolean;
}

/** SQL vocabulary the highlighter tints as keywords — the pg dialect the
 *  repo's statements actually use (pg_stat_statements text + DDL). */
const SQL_KEYWORDS = new Set([
  "SELECT", "FROM", "WHERE", "JOIN", "LEFT", "RIGHT", "FULL", "INNER",
  "OUTER", "CROSS", "ON", "GROUP", "BY", "ORDER", "HAVING", "LIMIT",
  "OFFSET", "INSERT", "INTO", "VALUES", "UPDATE", "SET", "DELETE",
  "CREATE", "TABLE", "VIEW", "MATERIALIZED", "INDEX", "ALTER", "DROP",
  "WITH", "AS", "AND", "OR", "NOT", "NULL", "IN", "EXISTS", "CASE",
  "WHEN", "THEN", "ELSE", "END", "DISTINCT", "UNION", "ALL", "BETWEEN",
  "LIKE", "ILIKE", "RETURNING", "CONFLICT", "DO", "NOTHING", "DEFAULT",
  "PRIMARY", "KEY", "FOREIGN", "REFERENCES", "UNIQUE", "CHECK",
  "CONSTRAINT", "CASCADE", "RESTRICT", "USING", "NATURAL", "ASC",
  "DESC", "NULLS", "FIRST", "LAST", "FOR", "NOWAIT", "SKIP", "LOCKED",
  "BOOLEAN", "SMALLINT", "INTEGER", "INT", "BIGINT", "REAL", "DOUBLE",
  "PRECISION", "NUMERIC", "DECIMAL", "TEXT", "VARCHAR", "CHAR", "DATE",
  "TIME", "TIMESTAMP", "TIMESTAMPTZ", "INTERVAL", "JSONB", "JSON",
  "UUID", "BYTEA", "SERIAL", "BIGSERIAL", "TRUE", "FALSE", "IS", "ISNULL",
  "NOTNULL", "ANY", "SOME", "OVER", "PARTITION", "ROWS", "RANGE",
  "PRECEDING", "FOLLOWING", "CURRENT", "ROW", "EXPLAIN", "ANALYZE",
  "VACUUM", "TRUNCATE", "COMMENT", "GRANT", "REVOKE", "BEGIN", "COMMIT",
  "ROLLBACK", "IF",
]);

/** Token kinds the SQL highlighter produces. */
type SqlTokenKind = "plain" | "keyword" | "string" | "number" | "placeholder" | "comment";

interface SqlToken {
  text: string;
  kind: SqlTokenKind;
}

/** One alternation pass over the source — comments | strings | numbers |
 *  pg $n placeholders | identifiers (checked against the keyword set). */
const SQL_TOKEN_RE =
  /(--[^\n]*|\/\*[\s\S]*?\*\/|'(?:[^']|'')*'|\d+(?:\.\d+)?|\$\d+|[A-Za-z_][A-Za-z0-9_]*)/g;

/** Tokenize SQL source into colored spans' input — no dependency, good
 *  enough for audit readability (not a parser; quoting edge cases aside). */
function tokenizeSql(code: string): SqlToken[] {
  const tokens: SqlToken[] = [];
  let last = 0;
  for (const m of code.matchAll(SQL_TOKEN_RE)) {
    const start = m.index;
    if (start > last) {
      tokens.push({ text: code.slice(last, start), kind: "plain" });
    }
    const t = m[0];
    let kind: SqlTokenKind;
    if (t.startsWith("--") || t.startsWith("/*")) {
      kind = "comment";
    } else if (t.startsWith("'")) {
      kind = "string";
    } else if (t.startsWith("$")) {
      kind = "placeholder";
    } else if (/^\d/.test(t)) {
      kind = "number";
    } else if (SQL_KEYWORDS.has(t.toUpperCase())) {
      kind = "keyword";
    } else {
      kind = "plain";
    }
    tokens.push({ text: t, kind });
    last = start + t.length;
  }
  if (last < code.length) {
    tokens.push({ text: code.slice(last), kind: "plain" });
  }
  return tokens;
}

/** Palette-path colors per token kind — resolved by MUI's sx at render
 *  time, so both theme modes stay legible without importing the theme. */
const TOKEN_SX: Record<SqlTokenKind, Record<string, unknown>> = {
  plain: {},
  keyword: { color: "primary.main", fontWeight: 600 },
  string: { color: "success.main" },
  number: { color: "secondary.main" },
  placeholder: { color: "warning.dark", fontWeight: 600 },
  comment: { color: "text.secondary", fontStyle: "italic" },
};

/** Highlighted content for a source string (memo-friendly: callers wrap
 *  in useMemo keyed on the source). */
function highlighted(code: string, language: CodeLanguage): ReactNode {
  if (language === "sql") {
    return tokenizeSql(code).map((tk, i) => {
      if (tk.kind === "plain") return tk.text;
      return (
        <Box key={i} component="span" sx={TOKEN_SX[tk.kind]}>
          {tk.text}
        </Box>
      );
    });
  }
  return code;
}

function CodeViewImpl({
  code,
  language = "text",
  maxHeight,
  copyable = true,
}: CodeViewProps) {
  const content = useMemo(() => highlighted(code, language), [code, language]);

  // Copy-to-clipboard: a short "copied" ack flips the icon back after a beat.
  const [copied, setCopied] = useState(false);
  const copyTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (copyTimer.current != null) clearTimeout(copyTimer.current);
  }, []);
  const copy = () => {
    void navigator.clipboard
      .writeText(code)
      .then(() => {
        setCopied(true);
        if (copyTimer.current != null) clearTimeout(copyTimer.current);
        copyTimer.current = setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => {
        // Clipboard unavailable (permissions / insecure context) — leave
        // the icon untouched; the text is selectable regardless.
      });
  };

  return (
    <Box
      sx={{
        position: "relative",
        minWidth: 0,
        bgcolor: "action.hover",
        border: "1px solid",
        borderColor: "divider",
        borderRadius: 1,
      }}
    >
      {copyable && (
        <Tooltip title={copied ? "copied" : "copy"}>
          <IconButton
            size="small"
            aria-label={copied ? "copied" : "copy code"}
            onClick={copy}
            sx={{ position: "absolute", top: 2, right: 2, zIndex: 1, opacity: 0.7 }}
          >
            {copied ? <CheckIcon sx={{ fontSize: 15 }} /> : <CopyIcon sx={{ fontSize: 15 }} />}
          </IconButton>
        </Tooltip>
      )}
      <Box
        component="pre"
        sx={{
          m: 0,
          p: 1.25,
          pr: copyable ? 4.5 : 1.25,
          fontFamily: "monospace",
          fontSize: "0.72rem",
          lineHeight: 1.55,
          whiteSpace: "pre",
          overflowX: "auto",
          overflowY: "auto",
          maxHeight,
          color: "text.primary",
          tabSize: 2,
        }}
      >
        {content}
      </Box>
    </Box>
  );
}

const CodeView = memo(CodeViewImpl);
export default CodeView;
