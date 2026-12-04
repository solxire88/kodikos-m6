import { createIntl } from "react-intl";
import { describe, expect, it } from "vitest";
import { messages } from "./i18n";

// Keys the detection and ingest modules write into alerts and data gaps. Keep in step with
// modules/detection (rules.py, records.py, engine.py) and ingest (gap reasons).
const SIGNALS = [
  "feeding_min_down",
  "feeding_min_up",
  "feed_visits_down",
  "feed_visits_up",
  "lying_min_up",
  "lying_min_down",
  "rumination_min_down",
  "rumination_min_up",
  "activity_index_up",
  "activity_index_down",
  "body_temp_c_up",
  "body_temp_c_down",
];
const KEYS = [
  ...SIGNALS.flatMap((s) => [`evidence.${s}`, `alert.reason.${s}`]),
  "alert.reason.mounting_seen",
  "alert.reason.feed_zero_herd",
  "alert.system.camera_offline",
  "alert.system.reader_offline",
  "alert.system.sensor_offline",
  "alert.system.component_down",
  "alert.system.wearables_offline",
  "alert.system.reader_silent",
  "record.repro.missing",
  "record.days_since_calving",
  "record.days_since_heat",
  "record.heat.first_service",
  "record.calving.expected",
  "gap.reason.last_will",
  "gap.reason.device_offline",
  "gap.reason.device_silent",
  "gap.reason.component_down",
];

describe("detection message keys", () => {
  for (const locale of ["en", "ar"] as const) {
    it(`${locale} has every key and formats it`, () => {
      const intl = createIntl({ locale, messages: messages[locale] });
      for (const key of KEYS) {
        expect(messages[locale][key], key).toBeTruthy();
        const text = intl.formatMessage({ id: key }, { hours: 12, days: 1, z: 3.4, scope: "cam1" });
        expect(text, key).not.toMatch(/\{|\}/);
      }
    });
  }
});
