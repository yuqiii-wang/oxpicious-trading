/**
 * AnalysisCard — the one card of every Analysis landing page (Commons /
 * Derivatives / Composites / Text / Signals / Debt): icon + title, the
 * ONE-sentence description, and a few keyword tag chips, inside a
 * CardActionArea that navigates to the analysis's detail page. Extracted
 * from the six landing pages' identical card bodies so the description +
 * tag layout lives in one place.
 */
import type { ReactNode } from "react";
import { Box, Card, CardActionArea, CardContent, Typography } from "@mui/material";
import PostChip from "@/shared/components/post-feed/PostChip";

export interface AnalysisCardProps {
  /** The page's small primary-color icon, shown left of the title. */
  icon: ReactNode;
  /** Display title. */
  title: string;
  /** The one-sentence description of what the analysis computes. */
  description: string;
  /** A few keyword tags rendered as small outlined chips. */
  tags: readonly string[];
  /** Navigate to the analysis's detail page. */
  onOpen: () => void;
}

export default function AnalysisCard({
  icon,
  title,
  description,
  tags,
  onOpen,
}: AnalysisCardProps) {
  return (
    <Card variant="outlined" sx={{ height: "100%" }}>
      <CardActionArea onClick={onOpen} sx={{ height: "100%" }}>
        <CardContent
          sx={{ height: "100%", display: "flex", flexDirection: "column", gap: 1 }}
        >
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            {icon}
            <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
              {title}
            </Typography>
          </Box>
          <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>
            {description}
          </Typography>
          <Box sx={{ display: "flex", gap: 0.5, flexWrap: "wrap" }}>
            {tags.map((t) => (
              <PostChip key={t} label={t} />
            ))}
          </Box>
        </CardContent>
      </CardActionArea>
    </Card>
  );
}
