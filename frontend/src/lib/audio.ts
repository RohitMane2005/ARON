/**
 * Audio playback utilities for ARON voice responses.
 */

let currentAudio: HTMLAudioElement | null = null;

/**
 * Play base64-encoded audio (MP3/WAV) through the browser.
 */
export function playAudioBase64(b64Data: string, format = 'mp3'): Promise<void> {
  return new Promise((resolve) => {
    try {
      if (currentAudio) {
        currentAudio.pause();
        currentAudio.currentTime = 0;
      }

      const binary = atob(b64Data);
      const bytes = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
      }

      const blob = new Blob([bytes], { type: `audio/${format}` });
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      currentAudio = audio;

      audio.onended = () => {
        URL.revokeObjectURL(url);
        currentAudio = null;
        resolve();
      };

      audio.onerror = (e) => {
        console.warn('[Audio] Playback error:', e);
        URL.revokeObjectURL(url);
        currentAudio = null;
        resolve();
      };

      audio.play().catch((err) => {
        console.warn('[Audio] Autoplay error (user interaction may be required):', err);
        resolve();
      });
    } catch (e) {
      console.error('[Audio] Base64 audio decoding error:', e);
      resolve();
    }
  });
}

/**
 * Stop any currently playing speech audio.
 */
export function stopAudio(): void {
  if (currentAudio) {
    currentAudio.pause();
    currentAudio.currentTime = 0;
    currentAudio = null;
  }
}
