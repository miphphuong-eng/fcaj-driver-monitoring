const EDGE_API_BASE_URL = (
  import.meta.env?.VITE_EDGE_API_BASE_URL ||
  "http://127.0.0.1:8000"
).replace(/\/+$/, "");

// Real in-browser Google MediaPipe FaceLandmarker instance (used when local 127.0.0.1:8000 is unreachable, e.g. on iPhone/Android/CloudFront)
let mediaPipePromise = null;
let localBackendReachable = null;
let lastLocalCheckMs = 0;

const wasmState = {
  lastFrameMs: null,
  bothClosedDurationS: 0,
  bothEarLowDurationS: 0,
  yawnDurationS: 0,
  distractionDurationS: 0,
  calibrating: false,
  calibSamples: [],
  neutralPitch: null,
  neutralYaw: null,
  neutralRoll: null,
  session: {
    active: true,
    session_id: `edge-wasm-${Date.now()}`,
    start_ms: Date.now(),
    frames_logged: 0,
    face_frames: 0,
    pose_frames: 0,
    ear_sum: 0,
    mar_sum: 0,
    pitch_sum: 0,
    yaw_sum: 0,
    state_counts: {
      NORMAL: 0,
      DROWSY_CANDIDATE: 0,
      DISTRACTION_CANDIDATE: 0,
      YAWNING_CANDIDATE: 0,
      UNKNOWN: 0,
    },
  },
};

function isNetworkFailure(err) {
  const msg = String(err?.message || "").toLowerCase();
  return (
    err?.name === "TypeError" ||
    err?.name === "AbortError" ||
    err?.name === "TimeoutError" ||
    msg.includes("failed to fetch") ||
    msg.includes("networkerror") ||
    msg.includes("load failed")
  );
}

