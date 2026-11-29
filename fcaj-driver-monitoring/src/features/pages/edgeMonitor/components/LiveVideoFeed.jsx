
import React, { useEffect, useRef, useState } from "react";

import {
  VolumeIcon,
  VolumeOffIcon,
  RefreshIcon,
  CameraIcon,
  VideoIcon,
  VideoOffIcon,
} from "../../../../shared/components/icons/Icons";

import {
  getEdgeModelsStatus,
  getFeatureSession,
  inferDriverFrame,
  resetDriverState,
  startHeadPoseCalibration,
  updateFeatureSession,
} from "../../../../services/edgeInferenceApi";
import { DEFAULT_DRIVER_ID, recordDriverEvent } from "../../../../services/eventsApi";

import { makeFrameCapture, openCamera, startFrameLoop } from "../../../../services/cameraSession";
import { VIETNAMESE_VOICE_DATA_URLS } from "../../../../services/vietnameseVoiceData";
import "./LiveVideoFeed.css";

const CAMERA_SESSION_STORAGE_KEY = "fcaj_camera_active";

function formatTimeUtc7() {
  return new Date().toLocaleTimeString("en-GB", {
    hour12: false,
    timeZone: "Asia/Ho_Chi_Minh",
  });
}

function formatNumber(value, digits = 2) {
  const number = value == null ? NaN : Number(value);

  return Number.isFinite(number)
    ? number.toFixed(digits)
    : "--";
}

