/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ITranscriptSegment } from "./types";

export type TWhisperModelId = "onnx-community/whisper-base" | "onnx-community/whisper-tiny.en";

export interface IWhisperProgress {
  status: "loading" | "ready" | "transcribing" | "error";
  progress?: number;
  message: string;
}

export interface IWhisperResult {
  text: string;
  segments: ITranscriptSegment[];
}

export const DEFAULT_WHISPER_MODEL: TWhisperModelId = "onnx-community/whisper-base";

// Self-contained ES Module Web Worker so Vite/Rolldown never has to bundle ONNX WASM binaries.
const WHISPER_WORKER_SOURCE = `
import { pipeline, env } from "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.4.0/dist/transformers.min.js";

env.allowLocalModels = false;
env.useBrowserCache = true;
if (env.backends && env.backends.onnx && env.backends.onnx.wasm) {
  // Single-threaded WASM works everywhere without COOP/COEP SharedArrayBuffer headers.
  env.backends.onnx.wasm.numThreads = 1;
  env.backends.onnx.wasm.proxy = false;
}

let cachedModelId = null;
let transcriberPromise = null;

async function getTranscriber(modelId) {
  if (transcriberPromise && cachedModelId === modelId) {
    return transcriberPromise;
  }
  cachedModelId = modelId;
  const progressMap = new Map();
  transcriberPromise = pipeline("automatic-speech-recognition", modelId, {
    dtype: {
      encoder_model: "q8",
      decoder_model_merged: "q8",
    },
    device: "wasm",
    progress_callback: (info) => {
      if (!info) return;
      if (info.status === "progress" && info.file) {
        progressMap.set(info.file, { loaded: info.loaded || 0, total: info.total || 0 });
        let loaded = 0;
        let total = 0;
        for (const entry of progressMap.values()) {
          loaded += entry.loaded;
          total += entry.total;
        }
        const pct = total > 0 ? Math.min(99, Math.round((loaded / total) * 100)) : Math.round(info.progress || 0);
        self.postMessage({
          type: "progress",
          status: "loading",
          progress: pct,
          message: "Downloading free Whisper model (cached in browser): " + pct + "%",
        });
      } else if (info.status === "ready") {
        self.postMessage({
          type: "progress",
          status: "ready",
          progress: 100,
          message: "Whisper model ready",
        });
      }
    },
  }).catch((err) => {
    transcriberPromise = null;
    cachedModelId = null;
    throw err;
  });
  return transcriberPromise;
}

self.addEventListener("message", async (event) => {
  const { id, type, modelId, audio, language, offsetSeconds } = event.data || {};
  const targetModel = modelId || "onnx-community/whisper-base";

  try {
    if (type === "preload") {
      await getTranscriber(targetModel);
      self.postMessage({ id, type: "done", result: { ready: true } });
      return;
    }

    if (type === "transcribe") {
      const transcriber = await getTranscriber(targetModel);
      self.postMessage({
        type: "progress",
        status: "transcribing",
        message: "Transcribing audio with Whisper...",
      });

      const isEnglishOnly = targetModel.endsWith(".en");
      const options = {
        chunk_length_s: 30,
        stride_length_s: 5,
        return_timestamps: true,
        ...(isEnglishOnly ? {} : { language: language || "english", task: "transcribe" }),
      };

      const output = await transcriber(audio, options);
      const offset = Number(offsetSeconds || 0);
      const rawChunks = Array.isArray(output?.chunks) ? output.chunks : [];
      const segments = rawChunks
        .map((chunk) => {
          const text = String(chunk?.text || "").trim();
          const ts = Array.isArray(chunk?.timestamp) ? chunk.timestamp : [0, 0];
          const start = Math.max(0, Number(ts[0] || 0) + offset);
          const end = Math.max(start, Number(ts[1] ?? ts[0] ?? 0) + offset);
          return { start: Math.round(start * 100) / 100, end: Math.round(end * 100) / 100, text };
        })
        .filter((s) => s.text.length > 0);

      self.postMessage({
        id,
        type: "done",
        result: {
          text: String(output?.text || "").trim(),
          segments,
        },
      });
    }
  } catch (err) {
    self.postMessage({
      id,
      type: "error",
      error: err instanceof Error ? err.message : String(err),
    });
  }
});
`;

