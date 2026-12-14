/**
 * ProfileChart — the closure-profile card: each closure class's
 * cross-section by session offset around the closure. The metric toggle
 * (median return / win rate / share of codes up) rides the card header;
 * the taxonomy the classes are bucketed by is printed above the plot.
 * Presentation only — the page owns the fetch and hands it the cells.
 */
import { useMemo, useState } from "react";
import { Box, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import type { HolidayProfileCell } from "@shared/types";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import { HOLIDAY_KIND_LABEL, HOLIDAY_KIND_RULE } from "./constants";
import {
  PROFILE_KINDS,
  PROFILE_KIND_COLOR,
  PROFILE_METRICS,
  buildProfileOption,
  type ProfileMetric,
} from "./profileOption";

interface Props extends BaseChartProps {
  cells: readonly HolidayProfileCell[] | null;
}

export default function ProfileChart({ cells, ...base }: Props) {
  const themeMode = useChartThemeMode();
  const [metric, setMetric] = useState<ProfileMetric>("ret_median");
  const option = useMemo(
    () => (cells ? buildProfileOption(cells, themeMode, metric) : null),
    [cells, themeMode, metric],
  );

  return (
    <BaseChart
      title="Closure profiles — the sessions before and after each class of closure"
      subtitle="Each bar is the MEDIAN over the class's sessions at that offset (T-1 = the eve, T+1 = the first session back): top the cross-section's reading, bottom its turnover gap to the prior-20-session mean. Hover an offset to compare the classes. Weekend T-1 = Friday and T+1 = Monday on holiday-free weeks; a bridged long holiday is one event."
      height={540}
      option={option}
      headerAction={
        <ToggleButtonGroup
          value={metric}
          exclusive
          size="small"
          aria-label="profile metric"
          onChange={(_, v: ProfileMetric | null) => {
            if (v) setMetric(v);
          }}
        >
          {PROFILE_METRICS.map((m) => (
            <ToggleButton key={m.value} value={m.value} sx={{ textTransform: "none" }}>
              {m.label}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
      }
      {...base}
    >
      <Box
        sx={{
          display: "flex",
          flexWrap: "wrap",
          columnGap: 2,
          rowGap: 0.25,
          mb: 0.5,
        }}
      >
        {PROFILE_KINDS.map((kind) => (
          <Typography
            key={kind}
            variant="caption"
            component="span"
            sx={{ display: "inline-flex", alignItems: "center", gap: 0.5, fontSize: "0.7rem" }}
          >
            <Box
              component="span"
              sx={{
                width: 10,
                height: 10,
                borderRadius: "2px",
                bgcolor: PROFILE_KIND_COLOR[kind],
                display: "inline-block",
              }}
            />
            <strong>{HOLIDAY_KIND_LABEL[kind]}</strong>
            <span>{HOLIDAY_KIND_RULE[kind]}</span>
          </Typography>
        ))}
      </Box>
    </BaseChart>
  );
}
