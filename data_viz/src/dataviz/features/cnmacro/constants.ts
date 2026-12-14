/** The Macro page's CN-region echarts.connect group — every PBoC-side
 *  chart on the region passes it (registered once at app startup through
 *  connectChartsByGroup in main.tsx, beside the debt / macro / usmacro
 *  groups), so the crosshair tooltip and the zoom window stay shared across
 *  the region's panels (same x-axis date). */
export const CNMACRO_CHART_GROUP = "cnmacro";

/** The CN region's monthly-statistics group (./monthly) — a MONTH-END
 *  calendar, so it stays apart from the daily `cnmacro` group: the slider
 *  and the crosshair sync inside a calendar. */
export const CNMACRO_MONTHLY_CHART_GROUP = "cnmacro-monthly";
