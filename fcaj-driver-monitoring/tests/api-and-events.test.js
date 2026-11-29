import assert from "node:assert/strict";
import test from "node:test";
import { fetchDriverEvents } from "../src/services/eventsApi.js";
import { inferDriverFrame } from "../src/services/edgeInferenceApi.js";
import { csvCell, dailyEventCounts, eventCounts, eventsInRange, hourlyEventCounts, normalizeEvent } from "../src/services/eventMetrics.js";

test("AWS integration uses the GET contract and preserves the server records", async (t) => {
  const records = [{ event_id: "confirmed-1", type: "DROWSINESS" }];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url.pathname, "/sandbox/events");
    assert.equal(url.searchParams.get("driver_id"), "driver test");
    assert.equal(url.searchParams.get("limit"), "10");
    assert.equal(options.method, "GET");
    assert.equal(options.headers.Authorization, "Bearer test-token");
    return Response.json({ driver_id: "driver test", events: records });
  });
  const result = await fetchDriverEvents({
    baseUrl: "https://aws-test.invalid/sandbox/", driverId: "driver test", limit: 10, idToken: "test-token",
  });
  assert.deepEqual(result, { driverId: "driver test", count: 1, events: records });
});

test("missing config, cloud errors and malformed responses never create mock events", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async () => new Response("service error", { status: 503 }));
  await assert.rejects(fetchDriverEvents({ baseUrl: "" }), /not configured/);
  assert.equal(mock.mock.callCount(), 0);
  await assert.rejects(fetchDriverEvents({ baseUrl: "https://aws-test.invalid" }), /HTTP 503/);
  mock.mock.mockImplementation(async () => Response.json({ events: [null] }));
  await assert.rejects(fetchDriverEvents({ baseUrl: "https://aws-test.invalid" }), /events array/);
  mock.mock.mockImplementation(async () => Response.json({ events: [] }));
  assert.deepEqual((await fetchDriverEvents({ baseUrl: "https://aws-test.invalid" })).events, []);
});

test("the edge client posts exactly one JPEG upload field", async (t) => {
  const image = new Blob(["jpg"], { type: "image/jpeg" });
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(new URL(url).pathname, "/api/v1/inference/frame");
    assert.equal(options.method, "POST");
    assert.equal(options.body.get("file").type, "image/jpeg");
    assert.equal(await options.body.get("file").text(), "jpg");
    return Response.json({ face_detected: false, driver_state: { state: "UNKNOWN" } });
  });
  assert.equal((await inferDriverFrame(image)).driver_state.state, "UNKNOWN");
});

test("dates, daily/hourly bins and CSV use only returned records", () => {
  const now = Date.parse("2026-11-27T10:00:00Z");
  const records = [
    { type: "DROWSINESS", timestamp: "2026-11-27T03:01:00Z" },
    { type: "DISTRACTION", timestamp: Date.parse("2026-11-26T05:03:00Z") / 1000 },
    { type: "OCCLUDED", timestamp: "2026-11-01T03:01:00Z" },
    { type: "other", timestamp: "unknown" },
  ].map(normalizeEvent);
  const lastWeek = eventsInRange(records, "7d", now);
  assert.deepEqual(eventCounts(lastWeek), { drowsiness: 1, distraction: 1, occluded: 0, other: 0, all: 2 });
  const days = dailyEventCounts(lastWeek, 7, now);
  assert.equal(days.at(-1).drowsiness, 1);
  assert.equal(days.at(-2).distraction, 1);
  assert.equal(hourlyEventCounts(lastWeek)[3], 1);
  assert.equal(eventsInRange(records, "all", now).length, 4);
  assert.equal(csvCell('A,"B"'), '"A,""B"""');
  assert.equal(csvCell("=5+1"), "\"'=5+1\"");
});