// Strip common Whisper silence hallucinations so empty pauses never pollute transcripts.
const HALLUCINATION_REGEX =
  /^(\[?(blank_audio|music|applause|laughter|silence|inaudible|no speech|background noise)\]?|\((music|applause|laughter|silence|inaudible|sighs|clears throat)\)|thanks for watching\.?|thank you for watching\.?|subscribe\.?)+$/i;

function cleanWhisperText(raw: string): string {
  const trimmed = raw
    .replace(/\[(?:BLANK_AUDIO|Music|MUSIC|Silence|INAUDIBLE)\]/gi, " ")
    .replace(/\((?:music|silence|inaudible|applause)\)/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!trimmed || HALLUCINATION_REGEX.test(trimmed)) return "";
  return trimmed;
}

/** Compute RMS amplitude to skip transcribing pure digital silence. */
export function computeAudioRms(pcm: Float32Array): number {
  if (pcm.length === 0) return 0;
  let sum = 0;
  const step = Math.max(1, Math.floor(pcm.length / 16000));
  let count = 0;
  for (let i = 0; i < pcm.length; i += step) {
    const v = pcm[i];
    sum += v * v;
    count += 1;
  }
  return count > 0 ? Math.sqrt(sum / count) : 0;
}

/** Downsample arbitrary mono Float32 PCM chunks to 16 kHz Float32Array for Whisper. */
export function downsampleChunksTo16k(chunks: Float32Array[], inputSampleRate: number): Float32Array {
  let totalLength = 0;
  for (const c of chunks) totalLength += c.length;
  if (totalLength === 0) return new Float32Array(0);

  const merged = new Float32Array(totalLength);
  let offset = 0;
  for (const c of chunks) {
    merged.set(c, offset);
    offset += c.length;
  }

  const targetRate = 16000;
  if (inputSampleRate === targetRate) return merged;

  const ratio = inputSampleRate / targetRate;
  const newLength = Math.max(1, Math.round(merged.length / ratio));
  const result = new Float32Array(newLength);
  for (let i = 0; i < newLength; i++) {
    const srcIdx = i * ratio;
    const low = Math.floor(srcIdx);
    const high = Math.min(merged.length - 1, low + 1);
    const frac = srcIdx - low;
    result[i] = merged[low] * (1 - frac) + merged[high] * frac;
  }
  return result;
}

/** Decode any browser-playable audio file (webm, mp3, m4a, wav, ogg) into 16 kHz mono Float32Array. */
export async function decodeAudioBlobTo16kPcm(blob: Blob): Promise<Float32Array> {
  const arrayBuffer = await blob.arrayBuffer();
  const AudioCtx =
    window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  const decodeCtx = new AudioCtx();
  try {
    const decoded = await decodeCtx.decodeAudioData(arrayBuffer.slice(0));
    const targetRate = 16000;
    const frameCount = Math.max(1, Math.ceil(decoded.duration * targetRate));
    const offline = new OfflineAudioContext(1, frameCount, targetRate);
    const source = offline.createBufferSource();
    source.buffer = decoded;
    source.connect(offline.destination);
    source.start(0);
    const rendered = await offline.startRendering();
    return rendered.getChannelData(0);
  } finally {
    await decodeCtx.close().catch(() => {});
  }
}

interface PendingJob {
  resolve: (value: unknown) => void;
  reject: (err: Error) => void;
}

class BrowserWhisperClient {
  private worker: Worker | null = null;
  private workerUrl: string | null = null;
  private nextId = 1;
  private pending = new Map<number, PendingJob>();
  private progressListeners = new Set<(p: IWhisperProgress) => void>();
  private queue: Promise<unknown> = Promise.resolve();
  private readyModelId: TWhisperModelId | null = null;

