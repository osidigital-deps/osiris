/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ITranscriptSegment } from "./types";

export type TAudioSourceMode = "mic_and_tab" | "mic_only";

interface BrowserSpeechRecognitionEvent {
  resultIndex: number;
  results: {
    length: number;
    [index: number]: {
      isFinal: boolean;
      [altIndex: number]: { transcript: string };
    };
  };
}

interface BrowserSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: BrowserSpeechRecognitionEvent) => void) | null;
  onend: (() => void) | null;
  addEventListener: (type: string, listener: (event: Event) => void) => void;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => BrowserSpeechRecognition;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return win.SpeechRecognition || win.webkitSpeechRecognition || null;
}

export function isLiveSpeechSupported(): boolean {
  return getSpeechRecognitionCtor() !== null;
}

export interface IRecorderCallbacks {
  onLiveTranscriptChange?: (committedText: string, interimText: string, segments: ITranscriptSegment[]) => void;
  onAudioChunkReady?: (blob: Blob, offsetSeconds: number) => void;
  onLevelChange?: (level: number) => void;
  onElapsedChange?: (seconds: number) => void;
}

export interface IStopRecordingResult {
  finalAudioBlob: Blob | null;
  liveTranscript: string;
  liveSegments: ITranscriptSegment[];
  durationSeconds: number;
}

/**
 * Captures meeting audio (microphone only OR mixed microphone + Teams/Meet/Zoom browser tab audio),
 * streams real-time audio levels for waveform rendering, emits compact Opus chunks for Whisper
 * transcription, and runs free built-in browser live speech captioning simultaneously.
 */
export class MeetingAudioRecorder {
  private callbacks: IRecorderCallbacks;
  private streams: MediaStream[] = [];
  private audioContext: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private mediaRecorder: MediaRecorder | null = null;
  private speech: BrowserSpeechRecognition | null = null;

  private active = false;
  private paused = false;
  private startTimeMs = 0;
  private elapsedSeconds = 0;
  private timerId: number | null = null;
  private levelFrameId: number | null = null;
  private chunkIntervalId: number | null = null;

  private pendingBlobs: Blob[] = [];
  private mimeType = "audio/webm";
  private segments: ITranscriptSegment[] = [];
  private interimText = "";
  private chunkOffsetSeconds = 0;

  constructor(callbacks: IRecorderCallbacks) {
    this.callbacks = callbacks;
  }

  async start(mode: TAudioSourceMode): Promise<{ tabAudioCaptured: boolean; liveSpeechActive: boolean }> {
    if (typeof navigator === "undefined" || !navigator.mediaDevices) {
      throw new Error("Audio recording is not supported in this browser.");
    }

    const micStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    this.streams.push(micStream);

    let tabAudioCaptured = false;
    let combinedStream: MediaStream = micStream;

    const AudioCtx =
      window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    this.audioContext = new AudioCtx();
    const destination = this.audioContext.createMediaStreamDestination();
    const analyser = this.audioContext.createAnalyser();
    analyser.fftSize = 256;
    this.analyser = analyser;

    const micSource = this.audioContext.createMediaStreamSource(micStream);
    micSource.connect(destination);
    micSource.connect(analyser);

    if (mode === "mic_and_tab" && typeof navigator.mediaDevices.getDisplayMedia === "function") {
      try {
        const displayStream = await navigator.mediaDevices.getDisplayMedia({
          video: true,
          audio: true,
        });
        // Stop video immediately; we only need the meeting tab's audio tracks
        for (const vTrack of displayStream.getVideoTracks()) {
          vTrack.stop();
        }
        const audioTracks = displayStream.getAudioTracks();
        if (audioTracks.length > 0) {
          tabAudioCaptured = true;
          const tabAudioStream = new MediaStream(audioTracks);
          this.streams.push(tabAudioStream);
          const tabSource = this.audioContext.createMediaStreamSource(tabAudioStream);
          tabSource.connect(destination);
          tabSource.connect(analyser);
        }
      } catch {
        // User cancelled tab picker or browser denied tab audio; continue cleanly with microphone
        tabAudioCaptured = false;
      }
    }

    combinedStream = destination.stream;
    this.active = true;
    this.paused = false;
    this.startTimeMs = Date.now();
    this.elapsedSeconds = 0;
    this.chunkOffsetSeconds = 0;
    this.segments = [];
    this.interimText = "";
    this.pendingBlobs = [];

    // Pick compact speech Opus mime type when supported
    if (typeof MediaRecorder !== "undefined") {
      const preferred = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
      this.mimeType = preferred.find((m) => MediaRecorder.isTypeSupported(m)) || "";
      this.startMediaRecorder(combinedStream);

      // Flush compact chunks every 90 seconds so long meetings stay well under upload limits
      this.chunkIntervalId = window.setInterval(() => {
        if (!this.active || this.paused) return;
        this.rotateChunk(combinedStream);
      }, 90_000);
    }

    const liveSpeechActive = this.startLiveSpeech();
    this.startTimers();

    return { tabAudioCaptured, liveSpeechActive };
  }

