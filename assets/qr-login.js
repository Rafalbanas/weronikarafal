'use strict';

(() => {
  const panel = document.querySelector('[data-qr-login]');
  if (!panel || typeof window.jsQR !== 'function') return;

  const form = document.getElementById('guest-login-form');
  const field = document.getElementById('code');
  const video = document.getElementById('qr-camera');
  const fileInput = document.getElementById('qr-file');
  const status = panel.querySelector('[data-qr-status]');
  const start = panel.querySelector('[data-qr-start]');
  const stop = panel.querySelector('[data-qr-stop]');
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d', {willReadFrequently: true});
  if (!context) return;

  const canUseCamera = typeof navigator.mediaDevices?.getUserMedia === 'function';
  let stream;
  let frame;
  let timeout;
  let operation = 0;
  const stopTracks = (media) => media?.getTracks().forEach((track) => track.stop());
  const reset = () => {
    operation++;
    cancelAnimationFrame(frame);
    clearTimeout(timeout);
    stopTracks(stream);
    stream = undefined;
    video.pause();
    video.srcObject = null;
    video.hidden = stop.hidden = true;
    start.hidden = !canUseCamera;
    status.textContent = '';
    canvas.width = canvas.height = 1;
  };

  const decode = (image, width, height, maxEdge) => {
    const scale = Math.min(1, maxEdge / Math.max(width, height));
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const {data} = context.getImageData(0, 0, canvas.width, canvas.height);
    return window.jsQR(data, canvas.width, canvas.height)?.data;
  };

  const applyCode = (code) => {
    // Accept only the current and legacy invitation formats, never URLs or other QR data.
    const compact = /^[a-f0-9]{32}(?:[a-f0-9]{16})?$/i;
    const grouped = /^[a-f0-9]{4}(?:-[a-f0-9]{4}){7}(?:(?:-[a-f0-9]{4}){4})?$/i;
    if (typeof code !== 'string' || /\s/.test(code) || !(compact.test(code) || grouped.test(code))) {
      status.textContent = panel.dataset.invalid;
      return;
    }
    field.value = code;
    status.textContent = panel.dataset.scanned;
    // Use the ordinary login form; nothing is sent until the guest chooses to sign in.
    form.querySelector('button[type="submit"]').focus();
  };

  start.addEventListener('click', async () => {
    reset();
    const attempt = operation;
    stop.hidden = false;
    stop.focus();
    start.hidden = true;
    status.textContent = panel.dataset.cameraReady;
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        audio: false, video: {facingMode: {ideal: 'environment'}, width: {ideal: 640}, height: {ideal: 480}},
      });
      if (attempt !== operation) {
        stopTracks(media);
        return;
      }
      stream = media;
      video.srcObject = media;
      video.hidden = false;
      // No indefinite camera use, even if video playback stalls.
      timeout = setTimeout(() => {
        reset();
        status.textContent = panel.dataset.cameraTimeout;
        start.focus();
      }, 60_000);
      await video.play();
      if (attempt !== operation) return;
      let nextScan = 0;
      const scan = (now) => {
        if (now >= nextScan && video.readyState >= 2 && video.videoWidth && video.videoHeight) {
          nextScan = now + 180;
          let code;
          try {
            code = decode(video, video.videoWidth, video.videoHeight, 720);
          } catch {
            reset();
            status.textContent = panel.dataset.cameraError;
            start.focus();
            return;
          }
          if (code !== undefined) {
            reset();
            start.focus();
            applyCode(code);
            return;
          }
        }
        frame = requestAnimationFrame(scan);
      };
      frame = requestAnimationFrame(scan);
    } catch {
      if (attempt !== operation) return;
      reset();
      status.textContent = panel.dataset.cameraError;
      start.focus();
    }
  });
  stop.addEventListener('click', () => {
    reset();
    start.focus();
  });

  fileInput.addEventListener('change', async () => {
    const file = fileInput.files[0];
    fileInput.value = '';
    if (!file) return;
    reset();
    const attempt = operation;
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 12_000_000) {
      status.textContent = panel.dataset.fileError;
      return;
    }
    const objectUrl = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = objectUrl;
      await image.decode();
      if (attempt !== operation) return;
      const code = decode(image, image.naturalWidth, image.naturalHeight, 1280);
      if (code === undefined) status.textContent = panel.dataset.fileError;
      else applyCode(code);
    } catch {
      if (attempt === operation) status.textContent = panel.dataset.fileError;
    } finally {
      URL.revokeObjectURL(objectUrl);
      canvas.width = canvas.height = 1;
    }
  });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden && !stop.hidden) reset();
  });
  window.addEventListener('pagehide', reset);
  form.addEventListener('submit', reset);
  start.hidden = !canUseCamera;
  panel.hidden = false;
})();