  private ensureWorker(): Worker {
    if (this.worker) return this.worker;
    const blob = new Blob([WHISPER_WORKER_SOURCE], { type: "application/javascript" });
    this.workerUrl = URL.createObjectURL(blob);
    const worker = new Worker(this.workerUrl, { type: "module" });

    worker.addEventListener("message", (event: MessageEvent) => {
      const msg = event.data || {};
      if (msg.type === "progress") {
        const progress: IWhisperProgress = {
          status: msg.status,
          progress: msg.progress,
          message: msg.message,
        };
        for (const listener of this.progressListeners) listener(progress);
        return;
      }
      const job = this.pending.get(msg.id);
      if (!job) return;
      this.pending.delete(msg.id);
      if (msg.type === "error") {
        job.reject(new Error(msg.error || "Whisper worker error"));
      } else {
        job.resolve(msg.result);
      }
    });

    worker.addEventListener("error", (err) => {
      const error = new Error(err.message || "Whisper worker failed to start");
      for (const job of this.pending.values()) job.reject(error);
      this.pending.clear();
      this.dispose();
    });

    this.worker = worker;
    return worker;
  }

  onProgress(listener: (p: IWhisperProgress) => void): () => void {
    this.progressListeners.add(listener);
    return () => {
      this.progressListeners.delete(listener);
    };
  }

  isModelReady(modelId: TWhisperModelId = DEFAULT_WHISPER_MODEL): boolean {
    return this.readyModelId === modelId;
  }

  preload(modelId: TWhisperModelId = DEFAULT_WHISPER_MODEL): Promise<void> {
    if (this.readyModelId === modelId) return Promise.resolve();
    const run = async () => {
      const worker = this.ensureWorker();
      const id = this.nextId++;
      await new Promise<unknown>((resolve, reject) => {
        this.pending.set(id, { resolve, reject });
        worker.postMessage({ id, type: "preload", modelId }, []);
      });
      this.readyModelId = modelId;
    };
    this.queue = this.queue.then(run, run);
    return this.queue as Promise<void>;
  }

  transcribePcm16k(
    pcm16k: Float32Array,
    options?: {
      modelId?: TWhisperModelId;
      language?: string;
      offsetSeconds?: number;
    }
  ): Promise<IWhisperResult> {
    const modelId = options?.modelId || DEFAULT_WHISPER_MODEL;
    // Skip near-silent chunks (< 0.0025 RMS) to avoid Whisper silence hallucinations
    if (pcm16k.length < 4800 || computeAudioRms(pcm16k) < 0.0025) {
      return Promise.resolve({ text: "", segments: [] });
    }

    const run = async (): Promise<IWhisperResult> => {
      const worker = this.ensureWorker();
      const id = this.nextId++;
      const copy = new Float32Array(pcm16k);
      const raw = (await new Promise<unknown>((resolve, reject) => {
        this.pending.set(id, { resolve, reject });
        worker.postMessage(
          {
            id,
            type: "transcribe",
            modelId,
            audio: copy,
            language: options?.language || "english",
            offsetSeconds: options?.offsetSeconds || 0,
          },
          [copy.buffer]
        );
      })) as IWhisperResult;

      this.readyModelId = modelId;
      const cleanedSegments: ITranscriptSegment[] = [];
      for (const seg of raw.segments || []) {
        const text = cleanWhisperText(seg.text || "");
        if (text) cleanedSegments.push({ start: seg.start, end: seg.end, text });
      }
      const cleanedText =
        cleanedSegments.length > 0 ? cleanedSegments.map((s) => s.text).join(" ") : cleanWhisperText(raw.text || "");
      return { text: cleanedText, segments: cleanedSegments };
    };

    const next = this.queue.then(run, run);
    this.queue = next.catch(() => {});
    return next;
  }

  dispose(): void {
    if (this.worker) {
      this.worker.terminate();
      this.worker = null;
    }
    if (this.workerUrl) {
      URL.revokeObjectURL(this.workerUrl);
      this.workerUrl = null;
    }
    this.readyModelId = null;
  }
}

export const browserWhisper = new BrowserWhisperClient();
