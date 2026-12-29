import assert from "node:assert/strict";
import { test } from "node:test";
import { addDays, addMonths, monthWeeks, timesBetween, weekdayOf } from "./calendar.ts";

test("suma días y meses sin salirse del mes", () => {
  assert.equal(addDays("2026-12-31", 1), "2027-01-01");
  assert.equal(addDays("2028-03-01", -1), "2028-02-29");
  assert.equal(addMonths("2026-12-28", 1), "2027-01-28");
  assert.equal(addMonths("2027-01-31", 1), "2027-02-28");
  assert.equal(addMonths("2027-01-15", -1), "2026-12-15");
});

test("el mes empieza en lunes y trae seis semanas", () => {
  const weeks = monthWeeks("2026-12-28");
  assert.equal(weeks.length, 6);
  assert.equal(weeks[0]![0], "2026-11-30");
  assert.equal(weeks[0]![1], "2026-12-01");
  assert.equal(weekdayOf(weeks[3]![0]!), 0);
});

test("las horas incluyen el inicio y el final", () => {
  const times = timesBetween("09:00", "10:00");
  assert.deepEqual(times, ["09:00", "09:15", "09:30", "09:45", "10:00"]);
});