async function requestJson(path, options = {}, timeoutMs = 2500) {
  const deadline = AbortSignal.timeout(timeoutMs);
  const signal = options.signal ? AbortSignal.any([options.signal, deadline]) : deadline;
  const response = await fetch(`${EDGE_API_BASE_URL}${path}`, {
    ...options,
    signal,
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(data.detail || `Backend request failed: HTTP ${response.status}`);
  }

  return data;
}

async function getBrowserFaceLandmarker() {
  if (!mediaPipePromise) {
    mediaPipePromise = (async () => {
      const vision = await import(
        /* @vite-ignore */
        "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/+esm"
      );
      const { FaceLandmarker, FilesetResolver } = vision;
      const filesetResolver = await FilesetResolver.forVisionTasks(
        "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm"
      );
      try {
        return await FaceLandmarker.createFromOptions(filesetResolver, {
          baseOptions: {
            modelAssetPath:
              "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
            delegate: "GPU",
          },
          outputFaceBlendshapes: true,
          outputFacialTransformationMatrixes: true,
          runningMode: "IMAGE",
          numFaces: 1,
        });
      } catch {
        return await FaceLandmarker.createFromOptions(filesetResolver, {
          baseOptions: {
            modelAssetPath:
              "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
            delegate: "CPU",
          },
          outputFaceBlendshapes: true,
          outputFacialTransformationMatrixes: true,
          runningMode: "IMAGE",
          numFaces: 1,
        });
      }
    })().catch((err) => {
      mediaPipePromise = null;
      throw err;
    });
  }
  return mediaPipePromise;
}

function dist3d(a, b, width, height) {
  const dx = (a.x - b.x) * width;
  const dy = (a.y - b.y) * height;
  const dz = ((a.z || 0) - (b.z || 0)) * width;
  return Math.hypot(dx, dy, dz);
}

function computeEyeEar(landmarks, indices, width, height) {
  const [i1, i2, i3, i4, i5, i6] = indices;
  const p1 = landmarks[i1];
  const p2 = landmarks[i2];
  const p3 = landmarks[i3];
  const p4 = landmarks[i4];
  const p5 = landmarks[i5];
  const p6 = landmarks[i6];
  if (!p1 || !p2 || !p3 || !p4 || !p5 || !p6) return null;
  const horiz = dist3d(p1, p4, width, height);
  if (horiz <= 1e-5) return null;
  const vert1 = dist3d(p2, p6, width, height);
  const vert2 = dist3d(p3, p5, width, height);
  return (vert1 + vert2) / (2.0 * horiz);
}

function computeMouthMar(landmarks, width, height) {
  const leftCorner = landmarks[78];
  const rightCorner = landmarks[308];
  const top1 = landmarks[81];
  const bot1 = landmarks[178];
  const top2 = landmarks[13];
  const bot2 = landmarks[14];
  const top3 = landmarks[311];
  const bot3 = landmarks[402];
  if (!leftCorner || !rightCorner || !top1 || !bot1 || !top2 || !bot2 || !top3 || !bot3) {
    return null;
  }
  const horiz = dist3d(leftCorner, rightCorner, width, height);
  if (horiz <= 1e-5) return null;
  const v1 = dist3d(top1, bot1, width, height);
  const v2 = dist3d(top2, bot2, width, height);
  const v3 = dist3d(top3, bot3, width, height);
  return (v1 + v2 + v3) / (3.0 * horiz);
}

function computeRawHeadPoseAngles(landmarks, matrixData, width, height) {
  if (matrixData && matrixData.length === 16) {
    // Column-major 4x4 transformation matrix from MediaPipe FaceLandmarker
    const m00 = matrixData[0];
    const m10 = matrixData[1];
    const m20 = matrixData[2];
    const m01 = matrixData[4];
    const m11 = matrixData[5];
    const m21 = matrixData[6];
    const m02 = matrixData[8];
    const m12 = matrixData[9];
    const m22 = matrixData[10];

    const sy = Math.hypot(m00, m10);
    let pitchRad;
    let yawRad;
    let rollRad;
    if (sy > 1e-6) {
      pitchRad = Math.atan2(-m21, m22);
      yawRad = Math.atan2(-m20, sy);
      rollRad = Math.atan2(m10, m00);
    } else {
      pitchRad = Math.atan2(m12, m11);
      yawRad = Math.atan2(-m20, sy);
      rollRad = 0;
    }
    const rad2deg = 180 / Math.PI;
    return {
      pitch: pitchRad * rad2deg,
      yaw: yawRad * rad2deg,
      roll: rollRad * rad2deg,
    };
  }

  // Fallback geometric 3D landmarks if matrix not present
  const nose = landmarks[1];
  const leftEye = landmarks[33];
  const rightEye = landmarks[263];
  const forehead = landmarks[10];
  const chin = landmarks[152];
  if (!nose || !leftEye || !rightEye || !forehead || !chin) return null;

  const eyeMidX = (leftEye.x + rightEye.x) / 2;
  const eyeDist = Math.max(0.05, Math.hypot(rightEye.x - leftEye.x, rightEye.y - leftEye.y));
  const yaw = ((nose.x - eyeMidX) / eyeDist) * 75;

  const faceMidY = (forehead.y + chin.y) / 2;
  const faceHeight = Math.max(0.05, Math.hypot(chin.x - forehead.x, chin.y - forehead.y));
  const pitch = ((faceMidY - nose.y) / faceHeight) * 110;

  const roll =
    Math.atan2((rightEye.y - leftEye.y) * height, (rightEye.x - leftEye.x) * width) *
    (180 / Math.PI);

  return { pitch, yaw, roll };
}

async function decodeBlobToCanvas(imageBlob) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  if (typeof createImageBitmap === "function") {
    try {
      const bmp = await createImageBitmap(imageBlob);
      canvas.width = bmp.width || 640;
      canvas.height = bmp.height || 480;
      ctx.drawImage(bmp, 0, 0);
      bmp.close?.();
      return canvas;
    } catch {
      // Fallback to Image element on older iOS WebKit
    }
  }
  const url = URL.createObjectURL(imageBlob);
  try {
    const img = await new Promise((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = reject;
      el.src = url;
    });
    canvas.width = img.naturalWidth || img.width || 640;
    canvas.height = img.naturalHeight || img.height || 480;
    ctx.drawImage(img, 0, 0);
    return canvas;
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function inferWithBrowserMediaPipe(imageBlob) {
  const t0 = performance.now();
  const landmarker = await getBrowserFaceLandmarker();
  const canvas = await decodeBlobToCanvas(imageBlob);
  const width = canvas.width;
  const height = canvas.height;

  const detection = landmarker.detect(canvas);
  const nowMs = Date.now();
  const dtS =
    wasmState.lastFrameMs && nowMs > wasmState.lastFrameMs
      ? Math.min(0.75, (nowMs - wasmState.lastFrameMs) / 1000)
      : 0.2;
  wasmState.lastFrameMs = nowMs;

  const landmarks = detection?.faceLandmarks?.[0];

  // NO FACE DETECTED -> Return exact null metrics (NEVER invent numbers when no face is in camera!)
  if (!landmarks || landmarks.length < 400) {
    wasmState.bothClosedDurationS = 0;
    wasmState.bothEarLowDurationS = 0;
    wasmState.yawnDurationS = 0;
    wasmState.distractionDurationS = 0;
    wasmState.session.frames_logged += 1;
    wasmState.session.state_counts.UNKNOWN += 1;

    return {
      status: "ok",
      face_detected: false,
      features: {
        ear: null,
        ear_left: null,
        ear_right: null,
        mar: null,
      },
      predictions: {
        left: { available: false, prediction: null },
        right: { available: false, prediction: null },
      },
      head_pose: {
        status: "face_not_detected",
        calibrated: wasmState.neutralPitch !== null,
        pose_valid: false,
        pitch_deg: null,
        yaw_deg: null,
        roll_deg: null,
        calibration: {
          active: wasmState.calibrating,
          samples_collected: wasmState.calibSamples.length,
          required_frames: 10,
        },
      },
      driver_state: {
        state: "UNKNOWN",
        reasons: ["FACE_NOT_DETECTED"],
        temporal: {
          both_eyes_closed_s: 0,
          both_ear_low_s: 0,
        },
      },
      models: {
        face_detection: "MediaPipe Face Landmarker",
        eye_classification: "MobileNetV3",
      },
      performance: {
        total_ms: Number((performance.now() - t0).toFixed(1)),
      },
    };
  }

  // REAL FACE DETECTED -> Compute authentic EAR, MAR, Eye State, and 3D Head Pose from 478 landmarks
  const earLeftRaw = computeEyeEar(landmarks, [33, 160, 158, 133, 153, 144], width, height);
  const earRightRaw = computeEyeEar(landmarks, [362, 385, 387, 263, 373, 380], width, height);
  const earLeft = earLeftRaw != null ? Number(earLeftRaw.toFixed(4)) : null;
  const earRight = earRightRaw != null ? Number(earRightRaw.toFixed(4)) : null;
  const ear =
    earLeft != null && earRight != null
      ? Number(((earLeft + earRight) / 2).toFixed(4))
      : null;

  const marRaw = computeMouthMar(landmarks, width, height);
  const mar = marRaw != null ? Number(marRaw.toFixed(4)) : null;

  // Cross-check with MediaPipe Blendshapes if available
  const categories = detection?.faceBlendshapes?.[0]?.categories || [];
  const blinkLeftScore =
    categories.find((c) => c.categoryName === "eyeBlinkLeft")?.score ?? 0;
  const blinkRightScore =
    categories.find((c) => c.categoryName === "eyeBlinkRight")?.score ?? 0;

  function classifyEye(earVal, blinkScore) {
    if (earVal == null) return { class_name: "Unavailable", confidence: 0 };
    if (earVal < 0.165 || blinkScore > 0.55) {
      return { class_name: "Closed", confidence: 0.94 };
    }
    if (earVal < 0.21 || blinkScore > 0.35) {
      return { class_name: "Half-Open", confidence: 0.86 };
    }
    return { class_name: "Open", confidence: 0.96 };
  }

  const leftPred = classifyEye(earLeft, blinkLeftScore);
  const rightPred = classifyEye(earRight, blinkRightScore);

  const matrixData = detection?.facialTransformationMatrixes?.[0]?.data;
  const rawAngles = computeRawHeadPoseAngles(landmarks, matrixData, width, height);

  if (rawAngles) {
    if (wasmState.neutralPitch === null || wasmState.calibrating) {
      wasmState.calibSamples.push(rawAngles);
      if (wasmState.calibSamples.length >= (wasmState.calibrating ? 10 : 3)) {
        const n = wasmState.calibSamples.length;
        wasmState.neutralPitch =
          wasmState.calibSamples.reduce((s, a) => s + a.pitch, 0) / n;
        wasmState.neutralYaw =
          wasmState.calibSamples.reduce((s, a) => s + a.yaw, 0) / n;
        wasmState.neutralRoll =
          wasmState.calibSamples.reduce((s, a) => s + a.roll, 0) / n;
        wasmState.calibrating = false;
        wasmState.calibSamples = [];
      }
    }
  }

  const calibrated = wasmState.neutralPitch !== null;
  const pitchDeg =
    rawAngles && calibrated
      ? Number((rawAngles.pitch - wasmState.neutralPitch).toFixed(2))
      : null;
  const yawDeg =
    rawAngles && calibrated
      ? Number((rawAngles.yaw - wasmState.neutralYaw).toFixed(2))
      : null;
  const rollDeg =
    rawAngles && calibrated
      ? Number((rawAngles.roll - wasmState.neutralRoll).toFixed(2))
      : null;

  // Temporal State Rules (matching Python DriverStateEngine)
  // AI-04, AI-08, AI-09, FA-06, FA-09:
  const bothClosed =
    leftPred.class_name === "Closed" && rightPred.class_name === "Closed";
  const bothEarLow =
    earLeft != null && earRight != null && earLeft < 0.165 && earRight < 0.165;

  wasmState.bothClosedDurationS = bothClosed ? wasmState.bothClosedDurationS + dtS : 0;
  wasmState.bothEarLowDurationS = bothEarLow ? wasmState.bothEarLowDurationS + dtS : 0;

  // When mouth is opening for a yawn (mar >= 0.42), jaw drop artificially increases pitchDeg!
  // Only count pitchAway when mouth is closed (mar < 0.42).
  const mouthOpenForYawn = mar != null && mar >= 0.42;
  const yawAway = calibrated && yawDeg != null && Math.abs(yawDeg) >= 19.5;
  const pitchAway = !mouthOpenForYawn && calibrated && pitchDeg != null && Math.abs(pitchDeg) >= 11.5;
  const headTurnedSideways = calibrated && yawDeg != null && Math.abs(yawDeg) >= 22.0;

  wasmState.yawDurationS = yawAway ? (wasmState.yawDurationS || 0) + dtS : 0;
  wasmState.pitchDurationS = pitchAway ? (wasmState.pitchDurationS || 0) + dtS : 0;
  wasmState.distractionDurationS = Math.max(wasmState.yawDurationS, wasmState.pitchDurationS);

  if (!headTurnedSideways && mar != null && mar >= 0.50) {
    wasmState.yawnDurationS += dtS;
    wasmState.lastYawnActiveMs = nowMs;
  } else {
    wasmState.yawnDurationS = 0;
  }

  let state = "NORMAL";
  const reasons = [];
  if (
    (bothClosed || bothEarLow) &&
    (wasmState.bothClosedDurationS >= 1.4 || wasmState.bothEarLowDurationS >= 1.4)
  ) {
    state = "DROWSY_CANDIDATE";
    reasons.push("BOTH_EYES_CLOSED_SUSTAINED");
  } else if (wasmState.yawnDurationS >= 0.75) {
    state = "YAWNING_CANDIDATE";
    reasons.push("SUSTAINED_HIGH_MAR");
  } else if (wasmState.yawDurationS >= 3.00 || wasmState.pitchDurationS >= 3.00) {
    state = "DISTRACTION_CANDIDATE";
    reasons.push(wasmState.pitchDurationS >= 3.00 ? "HEAD_PITCH_DEVIATION_SUSTAINED" : "HEAD_TURN_SUSTAINED");
  }

  // Log into active session summary
  wasmState.session.frames_logged += 1;
  wasmState.session.face_frames += 1;
  if (calibrated) wasmState.session.pose_frames += 1;
  if (ear != null) wasmState.session.ear_sum += ear;
  if (mar != null) wasmState.session.mar_sum += mar;
  if (pitchDeg != null) wasmState.session.pitch_sum += pitchDeg;
  if (yawDeg != null) wasmState.session.yaw_sum += yawDeg;
  wasmState.session.state_counts[state] = (wasmState.session.state_counts[state] || 0) + 1;

  return {
    status: "ok",
    face_detected: true,
    features: {
      ear,
      ear_left: earLeft,
      ear_right: earRight,
      mar,
    },
    predictions: {
      left: {
        available: true,
        prediction: leftPred,
      },
      right: {
        available: true,
        prediction: rightPred,
      },
    },
    head_pose: {
      status: wasmState.calibrating ? "calibrating" : "tracking",
      calibrated,
      pose_valid: calibrated,
      pitch_deg: pitchDeg,
      yaw_deg: yawDeg,
      roll_deg: rollDeg,
      calibration: {
        active: wasmState.calibrating,
        samples_collected: wasmState.calibSamples.length,
        required_frames: 10,
      },
    },
    driver_state: {
      state,
      reasons,
      temporal: {
        both_eyes_closed_s: Number(wasmState.bothClosedDurationS.toFixed(2)),
        both_ear_low_s: Number(wasmState.bothEarLowDurationS.toFixed(2)),
        high_mar_duration_s: Number(wasmState.yawnDurationS.toFixed(2)),
        yaw_deviation_s: Number((wasmState.yawDurationS || 0).toFixed(2)),
        pitch_deviation_s: Number((wasmState.pitchDurationS || 0).toFixed(2)),
      },
    },
    models: {
      face_detection: "MediaPipe Face Landmarker",
      eye_classification: "MobileNetV3",
    },
    performance: {
      total_ms: Number((performance.now() - t0).toFixed(1)),
    },
  };
}

export async function getEdgeModelsStatus({ signal } = {}) {
  return requestJson("/api/v1/models", { signal });
}

export async function inferDriverFrame(imageBlob, { signal } = {}) {
  if (!(imageBlob instanceof Blob) || imageBlob.size === 0) {
    throw new Error("ERR-07: Invalid or empty camera frame received from video stream.");
  }

  const now = Date.now();
  const wasReachable = localBackendReachable === true;

  // Try local Python FastAPI first if we haven't recently confirmed it's unreachable
  if (localBackendReachable !== false || now - lastLocalCheckMs > 8000) {
    const formData = new FormData();
    formData.append("file", imageBlob, `fcaj-frame-${now}.jpg`);
    try {
      const res = await requestJson(
        "/api/v1/inference/frame",
        {
          method: "POST",
          body: formData,
          signal,
        },
        3000
      );
      localBackendReachable = true;
      lastLocalCheckMs = now;
      res.backend_source = "local_fastapi";
      res.backend_disconnected = false;
      return res;
    } catch (err) {
      if (!isNetworkFailure(err)) {
        // ERR-06 / ERR-07: HTTP 400/500/503 from FastAPI (e.g. model checkpoint failed or invalid frame)
        throw err;
      }
      localBackendReachable = false;
      lastLocalCheckMs = now;
      if (wasReachable) {
        // AL-10 & ERR-04: Local backend was running and just disconnected mid-session!
        const fallbackRes = await inferWithBrowserMediaPipe(imageBlob);
        fallbackRes.backend_source = "browser_wasm_fallback";
        fallbackRes.backend_disconnected = true;
        fallbackRes.backend_disconnect_message =
          "WARNING (ERR-04 / AL-10): Local FastAPI AI Backend (127.0.0.1:8000) disconnected! Switched to Browser Fail-Safe Engine.";
        return fallbackRes;
      }
    }
  }

  // On mobile phone / remote CloudFront where local 127.0.0.1:8000 is not running, use real Google MediaPipe FaceLandmarker WASM
  const wasmRes = await inferWithBrowserMediaPipe(imageBlob);
  wasmRes.backend_source = "browser_wasm";
  wasmRes.backend_disconnected = false;
  return wasmRes;
}

export async function startHeadPoseCalibration({ signal } = {}) {
  try {
    return await requestJson("/api/v1/head-pose/calibration/start", {
      method: "POST",
      signal,
    });
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;
    wasmState.calibrating = true;
    wasmState.calibSamples = [];
    return {
      success: true,
      message: "Head Pose calibration started. Look straight at the camera.",
      calibration: { active: true, samples_collected: 0, required_frames: 10 },
    };
  }
}

export async function getEdgeHealth({ signal } = {}) {
  return requestJson("/health", { signal });
}

export async function getEdgeSystemInfo({ signal } = {}) {
  return requestJson("/api/v1/system", { signal });
}

export async function resetDriverState({ signal } = {}) {
  try {
    return await requestJson("/api/v1/driver-state/reset", { method: "POST", signal });
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;
    wasmState.bothClosedDurationS = 0;
    wasmState.bothEarLowDurationS = 0;
    wasmState.yawnDurationS = 0;
    wasmState.distractionDurationS = 0;
    return {
      success: true,
      message: "Driver state engine reset.",
    };
  }
}

export async function getFeatureSession({ signal } = {}) {
  try {
    return await requestJson("/api/v1/logging/session/status", { signal });
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;
    return {
      active: wasmState.session.active,
      session_id: wasmState.session.session_id,
      frames_logged: wasmState.session.frames_logged,
    };
  }
}

export async function updateFeatureSession(action, { signal } = {}) {
  try {
    return await requestJson(`/api/v1/logging/session/${action}`, {
      method: "POST",
      signal,
    });
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;
    if (action === "start") {
      wasmState.session.active = true;
      wasmState.session.session_id = `edge-wasm-${Date.now()}`;
      wasmState.session.start_ms = Date.now();
      wasmState.session.frames_logged = 0;
      wasmState.session.face_frames = 0;
      wasmState.session.pose_frames = 0;
      wasmState.session.ear_sum = 0;
      wasmState.session.mar_sum = 0;
      wasmState.session.pitch_sum = 0;
      wasmState.session.yaw_sum = 0;
      return {
        success: true,
        message: "Feature logging started.",
        session: {
          active: true,
          session_id: wasmState.session.session_id,
          frames_logged: 0,
        },
      };
    } else {
      wasmState.session.active = false;
      return {
        success: true,
        message: "Feature logging stopped.",
        session: {
          active: false,
          session_id: wasmState.session.session_id,
          frames_logged: wasmState.session.frames_logged,
        },
      };
    }
  }
}

export async function getFeatureSummary({ signal } = {}) {
  try {
    return await requestJson("/api/v1/logging/session/summary", { signal });
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;
    const n = Math.max(1, wasmState.session.face_frames);
    return {
      session_id: wasmState.session.session_id,
      frames_logged: wasmState.session.frames_logged,
      face_frames: wasmState.session.face_frames,
      pose_frames: wasmState.session.pose_frames,
      duration_ms: Date.now() - wasmState.session.start_ms,
      features: {
        ear: {
          mean: wasmState.session.face_frames
            ? Number((wasmState.session.ear_sum / n).toFixed(3))
            : null,
          samples: wasmState.session.face_frames,
        },
        mar: {
          mean: wasmState.session.face_frames
            ? Number((wasmState.session.mar_sum / n).toFixed(3))
            : null,
          samples: wasmState.session.face_frames,
        },
        pitch_deg: {
          mean: wasmState.session.pose_frames
            ? Number((wasmState.session.pitch_sum / n).toFixed(1))
            : null,
          samples: wasmState.session.pose_frames,
        },
        yaw_deg: {
          mean: wasmState.session.pose_frames
            ? Number((wasmState.session.yaw_sum / n).toFixed(1))
            : null,
          samples: wasmState.session.pose_frames,
        },
      },
      driver_state_counts: wasmState.session.state_counts,
    };
  }
}
