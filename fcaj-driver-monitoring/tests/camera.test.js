import assert from "node:assert/strict";
import test from "node:test";
import { makeFrameCapture, openCamera, startFrameLoop } from "../src/services/cameraSession.js";

function cameraFixture() {
  const track = new EventTarget();
  track.stops = 0;
  track.stop = () => track.stops++;
  track.getSettings = () => ({ width: 800, height: 600, frameRate: 29.98 });
  const stream = { getTracks: () => [track], getVideoTracks: () => [track] };
  const video = { srcObject: null, play: async () => {} };
  return { track, stream, video };
}

test("a pending camera request releases a stream delivered after navigation", async () => {
  const fixture = cameraFixture();
  const lifecycle = new AbortController();
  const { promise, resolve } = Promise.withResolvers();
  const pending = openCamera({
    ...fixture, mediaDevices: { getUserMedia: () => promise },
    signal: lifecycle.signal, onEnded: () => {},
  });
  lifecycle.abort();
  resolve(fixture.stream);
  await assert.rejects(pending, { name: "AbortError" });
  assert.equal(fixture.track.stops, 1);
  assert.equal(fixture.video.srcObject, null);
});

test("camera starts, notifies on track ending, and detaches on stop", async () => {
  const fixture = cameraFixture();
  const lifecycle = new AbortController();
  let ended = 0;
  const info = await openCamera({
    ...fixture, mediaDevices: { getUserMedia: async () => fixture.stream },
    signal: lifecycle.signal, onEnded: () => { ended++; lifecycle.abort(); },
  });
  assert.deepEqual(info, { width: 800, height: 600, fps: 30 });
  assert.equal(fixture.video.srcObject, fixture.stream);
  fixture.track.dispatchEvent(new Event("ended"));
  assert.equal(ended, 1);
  assert.equal(fixture.track.stops, 1);
  assert.equal(fixture.video.srcObject, null);
});

test("camera permission errors are propagated without attaching video", async () => {
  const { video } = cameraFixture();
  await assert.rejects(openCamera({
    video, signal: new AbortController().signal, onEnded() {},
    mediaDevices: { getUserMedia: async () => { throw new DOMException("Denied", "NotAllowedError"); } },
  }), { name: "NotAllowedError" });
  assert.equal(video.srcObject, null);
});

test("capture only encodes fresh frames and resizes correctly on one canvas", async () => {
  const video = { currentTime: 1, readyState: 2, videoWidth: 1280, videoHeight: 720 };
  const draws = [];
  const canvas = {
    width: 0, height: 0,
    getContext: () => ({ drawImage: (...args) => draws.push(args) }),
    toBlob: (callback) => callback(new Blob(["image"])),
  };
  const capture = makeFrameCapture(video, canvas);
  assert.ok(await capture());
  assert.equal(await capture(), null);
  video.currentTime = 2;
  assert.ok(await capture());
  assert.equal(draws.length, 2);
  assert.deepEqual(draws[0].slice(1), [0, 0, 640, 360]);
});

test("one request is in flight and stopping aborts without publishing late results", async () => {
  const result = Promise.withResolvers();
  const started = Promise.withResolvers();
  let calls = 0;
  let results = 0;
  let requestSignal;
  const stop = startFrameLoop({
    capture: async () => new Blob(["jpeg"]),
    infer: (_image, { signal }) => { calls++; requestSignal = signal; started.resolve(); return result.promise; },
    onResult: () => results++,
    onError: assert.fail,
    interval: 1,
  });
  try {
    await started.promise;
    await new Promise((resolve) => setTimeout(resolve, 15));
    assert.equal(calls, 1);
    stop();
    assert.equal(requestSignal.aborted, true);
    result.resolve({});
    await result.promise;
    assert.equal(results, 0);
  } finally {
    stop();
  }
});

test("HTTP timeout or rejection retries the next frame", async () => {
  const done = Promise.withResolvers();
  const received = [];
  let attempts = 0;
  // A referenced deadline makes hangs fail this test even when the request timer is unref'ed.
  const guard = setTimeout(() => done.reject(new Error("frame did not retry")), 2000);
  const stop = startFrameLoop({
    capture: async () => new Blob(["jpeg"]),
    infer: async (_image, { signal }) => {
      if (++attempts === 1) throw new Error("offline");
      if (attempts === 2) {
        await new Promise((_, reject) => {
          signal.addEventListener("abort", () => reject(signal.reason), { once: true });
        });
      }
      return { face_detected: false };
    },
    onResult: done.resolve,
    onError: (error) => received.push(error.name === "TimeoutError" ? error.name : error.message),
    interval: 1, retry: 1, timeout: 20,
  });
  try {
    assert.equal((await done.promise).face_detected, false);
    assert.deepEqual(received, ["offline", "TimeoutError"]);
  } finally {
    clearTimeout(guard);
    stop();
  }
});