export default function LiveVideoFeed({
  feed,
  driverId = DEFAULT_DRIVER_ID,
  onInference,
  onBackendStatus,
  onCameraInfo,
  onAlertOutputChange,
}) {
  const videoRef = useRef(null);
  const cameraRef = useRef(null);
  const audioCtxRef = useRef(null);
  const muteTimeoutRef = useRef(null);
  const buzzerTimeoutRef = useRef(null);
  const lastAlertTimeRef = useRef(0);
  const lastRecordTimeRef = useRef({ DROWSY: 0, YAWN: 0, DISTRACTION: 0, OCCLUDED: 0 });
  const missingFaceSinceRef = useRef(null);

  const [cameraPhase, setCameraPhase] = useState("off");
  const isCameraOn = cameraPhase === "on";
  const isStarting = cameraPhase === "starting";
  const [cameraResolution, setCameraResolution] =
    useState("Camera not started");

  const [cameraFps, setCameraFps] = useState(null);
  const [isBuzzerTesting, setIsBuzzerTesting] = useState(false);
  const [isMuted, setIsMuted] = useState(false);

  const [backendStatus, setBackendStatus] = useState("idle");
  const [currentTime, setCurrentTime] = useState(formatTimeUtc7);

  const [actionMessage, setActionMessage] = useState("");
  const [isError, setIsError] = useState(false);
  const [snapshot, setSnapshot] = useState(null);

  const [inference, setInference] = useState(null);
  const [logging, setLogging] = useState(null);
  const [loggingBusy, setLoggingBusy] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [hardwareAlertBanner, setHardwareAlertBanner] = useState("");
  const [modelErrorBanner, setModelErrorBanner] = useState("");
  const [activeAlertLevel, setActiveAlertLevel] = useState(null);
  const alertClearTimerRef = useRef(null);

  // Sync real-time Local Alert Output state up to EdgeMonitorPage
  useEffect(() => {
    onAlertOutputChange?.({
      isCameraOn,
      isMuted,
      audioBlocked,
      isBuzzerTesting,
      activeAlertLevel,
    });
  }, [isCameraOn, isMuted, audioBlocked, isBuzzerTesting, activeAlertLevel, onAlertOutputChange]);

  // ==========================================
  // CLOCK
  // ==========================================

  useEffect(() => {
    const timer = window.setInterval(() => {
      setCurrentTime(formatTimeUtc7());
    }, 1000);

    return () => window.clearInterval(timer);
  }, []);

  // Automatically unlock Web Audio & HTML5 Audio on first user click/keydown anywhere on the page
  useEffect(() => {
    const unlockOnGesture = () => {
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (AudioCtx) {
          if (!audioCtxRef.current || audioCtxRef.current.state === "closed") {
            audioCtxRef.current = new AudioCtx();
          }
          if (audioCtxRef.current.state === "suspended") {
            audioCtxRef.current.resume().then(() => setAudioBlocked(false)).catch(() => {});
          } else {
            setAudioBlocked(false);
          }
        }
      } catch {
        // Ignore
      }
    };
    window.addEventListener("pointerdown", unlockOnGesture, { passive: true });
    window.addEventListener("keydown", unlockOnGesture, { passive: true });
    return () => {
      window.removeEventListener("pointerdown", unlockOnGesture);
      window.removeEventListener("keydown", unlockOnGesture);
    };
  }, []);

  useEffect(() => {
    return () => {
      cameraRef.current?.abort();
      cameraRef.current = null;

      if (
        audioCtxRef.current &&
        audioCtxRef.current.state !== "closed"
      ) {
        audioCtxRef.current.close().catch(() => {});
      }

      if (muteTimeoutRef.current) {
        window.clearTimeout(muteTimeoutRef.current);
      }

      if (buzzerTimeoutRef.current) {
        window.clearTimeout(buzzerTimeoutRef.current);
      }
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getFeatureSession({ signal: controller.signal })
      .then((session) => { if (!controller.signal.aborted) setLogging(session); })
      .catch(() => {});

    // ERR-06: Verify AI model checkpoints on mount
    getEdgeModelsStatus({ signal: controller.signal })
      .then((status) => {
        if (controller.signal.aborted) return;
        const mnLoaded = status?.models?.mobilenet?.loaded !== false;
        const mpLoaded = status?.models?.mediapipe?.loaded !== false;
        if (!mnLoaded || !mpLoaded) {
          const missing = [
            !mpLoaded ? "MediaPipe Face Landmarker" : null,
            !mnLoaded ? "MobileNetV3 Eye Classifier" : null,
          ]
            .filter(Boolean)
            .join(" & ");
          setModelErrorBanner(
            `ERR-06 Model Checkpoint Error: ${missing} failed to load on backend (/api/v1/models). Please verify model files in models/ directory.`
          );
        } else {
          setModelErrorBanner("");
        }
      })
      .catch(() => {
        // Local backend not running -> Browser MediaPipe WASM will handle inference
      });

    // ERR-09: Auto-restore webcam session after page refresh (F5) if camera was previously active
    if (localStorage.getItem(CAMERA_SESSION_STORAGE_KEY) === "true") {
      setTimeout(() => {
        void startCamera(true);
      }, 300);
    }

    return () => controller.abort();
  }, []);

  const stopCamera = (message = "Camera stopped.", error = false, preserveAutoResume = false) => {
    cameraRef.current?.abort();
    cameraRef.current = null;
    if (!preserveAutoResume) {
      localStorage.removeItem(CAMERA_SESSION_STORAGE_KEY);
    }
    setCameraPhase("off");
    setCameraResolution("Camera not started");
    setCameraFps(null);
    setInference(null);
    setBackendStatus("idle");
    setIsError(error);
    onBackendStatus?.("idle");
    onInference?.(null);
    onCameraInfo?.(null);
    setActionMessage(message);
  };

  const startCamera = async (isAutoResume = false) => {
    if (cameraRef.current || !videoRef.current) return;
    const controller = new AbortController();
    cameraRef.current = controller;
    setCameraPhase("starting");
    setIsError(false);
    setHardwareAlertBanner("");
    setActionMessage(
      isAutoResume
        ? "Auto-restoring webcam session after page refresh..."
        : "Requesting webcam permission..."
    );

    // AL-13: Check if browser autoplay policy is blocking Web Audio API
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        if (!audioCtxRef.current || audioCtxRef.current.state === "closed") {
          audioCtxRef.current = new AudioCtx();
        }
        if (audioCtxRef.current.state === "suspended") {
          await audioCtxRef.current.resume().catch(() => {});
        }
        setAudioBlocked(audioCtxRef.current.state === "suspended");
      }
    } catch {
      // Ignore
    }

    try {
      const info = await openCamera({
        video: videoRef.current,
        mediaDevices: navigator.mediaDevices,
        signal: controller.signal,
        onEnded: () => {
          // AL-12 & ERR-01: Webcam disconnected unexpectedly mid-monitoring
          playAlertSound("FAULT");
          const msg =
            "CRITICAL (ERR-01 / AL-12): Webcam hardware disconnected unexpectedly during active monitoring! Please reconnect your camera.";
          setHardwareAlertBanner(msg);
          stopCamera(msg, true, false);
        },
      });
      if (controller.signal.aborted) return;
      localStorage.setItem(CAMERA_SESSION_STORAGE_KEY, "true");
      setCameraFps(info.fps);
      setCameraResolution(info.width + "x" + info.height + (info.fps ? " @ " + info.fps + " FPS" : ""));
      onCameraInfo?.(info);
      setBackendStatus("connecting");
      onBackendStatus?.("connecting");
      setCameraPhase("on");
      setActionMessage("Webcam active. Connecting to FCAJ Local AI...");
    } catch (error) {
      if (controller.signal.aborted) return;
      // ERR-03: Detailed guidance when camera permission is denied
      const message =
        error.name === "NotAllowedError" || error.name === "PermissionDeniedError"
          ? "ERR-03 Camera Permission Denied: Browser blocked webcam access. Please click the Lock / Site Settings icon on the left of the browser URL address bar, set Camera to 'Allow', and click Start Camera again."
          : error.name === "NotFoundError"
            ? "ERR-01 No Webcam Found: Please plug in a USB webcam or enable your laptop integrated camera."
            : "Cannot start camera: " + error.message;
      setHardwareAlertBanner(message);
      stopCamera(message, true, false);
    }
  };

  const handleToggleCamera = () => {
    if (cameraRef.current) stopCamera();
    else void startCamera();
  };

  useEffect(() => {
    const video = videoRef.current;
    const signal = cameraRef.current?.signal;
    if (!isCameraOn || !video || !signal || signal.aborted) return undefined;
    let reset = false;
    let connected = false;
    const stop = startFrameLoop({
      capture: makeFrameCapture(video, document.createElement("canvas")),
      infer: async (blob, options) => {
        if (!reset) {
          await resetDriverState(options);
          reset = true;
        }
        return inferDriverFrame(blob, options);
      },
      onResult: (result) => {
        setInference(result);

        // AL-10 & ERR-04: Detect if Local Python Backend dropped connection mid-session
        if (result?.backend_disconnected) {
          playAlertSound("FAULT");
          setHardwareAlertBanner(
            result.backend_disconnect_message ||
              "WARNING (ERR-04 / AL-10): Local AI Backend connection lost! Running on Browser Fail-Safe AI."
          );
          setBackendStatus("error");
          onBackendStatus?.("error");
        } else {
          setBackendStatus("connected");
          onBackendStatus?.("connected");
          setIsError(false);
          if (!connected) setActionMessage("Local AI connected.");
          connected = true;
        }

        onInference?.(result);

        // KIEM TRA, PHAT AM THANH CANH BAO VA GHI NHAN SU KIEN THOI GIAN THUC CHO TAI KHOAN CA NHAN
        const driverState = result?.driver_state?.state;
        const features = result?.features || {};
        const temporal = result?.driver_state?.temporal || {};
        const headPose = result?.head_pose || {};
        const closedSeconds = Number(temporal?.both_eyes_closed_s || 0);
        const earLowSeconds = Number(temporal?.both_ear_low_s || 0);
        const yawSeconds = Number(temporal?.yaw_deviation_s || 0);
        const pitchSeconds = Number(temporal?.pitch_deviation_s || 0);
        const yawnSeconds = Number(temporal?.high_mar_duration_s || 0);
        const marVal = Number(features?.mar || 0);
        const earVal = Number(features?.ear || 0);
        const nowMs = Date.now();

        // Kiem tra Camera Occluded / Khong thay khuon mat >= 2.5s
        if (result?.face_detected === false) {
          if (!missingFaceSinceRef.current) {
            missingFaceSinceRef.current = nowMs;
          } else if (nowMs - missingFaceSinceRef.current >= 2500) {
            if (nowMs - lastRecordTimeRef.current.OCCLUDED >= 4500) {
              lastRecordTimeRef.current.OCCLUDED = nowMs;
              recordDriverEvent({
                driverId,
                violationType: "Camera Occluded",
                severity: "Low",
                edgeIntervention: "Watchdog Clarity Check",
                metrics: { ear: 0, mar: 0 },
              });
              setActionMessage(`Recorded Camera Occluded event for ${driverId} at ${formatTimeUtc7()}`);
            }
          }
        } else {
          missingFaceSinceRef.current = null;
        }

        const absYaw = Math.abs(Number(headPose?.yaw_deg || 0));
        const absPitch = Math.abs(Number(headPose?.pitch_deg || 0));
        // When mouth is opening (marVal >= 0.42), lower jaw drop causes pitch_deg to shift; ignore pitch distraction while mouth is open!
        const isMouthOpening = marVal >= 0.42;
        const isHeadTurnedSideways = Boolean(headPose?.pose_valid) && absYaw >= 22.0;
        const isHeadLookingUpDown =
          !isMouthOpening &&
          Boolean(headPose?.pose_valid) &&
          absPitch >= 11.5 &&
          pitchSeconds >= 0.50;
        const isHeadLookingLeftRight =
          Boolean(headPose?.pose_valid) && absYaw >= 19.5 && yawSeconds >= 3.0;

        // Trigger Yawn when mouth is open (MAR >= 0.50 for >= 0.70s) and head is not turned strongly sideways
        const isYawning =
          !isHeadTurnedSideways &&
          marVal >= 0.50 &&
          (driverState === "YAWNING_CANDIDATE" || yawnSeconds >= 0.70);
        // Strictly require eyes to be closed RIGHT NOW (ear < 0.195) so alert stops the instant eyes open!
        const eyesClosedRightNow = earVal > 0 && earVal < 0.195;
        const isEyesClosedDrowsy =
          eyesClosedRightNow &&
          (closedSeconds >= 1.4 || earLowSeconds >= 1.4);

        // If eyes are open and not yawning and head is straight, immediately stop any ongoing drowsy voice alert
        if (!isEyesClosedDrowsy && !isYawning && !isHeadLookingUpDown && !isHeadLookingLeftRight) {
          if (
            voiceAudioRef.current &&
            !voiceAudioRef.current.paused &&
            activeAlertLevel === "DROWSY"
          ) {
            voiceAudioRef.current.pause();
            voiceAudioRef.current.currentTime = 0;
            setActiveAlertLevel(null);
          }
        }

        // 1. BUON NGU (Nham mat HOAC Ngap -> Chung 1 canh bao: "Cảnh báo! Bạn đang buồn ngủ, hãy tỉnh táo ngay!")
        if (isEyesClosedDrowsy || isYawning) {
          if (nowMs - lastAlertTimeRef.current >= 3800) {
            playAlertSound("DROWSY");
            lastAlertTimeRef.current = nowMs;
          }
          if (nowMs - lastRecordTimeRef.current.DROWSY >= 4000) {
            lastRecordTimeRef.current.DROWSY = nowMs;
            recordDriverEvent({
              driverId,
              violationType: isYawning && !isEyesClosedDrowsy ? "Drowsiness (Yawning)" : "Drowsiness",
              severity: "High",
              edgeIntervention: "Voice Alert: Cảnh báo! Bạn đang buồn ngủ, hãy tỉnh táo ngay!",
              metrics: { ear: earVal, mar: marVal },
            });
            setActionMessage(`Voice Alert (Drowsiness): "Cảnh báo! Bạn đang buồn ngủ, hãy tỉnh táo ngay!"`);
          }
        }
        // 2. MAT TAP TRUNG (Chi kich hoat khi KHONG ngap: Trai/phai Yaw >= 19.5 deg giu >= 3.0s HOAC Len/xuong Pitch >= 11.5 deg khi mieng dong)
        // Phat distraction_vi.mp3: "Bạn đang mất tập trung, vui lòng nhìn thẳng phía trước."
        else if (
          !isMouthOpening &&
          (driverState === "DISTRACTION_CANDIDATE" ||
            yawSeconds >= 3.0 ||
            pitchSeconds >= 0.55 ||
            isHeadLookingUpDown ||
            isHeadLookingLeftRight)
        ) {
          if (nowMs - lastAlertTimeRef.current >= 3600) {
            playAlertSound("DISTRACTION");
            lastAlertTimeRef.current = nowMs;
          }
          if (nowMs - lastRecordTimeRef.current.DISTRACTION >= 3800) {
            lastRecordTimeRef.current.DISTRACTION = nowMs;
            recordDriverEvent({
              driverId,
              violationType: "Distraction",
              severity: "Medium",
              edgeIntervention: "Voice Alert: Bạn đang mất tập trung, vui lòng nhìn thẳng phía trước.",
              metrics: {
                ear: earVal,
                mar: marVal,
                pitch: headPose?.pitch_deg,
                yaw: headPose?.yaw_deg,
              },
            });
            setActionMessage(`Voice Alert (Distraction): "Bạn đang mất tập trung, vui lòng nhìn thẳng phía trước."`);
          }
        }
      },
      onError: (error) => {
        // AL-10, ERR-04, ERR-06, ERR-07: Alert UI & Sound on Backend Disconnect, Model Load Error, or Invalid Frame
        if (connected) {
          playAlertSound("FAULT");
        }
        connected = false;
        setInference(null);
        setBackendStatus("error");
        onBackendStatus?.("error");
        onInference?.(null);
        setIsError(true);
        const errMsg = String(error?.message || "Unknown error");
        if (errMsg.toLowerCase().includes("model is not loaded") || errMsg.includes("ERR-06")) {
          setModelErrorBanner(`ERR-06 Model Load Failure: ${errMsg}`);
        } else {
          setHardwareAlertBanner(`ALERT (ERR-04 / ERR-07): ${errMsg}`);
        }
        setActionMessage("AI Backend / Stream Error: " + errMsg);
      },
    });
    signal.addEventListener("abort", stop, { once: true });
    return () => {
      signal.removeEventListener("abort", stop);
      stop();
    };
  }, [isCameraOn, driverId, onInference, onBackendStatus]);

  const handleLogging = async () => {
    setLoggingBusy(true);
    setIsError(false);
    try {
      const status = await getFeatureSession();
      const action = status.active ? "stop" : "start";
      const result = await updateFeatureSession(action);
      setLogging(result.session);
      setActionMessage(result.message);
    } catch (error) {
      setIsError(true);
      setActionMessage("Feature logger error: " + error.message);
    } finally {
      setLoggingBusy(false);
    }
  };

  // ==========================================
  // BROWSER TEST SOUND
  // ==========================================


  // ==========================================
  // BROWSER AUDIO ALERTS (3 LEVELS)
  // ==========================================

  const getAudioContext = () => {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;
    if (!audioCtxRef.current || audioCtxRef.current.state === "closed") {
      audioCtxRef.current = new AudioCtx();
    }
    const ctx = audioCtxRef.current;
    if (ctx.state === "suspended") {
      setAudioBlocked(true);
      ctx.resume()
        .then(() => {
          if (ctx.state === "running") setAudioBlocked(false);
        })
        .catch(() => {
          setAudioBlocked(true);
        });
    } else {
      setAudioBlocked(false);
    }
    return ctx;
  };

  const handleUnlockBrowserAudio = async () => {
    const ctx = getAudioContext();
    if (ctx) {
      try {
        await ctx.resume();
      } catch {
        // Ignore
      }
    }
    setAudioBlocked(false);
    playAlertSound("TEST");
    setActionMessage("Browser Audio Alerts unlocked and active!");
  };

  const voiceAudioRef = useRef(null);

  const playVietnameseVoiceMp3 = (audioFile, fallbackText, { volume = 1.0, urgent = false } = {}) => {
    try {
      if (voiceAudioRef.current) {
        if (!urgent && !voiceAudioRef.current.paused && !voiceAudioRef.current.ended) {
          return true;
        }
        voiceAudioRef.current.pause();
        voiceAudioRef.current.currentTime = 0;
      }
      const srcUrl = VIETNAMESE_VOICE_DATA_URLS[audioFile] || `/audio/${audioFile}`;
      const audio = new Audio(srcUrl);
      audio.volume = volume;
      voiceAudioRef.current = audio;
      audio
        .play()
        .then(() => {
          setAudioBlocked(false);
        })
        .catch((err) => {
          if (err?.name === "NotAllowedError") {
            setAudioBlocked(true);
          }
        });
      return true;
    } catch {
      return false;
    }
  };

  const playAlertSound = (level = "TEST") => {
    setActiveAlertLevel(level);
    if (alertClearTimerRef.current) {
      window.clearTimeout(alertClearTimerRef.current);
    }
    alertClearTimerRef.current = window.setTimeout(() => {
      setActiveAlertLevel(null);
    }, 3200);

    if (isMuted) return;
    const ctx = getAudioContext();
    const now = ctx ? ctx.currentTime : 0;

    if (level === "DROWSY" || level === "YAWN") {
      // 1. BUON NGU (Nham mat HOAC Ngap): Phat 2 nhip coi ngan + Giong nu tieng Viet chuan (drowsy_vi.mp3):
      // "Cảnh báo! Bạn đang buồn ngủ, hãy tỉnh táo ngay!"
      if (ctx) {
        [0, 0.10].forEach((offset) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = "square";
          osc.frequency.setValueAtTime(2400, now + offset);
          gain.gain.setValueAtTime(0.20, now + offset);
          gain.gain.exponentialRampToValueAtTime(0.001, now + offset + 0.07);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(now + offset);
          osc.stop(now + offset + 0.08);
        });
      }
      playVietnameseVoiceMp3(
        "drowsy_vi.mp3",
        "Cảnh báo! Bạn đang buồn ngủ, hãy tỉnh táo ngay!",
        { volume: 1.0, urgent: true }
      );
    } else if (level === "DISTRACTION") {
      // 3. MAT TAP TRUNG (Quay dau / nhin lech - Canh bao): Phat 1 nhip chuong ADAS + Giong nu tieng Viet chuan:
      // "Bạn đang mất tập trung, vui lòng nhìn thẳng phía trước."
      if (ctx) {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "triangle";
        osc.frequency.setValueAtTime(980, now);
        gain.gain.setValueAtTime(0.16, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.14);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.16);
      }
      playVietnameseVoiceMp3(
        "distraction_vi.mp3",
        "Bạn đang mất tập trung, vui lòng nhìn thẳng phía trước.",
        { volume: 1.0, urgent: true }
      );
    } else if (level === "FAULT") {
      // 4. AL-10, AL-12, ERR-01, ERR-04: AM BAO SU CO KET NOI / NGAT WEBCAM
      if (ctx) {
        [
          [480, 0, 0.16],
          [320, 0.18, 0.24],
        ].forEach(([freq, offset, dur]) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = "sawtooth";
          osc.frequency.setValueAtTime(freq, now + offset);
          gain.gain.setValueAtTime(0.20, now + offset);
          gain.gain.exponentialRampToValueAtTime(0.001, now + offset + dur);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(now + offset);
          osc.stop(now + offset + dur + 0.02);
        });
      }
      playVietnameseVoiceMp3(
        "fault_vi.mp3",
        "Cảnh báo sự cố kết nối thiết bị.",
        { volume: 1.0, urgent: true }
      );
    } else {
      // Mac dinh test voice + beep
      if (ctx) {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "triangle";
        osc.frequency.setValueAtTime(1046.5, now);
        gain.gain.setValueAtTime(0.14, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.16);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.18);
      }
      playVietnameseVoiceMp3(
        "test_vi.mp3",
        "Hệ thống cảnh báo giọng nói tiếng Việt đã sẵn sàng.",
        { volume: 1.0, urgent: true }
      );
    }
  };

  const playBuzzerBeep = () => playAlertSound("TEST");


  const handleTestBuzzer = () => {
    setIsError(false);

    if (isMuted) {
      setActionMessage(
        "Browser test sound is muted."
      );

      return;
    }

    playBuzzerBeep();

    setIsBuzzerTesting(true);

    setActionMessage(
      'Voice Test Played: "Hệ thống cảnh báo giọng nói tiếng Việt đã sẵn sàng."'
    );

    if (buzzerTimeoutRef.current) {
      window.clearTimeout(buzzerTimeoutRef.current);
    }

    buzzerTimeoutRef.current = window.setTimeout(
      () => {
        setIsBuzzerTesting(false);
      },
      2500
    );
  };

  const handleToggleMute = () => {
    const nextMuted = !isMuted;

    setIsMuted(nextMuted);
    setIsError(false);

    if (muteTimeoutRef.current) {
      window.clearTimeout(muteTimeoutRef.current);
      muteTimeoutRef.current = null;
    }

    if (nextMuted) {
      setActionMessage(
        "Browser test sound muted for 1 minute."
      );

      muteTimeoutRef.current = window.setTimeout(
        () => {
          setIsMuted(false);
          setActionMessage(
            "Browser test sound automatically unmuted."
          );

          muteTimeoutRef.current = null;
        },
        60000
      );

    } else {
      setActionMessage(
        "Browser test sound unmuted."
      );
    }
  };

  // ==========================================
  // REAL HEAD POSE CALIBRATION
  // ==========================================

  const handleRecalibrate = async () => {
    setIsError(false);

    try {
      setActionMessage(
        "Starting Head Pose calibration..."
      );

      const result = await startHeadPoseCalibration();

      setActionMessage(
        result.message ||
        "Calibration started. Look straight at the camera."
      );

    } catch (error) {
      setIsError(true);

      setActionMessage(
        `Calibration failed: ${error.message}`
      );
    }
  };

  // ==========================================
  // SNAPSHOT
  // ==========================================

  const handleSnapshot = () => {
    setIsError(false);

    const video = videoRef.current;

    if (
      !isCameraOn ||
      !video ||
      video.videoWidth <= 0
    ) {
      setActionMessage(
        "Start the camera before taking a snapshot."
      );

      return;
    }

    const canvas = document.createElement("canvas");

    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;

    const context = canvas.getContext("2d");

    if (!context) return;

    context.drawImage(
      video,
      0,
      0,
      canvas.width,
      canvas.height
    );

    const dataUrl = canvas.toDataURL("image/png");

    setSnapshot({
      url: dataUrl,
      filename: `driver-snapshot-${Date.now()}.png`,
    });

    setActionMessage(
      `Snapshot captured at ${currentTime} UTC+7.`
    );
  };

  // ==========================================
  // DISPLAY HELPERS
  // ==========================================

  const faceStatus = !isCameraOn
    ? "CAMERA OFF"
    : backendStatus === "error"
      ? "API OFFLINE"
      : !inference
        ? "WAITING FOR AI"
        : inference.face_detected
          ? "FACE DETECTED"
          : "NO FACE DETECTED";

  const features = inference?.features || {};
  const pose = inference?.head_pose || {};

  const telemetryLine = inference?.face_detected
    ? `PITCH: ${formatNumber(pose.pitch_deg)}°  YAW: ${formatNumber(pose.yaw_deg)}°`
    : "WAITING FOR FACE LANDMARKS";

  const earLabel = inference?.face_detected
    ? `EAR: ${formatNumber(features.ear, 3)}`
    : "EAR: --";

  return (
    <section className="video-feed-card">

      {/* HEADER */}

      <div className="video-feed-card__header">

        <div className="video-feed-card__title-group">

          <span
            className={`video-feed-card__rec-dot ${
              isCameraOn
                ? "video-feed-card__rec-dot--active"
                : ""
            }`}
          />

          <div>
            <h3 className="video-feed-card__title">
              {feed.title}
            </h3>

            <p className="video-feed-card__subtitle">
              {isCameraOn
                ? "Live Webcam + FCAJ Local AI"
                : feed.subtitle}
            </p>
          </div>

        </div>

        <div className="video-feed-card__badges">

          <code className="video-feed-card__cam-id">
            {feed.cameraId}
          </code>

          <span className="video-feed-card__live-badge">
            {isCameraOn ? "WEBCAM LIVE" : "CAMERA OFF"}
          </span>

        </div>

      </div>

      {/* AL-13 / ERR-01 / ERR-03 / ERR-04 / ERR-06 DIAGNOSTIC BANNERS */}
      {audioBlocked && (
        <div
          role="alert"
          style={{
            margin: "0 16px 12px",
            padding: "10px 14px",
            borderRadius: "8px",
            background: "rgba(245, 158, 11, 0.14)",
            border: "1px solid rgba(245, 158, 11, 0.55)",
            color: "#fcd34d",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "12px",
            fontSize: "13px",
          }}
        >
          <span>
            <strong>AL-13 Browser Audio Blocked:</strong> Browser autoplay policy is blocking safety audio alerts. Click to enable sound.
          </span>
          <button
            type="button"
            onClick={handleUnlockBrowserAudio}
            className="video-action-btn video-action-btn--primary"
            style={{ padding: "5px 12px", fontSize: "12px" }}
          >
            Enable Audio Alerts
          </button>
        </div>
      )}

      {modelErrorBanner && (
        <div
          role="alert"
          style={{
            margin: "0 16px 12px",
            padding: "10px 14px",
            borderRadius: "8px",
            background: "rgba(239, 68, 68, 0.15)",
            border: "1px solid rgba(239, 68, 68, 0.55)",
            color: "#fca5a5",
            fontSize: "13px",
          }}
        >
          <strong>{modelErrorBanner}</strong>
        </div>
      )}

      {hardwareAlertBanner && (
        <div
          role="alert"
          style={{
            margin: "0 16px 12px",
            padding: "10px 14px",
            borderRadius: "8px",
            background: "rgba(239, 68, 68, 0.15)",
            border: "1px solid rgba(239, 68, 68, 0.55)",
            color: "#fca5a5",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "12px",
            fontSize: "13px",
          }}
        >
          <span>{hardwareAlertBanner}</span>
          <button
            type="button"
            onClick={() => setHardwareAlertBanner("")}
            className="video-action-btn"
            style={{ padding: "4px 10px", fontSize: "12px" }}
          >
            Dismiss
          </button>
        </div>
      )}

      {/* VIDEO VIEWPORT */}

      <div className="video-viewport">

        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          className={`video-viewport__stream ${
            isCameraOn
              ? "video-viewport__stream--visible"
              : ""
          }`}
        />

        {!isCameraOn && (
          <svg
            className="video-viewport__scene"
            viewBox="0 0 640 360"
            preserveAspectRatio="xMidYMid slice"
            aria-hidden="true"
          >
            <defs>
              <radialGradient
                id="irGlow"
                cx="50%"
                cy="52%"
                r="55%"
              >
                <stop
                  offset="0%"
                  stopColor="#17283f"
                  stopOpacity="0.85"
                />

                <stop
                  offset="100%"
                  stopColor="#070c14"
                  stopOpacity="1"
                />
              </radialGradient>
            </defs>

            <rect
              width="640"
              height="360"
              fill="url(#irGlow)"
            />

            <line
              x1="0"
              y1="20"
              x2="170"
              y2="360"
              stroke="#162235"
              strokeWidth="1.5"
            />

            <line
              x1="640"
              y1="20"
              x2="470"
              y2="360"
              stroke="#162235"
              strokeWidth="1.5"
            />

            <line
              x1="0"
              y1="255"
              x2="640"
              y2="255"
              stroke="#121d2d"
              strokeWidth="1"
            />

            <path
              d="M205 360 L248 250 Q320 225 392 250 L435 360 Z"
              fill="#111d30"
            />

            <ellipse
              cx="320"
              cy="182"
              rx="44"
              ry="52"
              fill="#16253b"
            />

            <ellipse
              cx="299"
              cy="176"
              rx="8"
              ry="4"
              fill="none"
              stroke="#7dd3fc"
              strokeWidth="1.4"
            />

            <circle
              cx="299"
              cy="176"
              r="2"
              fill="#38bdf8"
            />

            <ellipse
              cx="341"
              cy="176"
              rx="8"
              ry="4"
              fill="none"
              stroke="#7dd3fc"
              strokeWidth="1.4"
            />

            <circle
              cx="341"
              cy="176"
              r="2"
              fill="#38bdf8"
            />

            <path
              d="M306 205 Q320 212 334 205"
              fill="none"
              stroke="#475569"
              strokeWidth="1.5"
            />
          </svg>
        )}

        {/* TOP LEFT HUD */}

        <div className="video-viewport__hud-left">

          <div>
            RES: <span>{cameraResolution}</span>
          </div>

          <div>
            DEVICE:{" "}
            <span className="hud-cyan">
              {feed.device}
            </span>
          </div>

          <div>
            CAMERA FPS:{" "}
            <span className="hud-cyan">
              {cameraFps ?? "--"}
            </span>
          </div>

          <div>
            LOCAL API:{" "}
            <span className="hud-emerald">
              {backendStatus.toUpperCase()}
            </span>
          </div>

        </div>

        {/* TOP RIGHT HUD */}

        <div className="video-viewport__hud-right">

          <div className="video-viewport__driver-badge">
            <span className="video-viewport__driver-dot" />

            <span>{faceStatus}</span>
          </div>

          <div className="video-viewport__time">
            TIME: {currentTime} UTC+7
          </div>

        </div>

        {/* BOTTOM HUD */}

        <div className="video-viewport__hud-bottom">

          <span className="video-viewport__telemetry">
            {telemetryLine}
          </span>

          <span className="video-viewport__ear">
            {earLabel}
          </span>

          <span className="video-viewport__failsafe">
            <span className="video-viewport__failsafe-dot" />

            <span>
              {isMuted
                ? "AUDIO OUTPUT MUTED"
                : audioBlocked
                  ? "AUDIO BLOCKED (CLICK TO ENABLE)"
                  : activeAlertLevel
                    ? `ALERT SOUND: ${activeAlertLevel}`
                    : "WEB AUDIO OUTPUT ACTIVE"}
            </span>
          </span>

        </div>

      </div>

      {/* ACTION BUTTONS */}

      <div className="video-feed-card__actions">

        <button
          type="button"
          onClick={handleToggleCamera}
          className={`video-action-btn ${
            isCameraOn
              ? "video-action-btn--danger"
              : "video-action-btn--emerald"
          }`}
        >
          {isCameraOn
            ? <VideoOffIcon size={15} />
            : <VideoIcon size={15} />}

          <span>
            {isCameraOn
              ? "Stop Camera"
              : isStarting ? "Cancel camera request" : "Start Camera"}
          </span>
        </button>

        <button
          type="button"
          onClick={handleTestBuzzer}
          className={`video-action-btn video-action-btn--primary ${
            isBuzzerTesting
              ? "video-action-btn--pulsing"
              : ""
          }`}
        >
          <VolumeIcon size={15} />

          <span>
            {isBuzzerTesting
              ? "Speaking..."
              : "Test Voice Alert"}
          </span>
        </button>

        <button
          type="button"
          onClick={handleToggleMute}
          className={`video-action-btn ${
            isMuted
              ? "video-action-btn--active-mute"
              : ""
          }`}
        >
          <VolumeOffIcon size={15} />

          <span>
            {isMuted
              ? "Unmute Sound"
              : "Mute Sound (1m)"}
          </span>
        </button>

        <button
          type="button"
          onClick={handleLogging}
          disabled={loggingBusy}
          className="video-action-btn"
        >
          {logging?.active ? "Stop CSV logging" : "Start CSV logging"}
        </button>

        <button
          type="button"
          onClick={handleRecalibrate}
          disabled={!isCameraOn || backendStatus !== "connected"}
          className="video-action-btn"
        >
          <RefreshIcon size={15} />

          <span>Recalibrate Head Pose</span>
        </button>

        <button
          type="button"
          onClick={handleSnapshot}
          className="video-action-btn"
        >
          <CameraIcon size={15} />

          <span>Snapshot Frame</span>
        </button>

      </div>

      {/* FEEDBACK */}

      {actionMessage && (
        <p
          className={`video-feed-card__feedback ${
            isError
              ? "video-feed-card__feedback--error"
              : ""
          }`}
          role="status"
        >
          {actionMessage}
        </p>
      )}

      {/* SNAPSHOT */}

      {snapshot && (
        <div className="video-snapshot-preview">

          <img
            src={snapshot.url}
            alt="Captured driver frame"
            className="video-snapshot-preview__img"
          />

          <div className="video-snapshot-preview__meta">

            <span>Camera snapshot</span>

            <div className="video-snapshot-preview__links">

              <a
                href={snapshot.url}
                download={snapshot.filename}
                className="video-snapshot-preview__download"
              >
                Download PNG
              </a>

              <button
                type="button"
                onClick={() => setSnapshot(null)}
                className="video-snapshot-preview__close"
              >
                Close
              </button>

            </div>

          </div>

        </div>
      )}

    </section>
  );
}