  private startMediaRecorder(stream: MediaStream) {
    const options: MediaRecorderOptions = { audioBitsPerSecond: 24_000 };
    if (this.mimeType) options.mimeType = this.mimeType;
    const rec = new MediaRecorder(stream, options);
    this.pendingBlobs = [];
    rec.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) {
        this.pendingBlobs.push(ev.data);
      }
    };
    rec.start(1000);
    this.mediaRecorder = rec;
  }

  private rotateChunk(stream: MediaStream) {
    const current = this.mediaRecorder;
    if (!current || current.state !== "recording") return;
    const offset = this.chunkOffsetSeconds;
    const nextOffset = this.elapsedSeconds;
    current.onstop = () => {
      const blob = new Blob(this.pendingBlobs, { type: this.mimeType || "audio/webm" });
      this.pendingBlobs = [];
      if (blob.size > 2048) {
        this.callbacks.onAudioChunkReady?.(blob, offset);
      }
      if (this.active) {
        this.chunkOffsetSeconds = nextOffset;
        this.startMediaRecorder(stream);
      }
    };
    current.stop();
  }

  private startLiveSpeech(): boolean {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) return false;
    try {
      const recognition = new Ctor();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = navigator.language || "en-US";

      recognition.onresult = (event) => {
        let interim = "";
        let addedFinal = false;
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const res = event.results[i];
          const text = (res[0]?.transcript || "").trim();
          if (!text) continue;
          if (res.isFinal) {
            const nowSec = Math.max(0, Math.round((Date.now() - this.startTimeMs) / 1000));
            this.segments.push({ start: Math.max(0, nowSec - 3), end: nowSec, text });
            addedFinal = true;
          } else {
            interim += `${text} `;
          }
        }
        this.interimText = interim.trim();
        if (addedFinal || this.interimText) {
          this.callbacks.onLiveTranscriptChange?.(this.getCommittedTranscript(), this.interimText, [...this.segments]);
        }
      };

      recognition.addEventListener("error", () => {
        // Ignore transient no-speech errors; onend handles restart while active
      });

      recognition.onend = () => {
        if (this.active && !this.paused) {
          window.setTimeout(() => {
            if (this.active && !this.paused) {
              try {
                recognition.start();
              } catch {
                // Already started
              }
            }
          }, 250);
        }
      };

      recognition.start();
      this.speech = recognition;
      return true;
    } catch {
      return false;
    }
  }

  private startTimers() {
    this.timerId = window.setInterval(() => {
      if (!this.active || this.paused) return;
      this.elapsedSeconds += 1;
      this.callbacks.onElapsedChange?.(this.elapsedSeconds);
    }, 1000);

    const dataArray = new Uint8Array(this.analyser ? this.analyser.frequencyBinCount : 32);
    const pollLevel = () => {
      if (!this.active) return;
      if (this.analyser && !this.paused) {
        this.analyser.getByteTimeDomainData(dataArray);
        let sum = 0;
        for (let i = 0; i < dataArray.length; i++) {
          const v = (dataArray[i] - 128) / 128;
          sum += v * v;
        }
        const rms = Math.sqrt(sum / dataArray.length);
        this.callbacks.onLevelChange?.(Math.min(1, rms * 3.8));
      } else {
        this.callbacks.onLevelChange?.(0);
      }
      this.levelFrameId = window.requestAnimationFrame(pollLevel);
    };
    this.levelFrameId = window.requestAnimationFrame(pollLevel);
  }

  getCommittedTranscript(): string {
    return this.segments
      .map((s) => s.text)
      .join(" ")
      .trim();
  }

  pause() {
    if (!this.active || this.paused) return;
    this.paused = true;
    if (this.mediaRecorder && this.mediaRecorder.state === "recording") {
      this.mediaRecorder.pause();
    }
    try {
      this.speech?.stop();
    } catch {
      // ignore
    }
  }

  resume() {
    if (!this.active || !this.paused) return;
    this.paused = false;
    if (this.mediaRecorder && this.mediaRecorder.state === "paused") {
      this.mediaRecorder.resume();
    }
    try {
      this.speech?.start();
    } catch {
      // ignore
    }
  }

  async stop(): Promise<IStopRecordingResult> {
    this.active = false;
    this.paused = false;

    if (this.timerId) window.clearInterval(this.timerId);
    if (this.chunkIntervalId) window.clearInterval(this.chunkIntervalId);
    if (this.levelFrameId) window.cancelAnimationFrame(this.levelFrameId);
    this.timerId = null;
    this.chunkIntervalId = null;
    this.levelFrameId = null;

    try {
      this.speech?.stop();
    } catch {
      // ignore
    }
    this.speech = null;

    const finalAudioBlob = await new Promise<Blob | null>((resolve) => {
      const rec = this.mediaRecorder;
      if (!rec || rec.state === "inactive") {
        resolve(
          this.pendingBlobs.length > 0 ? new Blob(this.pendingBlobs, { type: this.mimeType || "audio/webm" }) : null
        );
        return;
      }
      rec.onstop = () => {
        const blob =
          this.pendingBlobs.length > 0 ? new Blob(this.pendingBlobs, { type: this.mimeType || "audio/webm" }) : null;
        this.pendingBlobs = [];
        resolve(blob);
      };
      try {
        rec.stop();
      } catch {
        resolve(null);
      }
    });
    this.mediaRecorder = null;

    for (const stream of this.streams) {
      for (const track of stream.getTracks()) {
        track.stop();
      }
    }
    this.streams = [];

    if (this.audioContext) {
      try {
        await this.audioContext.close();
      } catch {
        // ignore
      }
      this.audioContext = null;
      this.analyser = null;
    }

    const fullText = [this.getCommittedTranscript(), this.interimText].filter(Boolean).join(" ").trim();
    return {
      finalAudioBlob,
      liveTranscript: fullText,
      liveSegments: [...this.segments],
      durationSeconds: this.elapsedSeconds,
    };
  }
}
