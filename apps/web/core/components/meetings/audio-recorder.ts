/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ITranscriptSegment } from "./types";
import {
  browserWhisper,
  DEFAULT_WHISPER_MODEL,
  downsampleChunksTo16k,
  type IWhisperProgress,
  type TWhisperModelId,
} from "./whisper-client";

export type TAudioSourceMode = "room_mic" | "headphones_tab";

export interface IAudioInputDevice {
  deviceId: string;
  label: string;
}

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

export async function listAudioInputDevices(): Promise<IAudioInputDevice[]> {
  if (typeof navigator === "undefined" || !navigator.mediaDevices?.enumerateDevices) return [];
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices
      .filter((d) => d.kind === "audioinput")
      .map((d, idx) => ({
        deviceId: d.deviceId,
        label: d.label || (idx === 0 ? "Default Microphone" : `Audio Input ${idx + 1}`),
      }));
  } catch {
    return [];
  }
}

export interface IRecorderCallbacks {
  onAudioLevel?: (level: number) => void;
  onServerChunkReady?: (blob: Blob, offsetSeconds: number) => void;
  onLiveTranscriptChange?: (
    committed: string,
    interim: string,
    segments: ITranscriptSegment[],
    provider: string
  ) => void;
  onWhisperProgress?: (progress: IWhisperProgress) => void;
  onWarning?: (msg: string) => void;
}

export interface IStartRecorderOptions {
  mode: TAudioSourceMode;
  deviceId?: string;
  useServerWhisper?: boolean;
  useLocalWhisper?: boolean;
  whisperModelId?: TWhisperModelId;
  serverChunkIntervalMs?: number;
  localWhisperIntervalMs?: number;
}

export interface IRecorderStopResult {
  durationSeconds: number;
  transcript: string;
  segments: ITranscriptSegment[];
  transcriptionProvider: string;
  finalAudioBlob: Blob | null;
}

export class MeetingAudioRecorder {
  private callbacks: IRecorderCallbacks;
  private micStream: MediaStream | null = null;
  private displayStream: MediaStream | null = null;
  private audioCtx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private processor: ScriptProcessorNode | null = null;
  private silentGain: GainNode | null = null;
  private recorder: MediaRecorder | null = null;
  private speech: BrowserSpeechRecognition | null = null;
  private levelRaf: number | null = null;
  private serverChunkTimer: number | null = null;
  private localWhisperTimer: number | null = null;
  private unsubWhisperProgress: (() => void) | null = null;

  private active = false;
  private paused = false;
  private useServerWhisper = false;
  private useLocalWhisper = true;
  private whisperModelId: TWhisperModelId = DEFAULT_WHISPER_MODEL;

  private startTimeMs = 0;
  private accumulatedMs = 0;
  private serverChunkStartMs = 0;
  private serverChunkBlobs: Blob[] = [];
  private finalBlobs: Blob[] = [];
  private mimeType = "audio/webm";

  // Raw PCM buffers for free in-browser Whisper transcription
  private inputSampleRate = 48000;
  private pendingPcmChunks: Float32Array[] = [];
  private pendingWindowStartSec = 0;
  private shortClipPcm16k: Float32Array[] = [];
  private shortClipSampleCount = 0;
  private readonly MAX_SHORT_CLIP_SAMPLES = 16000 * 75; // Keep full continuous buffer up to 75s for 1-shot accuracy

  // Whisper transcript (authoritative) vs browser SpeechRecognition (instant interim preview)
  private whisperSegments: ITranscriptSegment[] = [];
  private whisperPendingJobs: Promise<unknown>[] = [];
  private speechSegments: ITranscriptSegment[] = [];
  private speechInterim = "";

  constructor(callbacks: IRecorderCallbacks) {
    this.callbacks = callbacks;
  }

