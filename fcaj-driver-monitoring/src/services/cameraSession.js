export async function openCamera({ video, mediaDevices, signal, onEnded }) {
  if (!mediaDevices?.getUserMedia) {
    throw new Error("Camera access requires a supported browser and a secure origin.");
  }
  const stream = await mediaDevices.getUserMedia({
    video: {
      facingMode: "user",
      width: { ideal: 640 },
      height: { ideal: 480 },
      frameRate: { ideal: 30 },
    },
    audio: false,
  });
  const tracks = stream.getTracks();
  const [cameraTrack] = stream.getVideoTracks();
  let disposed = false;
  function stop() {
    if (disposed) return;
    disposed = true;
    cameraTrack?.removeEventListener("ended", onEnded);
    signal.removeEventListener("abort", stop);
    for (const track of tracks) track.stop();
    if (video.srcObject === stream) video.srcObject = null;
  }
  try {
    signal.throwIfAborted();
    if (!cameraTrack) throw new Error("No video track is available.");
    signal.addEventListener("abort", stop, { once: true });
    cameraTrack.addEventListener("ended", onEnded, { once: true });
    video.setAttribute("playsinline", "true");
    video.setAttribute("webkit-playsinline", "true");
    video.muted = true;
    video.srcObject = stream;
    await video.play();
    // Wait up to 1.5s on iOS Safari for videoWidth/videoHeight to populate
    let waited = 0;
    while ((!video.videoWidth || !video.videoHeight) && waited < 1500) {
      await new Promise((r) => setTimeout(r, 50));
      waited += 50;
    }
    signal.throwIfAborted();
    const settings = cameraTrack.getSettings ? cameraTrack.getSettings() : {};
    return {
      width: video.videoWidth || settings.width || 640,
      height: video.videoHeight || settings.height || 480,
      fps: settings.frameRate ? Math.round(settings.frameRate) : 30,
    };
  } catch (error) {
    stop();
    throw error;
  }
}

export function startFrameLoop({
  capture, infer, onResult, onError, interval = 200, retry = 1500, timeout = 12000,
}) {
  const lifecycle = new AbortController();
  let timer;
  async function next() {
    let delay = interval;
    try {
      const image = await capture();
      if (!image || lifecycle.signal.aborted) return;
      const signal = AbortSignal.any([lifecycle.signal, AbortSignal.timeout(timeout)]);
      const result = await infer(image, { signal });
      if (!lifecycle.signal.aborted) onResult(result);
    } catch (error) {
      if (!lifecycle.signal.aborted) {
        delay = retry;
        onError(error);
      }
    } finally {
      if (!lifecycle.signal.aborted) timer = setTimeout(next, delay);
    }
  }
  void next();
  return () => {
    lifecycle.abort();
    clearTimeout(timer);
  };
}

export function makeFrameCapture(video, canvas) {
  const context = canvas.getContext("2d");
  return async () => {
    if (video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
      return null;
    }
    if (!context) throw new Error("Cannot create camera canvas.");
    const scale = Math.min(1, 640 / video.videoWidth);
    const width = Math.max(1, Math.round(video.videoWidth * scale));
    const height = Math.max(1, Math.round(video.videoHeight * scale));
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    context.drawImage(video, 0, 0, width, height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82));
    if (!blob) throw new Error("Could not encode camera frame.");
    return blob;
  };
}
