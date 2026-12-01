/**
 * service-resource-trend — the monitor UI scope's shared per-service
 * resource trend: the service's self-sampled CPU / RAM / VRAM curve over
 * its heartbeat beats (the resource-monitor twin of service-run-trend —
 * the service comes from an expanded table row's expansion).
 */
import ServiceResourceTrend from "./ServiceResourceTrend";

export default ServiceResourceTrend;
export { RESOURCE_HOURS } from "./ServiceResourceTrend";
export { default as ServiceResourceTrendChart } from "./ServiceResourceTrendChart";