  async start(options: IStartRecorderOptions): Promise<{ hasTabAudio: boolean; hasLiveSpeech: boolean }> {
    if (this.active) return { hasTabAudio: Boolean(this.displayStream), hasLiveSpeech: Boolean(this.speech) };

    this.useServerWhisper = Boolean(options.useServerWhisper);
    this.useLocalWhisper = options.useLocalWhisper !== false && !this.useServerWhisper;
    this.whisperModelId = options.whisperModelId || DEFAULT_WHISPER_MODEL;

    // 1. Capture microphone.
    // CRITICAL: In room_mic mode (default), turn OFF echoCancellation & noiseSuppression so Chrome
    // captures BOTH your voice AND everything coming out of your laptop/external speakers cleanly!
    const isRoomMode = options.mode === "room_mic";
    const audioConstraints: MediaTrackConstraints = {
      echoCancellation: !isRoomMode,
      noiseSuppression: !isRoomMode,
      autoGainControl: true,
      channelCount: 1,
      ...(options.deviceId && options.deviceId !== "default" ? { deviceId: { exact: options.deviceId } } : {}),
    };

    try {
      this.micStream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints });
    } catch (err) {
      // Fallback if exact deviceId failed (e.g. unplugged device)
      if (options.deviceId && options.deviceId !== "default") {
        this.micStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: !isRoomMode,
            noiseSuppression: !isRoomMode,
            autoGainControl: true,
          },
        });
      } else {
        throw err;
      }
    }

    // 2. Optional Headphones Mode: capture browser tab / system audio via getDisplayMedia
    let hasTabAudio = false;
    if (options.mode === "headphones_tab" && navigator.mediaDevices.getDisplayMedia) {
      try {
        const display = await navigator.mediaDevices.getDisplayMedia({
          video: { width: 1, height: 1, frameRate: 1 },
          audio: {
            echoCancellation: false,
            noiseSuppression: false,
            autoGainControl: false,
          } as MediaTrackConstraints,
        });
        // Stop video immediately; we only want the audio track
        for (const track of display.getVideoTracks()) track.stop();
        if (display.getAudioTracks().length > 0) {
          this.displayStream = display;
          hasTabAudio = true;
        } else {
          this.callbacks.onWarning?.(
            "No tab/system audio track was shared (make sure 'Share audio' is checked). Recording microphone only."
          );
        }
      } catch {
        this.callbacks.onWarning?.("Tab audio picker cancelled; recording from microphone.");
      }
    }

    // 3. Mix audio sources into a single Web Audio graph for live waveform + raw PCM Whisper + MediaRecorder
    const AudioCtx =
      window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    this.audioCtx = new AudioCtx();
    this.inputSampleRate = this.audioCtx.sampleRate || 48000;
    const destination = this.audioCtx.createMediaStreamDestination();
    const mixerGain = this.audioCtx.createGain();
    mixerGain.gain.value = 1.0;

    if (this.micStream && this.micStream.getAudioTracks().length > 0) {
      const micSource = this.audioCtx.createMediaStreamSource(this.micStream);
      micSource.connect(mixerGain);
    }
    if (this.displayStream && this.displayStream.getAudioTracks().length > 0) {
      const tabSource = this.audioCtx.createMediaStreamSource(this.displayStream);
      tabSource.connect(mixerGain);
    }

    this.analyser = this.audioCtx.createAnalyser();
    this.analyser.fftSize = 256;
    mixerGain.connect(this.analyser);
    mixerGain.connect(destination);

    // Tap raw Float32 PCM samples continuously for free in-browser Whisper (zero WebM header issues!)
    const processor = this.audioCtx.createScriptProcessor(4096, 1, 1);
    const silentGain = this.audioCtx.createGain();
    silentGain.gain.value = 0; // Mute monitor output so speakers never feed back
    mixerGain.connect(processor);
    processor.connect(silentGain);
    silentGain.connect(this.audioCtx.destination);

    processor.addEventListener("audioprocess", (e: AudioProcessingEvent) => {
      if (!this.active || this.paused) return;
      const input = e.inputBuffer.getChannelData(0);
      const copy = new Float32Array(input.length);
      copy.set(input);
      this.pendingPcmChunks.push(copy);

      if (this.shortClipSampleCount < this.MAX_SHORT_CLIP_SAMPLES) {
        const down = downsampleChunksTo16k([copy], this.inputSampleRate);
        this.shortClipPcm16k.push(down);
        this.shortClipSampleCount += down.length;
      }
    });
    this.processor = processor;
    this.silentGain = silentGain;

    // Reset state
    this.active = true;
    this.paused = false;
    this.startTimeMs = Date.now();
    this.accumulatedMs = 0;
    this.serverChunkStartMs = this.startTimeMs;
    this.serverChunkBlobs = [];
    this.finalBlobs = [];
    this.pendingPcmChunks = [];
    this.pendingWindowStartSec = 0;
    this.shortClipPcm16k = [];
    this.shortClipSampleCount = 0;
    this.whisperSegments = [];
    this.whisperPendingJobs = [];
    this.speechSegments = [];
    this.speechInterim = "";

    // 4. Start compact Opus MediaRecorder (used when server Whisper is configured)
    if (typeof MediaRecorder !== "undefined") {
      this.mimeType = this.pickMimeType();
      this.startRecorderCycle(destination.stream);

      if (this.useServerWhisper) {
        const serverIntervalMs = options.serverChunkIntervalMs ?? 90_000;
        this.serverChunkTimer = window.setInterval(() => {
          if (!this.active || this.paused) return;
          this.rotateServerRecorderChunk(destination.stream);
        }, serverIntervalMs);
      }
    }

    // 5. Subscribe to in-browser Whisper progress & kick off model preload + rolling 15s live Whisper chunks
    if (this.useLocalWhisper) {
      this.unsubWhisperProgress = browserWhisper.onProgress((p) => {
        this.callbacks.onWhisperProgress?.(p);
      });
      void browserWhisper.preload(this.whisperModelId).catch((err) => {
        this.callbacks.onWarning?.(
          `In-browser Whisper could not load (${err instanceof Error ? err.message : "network error"}). Using browser live captions.`
        );
      });

      const localIntervalMs = options.localWhisperIntervalMs ?? 15_000;
      this.localWhisperTimer = window.setInterval(() => {
        if (!this.active || this.paused) return;
        this.flushPendingPcmToLocalWhisper();
      }, localIntervalMs);
    }

    // 6. Start instant browser SpeechRecognition as live interim preview (replaced as Whisper chunks finish)
    const hasLiveSpeech = this.startBrowserSpeech();

    // 7. Start live waveform RMS loop
    this.startLevelMonitor();

    return { hasTabAudio, hasLiveSpeech };
  }

  private pickMimeType(): string {
    const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
    for (const mime of candidates) {
      if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(mime)) return mime;
    }
    return "";
  }

  private startRecorderCycle(stream: MediaStream): void {
    const opts: MediaRecorderOptions = this.mimeType
      ? { mimeType: this.mimeType, audioBitsPerSecond: 24_000 }
      : { audioBitsPerSecond: 24_000 };
    const rec = new MediaRecorder(stream, opts);
    this.serverChunkBlobs = [];
    this.serverChunkStartMs = Date.now();
    rec.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        this.serverChunkBlobs.push(event.data);
        this.finalBlobs.push(event.data);
      }
    };
    rec.start(2000);
    this.recorder = rec;
  }

  private rotateServerRecorderChunk(stream: MediaStream): void {
    const current = this.recorder;
    if (!current || current.state === "inactive") return;
    const offsetSec = Math.max(0, (this.serverChunkStartMs - this.startTimeMs) / 1000);
    const blobsRef = this.serverChunkBlobs;
    const mime = this.mimeType || "audio/webm";

    current.onstop = () => {
      if (blobsRef.length > 0) {
        const chunkBlob = new Blob(blobsRef, { type: mime });
        if (chunkBlob.size > 1000) {
          this.callbacks.onServerChunkReady?.(chunkBlob, offsetSec);
        }
      }
    };
    current.stop();
    this.startRecorderCycle(stream);
  }

  private flushPendingPcmToLocalWhisper(): void {
    if (!this.useLocalWhisper || this.pendingPcmChunks.length === 0) return;
    const chunks = this.pendingPcmChunks;
    const offsetSec = this.pendingWindowStartSec;
    this.pendingPcmChunks = [];
    this.pendingWindowStartSec = this.getElapsedSeconds();

    const pcm16k = downsampleChunksTo16k(chunks, this.inputSampleRate);
    if (pcm16k.length < 8000) return; // < 0.5s

    const job = browserWhisper
      .transcribePcm16k(pcm16k, {
        modelId: this.whisperModelId,
        offsetSeconds: offsetSec,
      })
      .then((res) => {
        if (!res.text) return res;
        if (res.segments.length > 0) {
          this.whisperSegments.push(...res.segments);
        } else {
          this.whisperSegments.push({
            start: Math.round(offsetSec),
            end: Math.round(offsetSec + pcm16k.length / 16000),
            text: res.text,
          });
        }
        // Clear stale browser speech interim once real Whisper catches up
        this.speechInterim = "";
        this.emitTranscriptUpdate();
        return res;
      })
      .catch(() => {
        // Non-fatal; final pass or fallback handles it
      });

    this.whisperPendingJobs.push(job);
  }

  private emitTranscriptUpdate(): void {
    if (this.whisperSegments.length > 0) {
      const committed = this.whisperSegments
        .map((s) => s.text)
        .join(" ")
        .trim();
      this.callbacks.onLiveTranscriptChange?.(
        committed,
        this.speechInterim,
        [...this.whisperSegments],
        "local_whisper"
      );
    } else {
      const committed = this.speechSegments
        .map((s) => s.text)
        .join(" ")
        .trim();
      this.callbacks.onLiveTranscriptChange?.(
        committed,
        this.speechInterim,
        [...this.speechSegments],
        "browser_speech"
      );
    }
  }

  private startBrowserSpeech(): boolean {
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
            const nowSec = Math.max(0, Math.round(this.getElapsedSeconds()));
            this.speechSegments.push({ start: Math.max(0, nowSec - 3), end: nowSec, text });
            addedFinal = true;
          } else {
            interim += `${text} `;
          }
        }
        this.speechInterim = interim.trim();
        if (addedFinal || this.speechInterim) {
          this.emitTranscriptUpdate();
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

  private startLevelMonitor(): void {
    if (!this.analyser) return;
    const data = new Uint8Array(this.analyser.frequencyBinCount);
    const tick = () => {
      if (!this.active || !this.analyser) return;
      if (!this.paused) {
        this.analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) {
          const v = (data[i] - 128) / 128;
          sum += v * v;
        }
        const rms = Math.sqrt(sum / data.length);
        this.callbacks.onAudioLevel?.(Math.min(1, rms * 3.8));
      } else {
        this.callbacks.onAudioLevel?.(0);
      }
      this.levelRaf = window.requestAnimationFrame(tick);
    };
    this.levelRaf = window.requestAnimationFrame(tick);
  }

  pause(): void {
    if (!this.active || this.paused) return;
    this.paused = true;
    this.accumulatedMs += Date.now() - this.startTimeMs;
    if (this.recorder && this.recorder.state === "recording") this.recorder.pause();
    if (this.speech) {
      try {
        this.speech.stop();
      } catch {
        // ignore
      }
    }
  }

  resume(): void {
    if (!this.active || !this.paused) return;
    this.paused = false;
    this.startTimeMs = Date.now();
    if (this.recorder && this.recorder.state === "paused") this.recorder.resume();
    if (this.speech) {
      try {
        this.speech.start();
      } catch {
        // ignore
      }
    }
  }

  getElapsedSeconds(): number {
    if (!this.active) return Math.round(this.accumulatedMs / 1000);
    const running = this.paused ? 0 : Date.now() - this.startTimeMs;
    return Math.round((this.accumulatedMs + running) / 1000);
  }

  async stop(): Promise<IRecorderStopResult> {
    if (!this.active) {
      return {
        durationSeconds: 0,
        transcript: "",
        segments: [],
        transcriptionProvider: "browser_speech",
        finalAudioBlob: null,
      };
    }

    const durationSeconds = this.getElapsedSeconds();
    this.active = false;
    this.paused = false;

    if (this.serverChunkTimer !== null) {
      window.clearInterval(this.serverChunkTimer);
      this.serverChunkTimer = null;
    }
    if (this.localWhisperTimer !== null) {
      window.clearInterval(this.localWhisperTimer);
      this.localWhisperTimer = null;
    }
    if (this.levelRaf !== null) {
      window.cancelAnimationFrame(this.levelRaf);
      this.levelRaf = null;
    }
    if (this.speech) {
      try {
        this.speech.stop();
      } catch {
        // ignore
      }
      this.speech = null;
    }

    // Stop MediaRecorder cleanly
    let finalAudioBlob: Blob | null = null;
    if (this.recorder && this.recorder.state !== "inactive") {
      const rec = this.recorder;
      const mime = this.mimeType || "audio/webm";
      await new Promise<void>((resolve) => {
        rec.onstop = () => resolve();
        rec.stop();
      });
      if (this.serverChunkBlobs.length > 0) {
        finalAudioBlob = new Blob(this.serverChunkBlobs, { type: mime });
      }
    }

    // Release microphone, display audio, and Web Audio nodes immediately so mic indicator turns off
    if (this.processor) {
      this.processor.disconnect();
      this.processor = null;
    }
    if (this.silentGain) {
      this.silentGain.disconnect();
      this.silentGain = null;
    }
    if (this.micStream) {
      for (const t of this.micStream.getTracks()) t.stop();
      this.micStream = null;
    }
    if (this.displayStream) {
      for (const t of this.displayStream.getTracks()) t.stop();
      this.displayStream = null;
    }
    if (this.audioCtx) {
      await this.audioCtx.close().catch(() => {});
      this.audioCtx = null;
    }
    this.analyser = null;
    this.recorder = null;

    // Transcribe with free in-browser Whisper:
    // - For short recordings (<= 75s), run a single clean unbroken pass over the entire 16kHz PCM buffer
    //   so sentences never split mid-word and accuracy is highest.
    // - For longer recordings, wait for rolling Whisper chunks + transcribe the remaining tail.
    let finalTranscript = "";
    let finalSegments: ITranscriptSegment[] = [];
    let provider = "browser_speech";

    if (this.useLocalWhisper) {
      try {
        if (this.shortClipSampleCount > 4800 && this.shortClipSampleCount < this.MAX_SHORT_CLIP_SAMPLES) {
          // Wait for any in-flight worker job first so queue stays clean, then run 1 cohesive full pass
          await Promise.allSettled(this.whisperPendingJobs);
          const totalSamples = this.shortClipPcm16k.reduce((acc, c) => acc + c.length, 0);
          const merged = new Float32Array(totalSamples);
          let off = 0;
          for (const chunk of this.shortClipPcm16k) {
            merged.set(chunk, off);
            off += chunk.length;
          }
          const fullRes = await browserWhisper.transcribePcm16k(merged, {
            modelId: this.whisperModelId,
            offsetSeconds: 0,
          });
          if (fullRes.text) {
            finalTranscript = fullRes.text;
            finalSegments =
              fullRes.segments.length > 0
                ? fullRes.segments
                : [{ start: 0, end: Math.max(1, durationSeconds), text: fullRes.text }];
            provider = "local_whisper";
          }
        } else {
          // Long meeting: flush any remaining tail and join all rolling Whisper segments
          this.flushPendingPcmToLocalWhisper();
          await Promise.allSettled(this.whisperPendingJobs);
          if (this.whisperSegments.length > 0) {
            finalSegments = [...this.whisperSegments];
            finalTranscript = finalSegments
              .map((s) => s.text)
              .join(" ")
              .trim();
            provider = "local_whisper";
          }
        }
      } catch (err) {
        this.callbacks.onWarning?.(
          `Whisper final transcription failed (${err instanceof Error ? err.message : "error"}); falling back to browser transcript.`
        );
      }
    }

    if (this.unsubWhisperProgress) {
      this.unsubWhisperProgress();
      this.unsubWhisperProgress = null;
    }

    // Fallback to browser SpeechRecognition if local Whisper produced nothing (e.g. offline/blocked CDN)
    if (!finalTranscript) {
      const committed = this.speechSegments
        .map((s) => s.text)
        .join(" ")
        .trim();
      finalTranscript = [committed, this.speechInterim].filter(Boolean).join(" ").trim();
      finalSegments = [...this.speechSegments];
      if (this.speechInterim) {
        finalSegments.push({
          start: Math.max(0, durationSeconds - 3),
          end: durationSeconds,
          text: this.speechInterim,
        });
      }
      provider = this.useServerWhisper ? "whisper" : "browser_speech";
    }

    return {
      durationSeconds,
      transcript: finalTranscript,
      segments: finalSegments,
      transcriptionProvider: provider,
      finalAudioBlob,
    };
  }
}
