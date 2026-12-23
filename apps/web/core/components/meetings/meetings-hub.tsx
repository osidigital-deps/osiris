/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
import { useNavigate, useSearchParams } from "react-router";
import {
  CheckCircle2,
  Clock,
  Copy,
  FileText,
  Globe,
  Headphones,
  Loader2,
  Lock,
  Mic,
  Pause,
  Play,
  Search,
  Shapes,
  Sparkles,
  Square,
  Ticket,
  Trash2,
  Upload,
  Volume2,
  X,
} from "lucide-react";
import { TOAST_TYPE, setToast } from "@plane/propel/toast";
import { cn } from "@plane/utils";
// services
import { boardService } from "@/services/board.service";
import { meetingService } from "@/services/meeting.service";
// types
import type { IBoardProjectOption, IBoardSummary } from "@/components/boards/types";
import { MeetingAudioRecorder, listAudioInputDevices } from "./audio-recorder";
import type { IAudioInputDevice, TAudioSourceMode } from "./audio-recorder";
import type { IMeetingCapabilities, IMeetingSummary, ITranscriptSegment } from "./types";
import {
  browserWhisper,
  DEFAULT_WHISPER_MODEL,
  decodeAudioBlobTo16kPcm,
  type IWhisperProgress,
} from "./whisper-client";

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function formatDateTime(iso: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const WAVE_BAR_KEYS = [
  "b0",
  "b1",
  "b2",
  "b3",
  "b4",
  "b5",
  "b6",
  "b7",
  "b8",
  "b9",
  "b10",
  "b11",
  "b12",
  "b13",
  "b14",
  "b15",
  "b16",
  "b17",
  "b18",
  "b19",
];

interface MeetingsHubProps {
  workspaceSlug: string;
}

export const MeetingsHub = observer(function MeetingsHub({ workspaceSlug }: MeetingsHubProps) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialBoardId = searchParams.get("boardId") || "";

  const [meetings, setMeetings] = useState<IMeetingSummary[]>([]);
  const [projects, setProjects] = useState<IBoardProjectOption[]>([]);
  const [boards, setBoards] = useState<IBoardSummary[]>([]);
  const [capabilities, setCapabilities] = useState<IMeetingCapabilities>({
    whisper_available: false,
    ai_summary_available: false,
  });
  const [isLoading, setIsLoading] = useState(true);

  // Filters
  const [search, setSearch] = useState("");
  const [projectFilter, setProjectFilter] = useState("");
  const [visibilityFilter, setVisibilityFilter] = useState<"" | "private" | "public">("");

  // New Recording controls
  const [meetingTitle, setMeetingTitle] = useState("");
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [selectedBoardId, setSelectedBoardId] = useState(initialBoardId);
  const [audioMode, setAudioMode] = useState<TAudioSourceMode>("room_mic");
  const [audioDevices, setAudioDevices] = useState<IAudioInputDevice[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState("default");
  const [isPublic, setIsPublic] = useState(false);
  const [autoCreateTickets, setAutoCreateTickets] = useState(false);

  // Active recording state
  const recorderRef = useRef<MeetingAudioRecorder | null>(null);
  const activeMeetingIdRef = useRef<string | null>(null);
  const [isRecording, setIsRecording] = useState(false);
  const [isPaused, setIsPaused] = useState(false);
  const [isFinalizing, setIsFinalizing] = useState(false);
  const [finalizeStage, setFinalizeStage] = useState("");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [audioLevel, setAudioLevel] = useState(0);
  const [liveTranscript, setLiveTranscript] = useState("");
  const [liveInterim, setLiveInterim] = useState("");
  const [liveProvider, setLiveProvider] = useState("");
  const [manualNotes, setManualNotes] = useState("");
  const [tabCaptured, setTabCaptured] = useState(false);
  const [chunksUploaded, setChunksUploaded] = useState(0);
  const [whisperProgress, setWhisperProgress] = useState<IWhisperProgress | null>(null);

  // Paste / Dictate modal
  const [pasteModalOpen, setPasteModalOpen] = useState(false);
  const [pasteTitle, setPasteTitle] = useState("");
  const [pasteTranscript, setPasteTranscript] = useState("");
  const [isSubmittingPaste, setIsSubmittingPaste] = useState(false);

  // Audio upload input
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isUploadingAudio, setIsUploadingAudio] = useState(false);
  const [uploadStage, setUploadStage] = useState("");

  const refreshAudioDevices = useCallback(async () => {
    const devs = await listAudioInputDevices();
    setAudioDevices(devs);
  }, []);

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    try {
      const [meetRes, boardList] = await Promise.all([
        meetingService.listMeetings(workspaceSlug),
        boardService.listBoards(workspaceSlug).catch(() => []),
      ]);
      setMeetings(meetRes.meetings);
      setProjects(meetRes.projects);
      setCapabilities(meetRes.capabilities);
      setBoards(boardList);
      setSelectedProjectId((prev) => prev || meetRes.projects[0]?.id || "");
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not load meetings" });
    } finally {
      setIsLoading(false);
    }
  }, [workspaceSlug]);

  useEffect(() => {
    void fetchData();
    void refreshAudioDevices();
  }, [fetchData, refreshAudioDevices]);

  // Tick elapsed timer smoothly while actively recording
  useEffect(() => {
    if (!isRecording || isPaused) return;
    const timer = window.setInterval(() => {
      if (recorderRef.current) {
        setElapsedSeconds(recorderRef.current.getElapsedSeconds());
      }
    }, 500);
    return () => window.clearInterval(timer);
  }, [isRecording, isPaused]);

  // Cleanup recorder if component unmounts
  useEffect(() => {
    return () => {
      if (recorderRef.current) {
        void recorderRef.current.stop();
      }
    };
  }, []);

  const filteredMeetings = useMemo(() => {
    const q = search.trim().toLowerCase();
    return meetings.filter((m) => {
      if (projectFilter && m.project_id !== projectFilter) return false;
      if (visibilityFilter === "public" && !m.is_public) return false;
      if (visibilityFilter === "private" && m.is_public) return false;
      if (q) {
        const hitTitle = m.title.toLowerCase().includes(q);
        const hitSummary = (m.summary || "").toLowerCase().includes(q);
        if (!hitTitle && !hitSummary) return false;
      }
      return true;
    });
  }, [meetings, search, projectFilter, visibilityFilter]);

  const handleStartRecording = async () => {
    if (isRecording || isFinalizing) return;
    try {
      const created = await meetingService.createMeeting(workspaceSlug, {
        title: meetingTitle.trim() || undefined,
        project_id: selectedProjectId || null,
        board_id: selectedBoardId || null,
        auto_create_tickets: autoCreateTickets,
        is_public: isPublic,
      });
      activeMeetingIdRef.current = created.id;
      setLiveTranscript("");
      setLiveInterim("");
      setLiveProvider("");
      setManualNotes("");
      setElapsedSeconds(0);
      setChunksUploaded(0);

      const useServerWhisper = capabilities.whisper_available;
      const recorder = new MeetingAudioRecorder({
        onAudioLevel: (lvl) => setAudioLevel(lvl),
        onWhisperProgress: (prog) => setWhisperProgress(prog),
        onWarning: (msg) => {
          setToast({ type: TOAST_TYPE.WARNING, title: "Audio capture notice", message: msg });
        },
        onLiveTranscriptChange: (committed, interim, _segments: ITranscriptSegment[], provider) => {
          setLiveTranscript(committed);
          setLiveInterim(interim);
          setLiveProvider(provider);
        },
        onServerChunkReady: (blob, offsetSec) => {
          const mid = activeMeetingIdRef.current;
          if (!mid || !useServerWhisper) return;
          void meetingService
            .transcribeChunk(workspaceSlug, mid, blob, `chunk-${offsetSec}.webm`, offsetSec)
            .then((res) => {
              if (res.transcribed) {
                setChunksUploaded((c) => c + 1);
                if (res.transcript) {
                  setLiveTranscript(res.transcript);
                  setLiveProvider("whisper");
                }
              }
              return res;
            })
            .catch(() => undefined);
        },
      });

      const { hasTabAudio } = await recorder.start({
        mode: audioMode,
        deviceId: selectedDeviceId,
        useServerWhisper,
        useLocalWhisper: !useServerWhisper,
        whisperModelId: DEFAULT_WHISPER_MODEL,
      });
      recorderRef.current = recorder;
      setTabCaptured(hasTabAudio);
      setIsRecording(true);
      setIsPaused(false);
      // Refresh device list now that mic permission is granted so real device labels show
      void refreshAudioDevices();

      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: "Meeting recording started",
        message: hasTabAudio
          ? "Capturing microphone + browser tab audio with Whisper."
          : "Capturing microphone + external speakers (echo cancellation off) with free Whisper.",
      });
    } catch (err) {
      if (activeMeetingIdRef.current) {
        void meetingService.deleteMeeting(workspaceSlug, activeMeetingIdRef.current).catch(() => undefined);
        activeMeetingIdRef.current = null;
      }
      const msg = err instanceof Error ? err.message : "Microphone permission was denied.";
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not start recording", message: msg });
    }
  };

  const handleTogglePause = () => {
    const rec = recorderRef.current;
    if (!rec) return;
    if (isPaused) {
      rec.resume();
      setIsPaused(false);
    } else {
      rec.pause();
      setIsPaused(true);
    }
  };

  const handleCopyLiveTranscript = () => {
    // Reads whatever has accumulated in state at click-time, so copying
    // again later (once more has been spoken) picks up the extra lines -
    // there's nothing to track between clicks, state already grows on its own.
    const text = [liveTranscript, liveInterim].filter(Boolean).join(" ").trim();
    if (!text) return;
    void navigator.clipboard.writeText(text);
    setToast({ type: TOAST_TYPE.SUCCESS, title: "Transcript copied" });
  };

  const handleStopAndFinalize = async () => {
    const rec = recorderRef.current;
    const meetingId = activeMeetingIdRef.current;
    if (!rec || !meetingId || isFinalizing) return;

    setIsFinalizing(true);
    setFinalizeStage(
      capabilities.whisper_available ? "Finishing audio upload..." : "Transcribing full recording with free Whisper..."
    );
    setIsRecording(false);
    setIsPaused(false);
    try {
      const result = await rec.stop();
      recorderRef.current = null;

      setFinalizeStage("Generating AI summary & detailed Plane tickets...");
      const combinedTranscript = [result.transcript, manualNotes.trim()].filter(Boolean).join("\n\n").trim();
      const sendAudioToServer =
        capabilities.whisper_available && result.finalAudioBlob && result.finalAudioBlob.size < 4_500_000;

      const finalized = await meetingService.finalizeMeeting(workspaceSlug, meetingId, {
        transcript: combinedTranscript,
        segments: result.segments,
        transcription_provider: result.transcriptionProvider,
        duration_seconds: result.durationSeconds,
        project_id: selectedProjectId || null,
        auto_create_tickets: autoCreateTickets,
        audioBlob: sendAudioToServer ? result.finalAudioBlob : null,
        audioFilename: "meeting-final.webm",
      });

      activeMeetingIdRef.current = null;
      setMeetingTitle("");
      const createdCount = finalized.auto_created_issues?.length ?? 0;
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: "Meeting summarized",
        message:
          createdCount > 0
            ? `Extracted ${finalized.action_item_count} action items and created ${createdCount} Plane tickets.`
            : `Extracted ${finalized.action_item_count} action items ready to turn into Plane tickets.`,
      });
      navigate(`/${workspaceSlug}/meetings/${finalized.id}`);
    } catch {
      setToast({
        type: TOAST_TYPE.ERROR,
        title: "Failed to finalize meeting",
        message: "You can open the meeting from the list below to retry analysis.",
      });
      void fetchData();
    } finally {
      setIsFinalizing(false);
      setFinalizeStage("");
    }
  };

  const handleUploadAudioFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 50 * 1024 * 1024) {
      setToast({ type: TOAST_TYPE.ERROR, title: "File too large", message: "Maximum audio file size is 50 MB." });
      return;
    }
    setIsUploadingAudio(true);
    const unsub = browserWhisper.onProgress((p) => {
      setWhisperProgress(p);
      setUploadStage(p.message);
    });
    try {
      const created = await meetingService.createMeeting(workspaceSlug, {
        title: meetingTitle.trim() || file.name.replace(/\.[^.]+$/, ""),
        project_id: selectedProjectId || null,
        board_id: selectedBoardId || null,
        auto_create_tickets: autoCreateTickets,
        is_public: isPublic,
      });

      let transcript = "";
      let segments: ITranscriptSegment[] = [];
      let durationSeconds = 0;
      let provider = capabilities.whisper_available ? "whisper" : "local_whisper";

      if (!capabilities.whisper_available) {
        setUploadStage("Decoding audio for free Whisper transcription...");
        const pcm16k = await decodeAudioBlobTo16kPcm(file);
        durationSeconds = Math.round(pcm16k.length / 16000);
        setUploadStage(`Transcribing ${formatDuration(durationSeconds)} audio with Whisper...`);
        const res = await browserWhisper.transcribePcm16k(pcm16k, { modelId: DEFAULT_WHISPER_MODEL });
        transcript = res.text;
        segments = res.segments;
      }

      setUploadStage("Generating AI summary & Plane tickets...");
      const finalized = await meetingService.finalizeMeeting(workspaceSlug, created.id, {
        transcript,
        segments,
        transcription_provider: provider,
        duration_seconds: durationSeconds,
        audioBlob: capabilities.whisper_available && file.size < 24 * 1024 * 1024 ? file : null,
        audioFilename: file.name,
        project_id: selectedProjectId || null,
        auto_create_tickets: autoCreateTickets,
      });
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: "Audio transcribed & summarized",
        message: finalized.transcript
          ? `Extracted ${finalized.action_item_count} action items.`
          : "No speech was detected in that audio file.",
      });
      navigate(`/${workspaceSlug}/meetings/${finalized.id}`);
    } catch (err) {
      setToast({
        type: TOAST_TYPE.ERROR,
        title: "Could not process audio file",
        message: err instanceof Error ? err.message : undefined,
      });
    } finally {
      unsub();
      setIsUploadingAudio(false);
      setUploadStage("");
    }
  };

  const handleSubmitPaste = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pasteTranscript.trim() || isSubmittingPaste) return;
    setIsSubmittingPaste(true);
    try {
      const created = await meetingService.createMeeting(workspaceSlug, {
        title: pasteTitle.trim() || "Meeting Transcript",
        project_id: selectedProjectId || null,
        board_id: selectedBoardId || null,
        auto_create_tickets: autoCreateTickets,
        is_public: isPublic,
        transcript: pasteTranscript.trim(),
        analyze_now: true,
      });
      setPasteModalOpen(false);
      setPasteTitle("");
      setPasteTranscript("");
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: "Transcript analyzed",
        message: `Found ${created.action_item_count} actionable items.`,
      });
      navigate(`/${workspaceSlug}/meetings/${created.id}`);
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Failed to analyze transcript" });
    } finally {
      setIsSubmittingPaste(false);
    }
  };

  const handleDeleteMeeting = async (e: React.MouseEvent, meeting: IMeetingSummary) => {
    e.stopPropagation();
    if (!window.confirm(`Delete "${meeting.title}"?`)) return;
    setMeetings((prev) => prev.filter((m) => m.id !== meeting.id));
    try {
      await meetingService.deleteMeeting(workspaceSlug, meeting.id);
      setToast({ type: TOAST_TYPE.SUCCESS, title: "Meeting deleted" });
    } catch {
      void fetchData();
    }
  };

  const whisperLoaded = browserWhisper.isModelReady(DEFAULT_WHISPER_MODEL);

  return (
    <div className="mx-auto flex w-full max-w-[1280px] flex-col gap-6 px-6 py-6">
      {/* Whisper Flow Recorder Hero Card */}
      <section className="shadow-xs rounded-2xl border border-subtle bg-surface-1 p-5">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span
              className={cn(
                "flex size-10 items-center justify-center rounded-xl",
                isRecording ? "bg-danger-primary text-on-color" : "bg-accent-subtle text-accent-primary"
              )}
            >
              <Mic className={cn("size-5", isRecording && !isPaused && "animate-pulse")} />
            </span>
            <div>
              <h1 className="text-base font-semibold text-primary">Whisper Flow Meeting Recorder</h1>
              <p className="text-xs text-tertiary">
                1-click recording captures both your voice and external speakers (no screen share needed), transcribes
                with free Whisper, and turns action items into Plane tickets.
              </p>
            </div>
          </div>

          {/* Engine status pills */}
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span className="inline-flex items-center gap-1 rounded-full border border-subtle bg-surface-2 px-2.5 py-1 font-medium text-secondary">
              <Sparkles className="size-3 text-accent-primary" />
              {capabilities.whisper_available
                ? "Server Whisper active"
                : whisperLoaded
                  ? "Free Whisper Base ready"
                  : "Free Whisper Base (on-device)"}
            </span>
            <span className="inline-flex items-center gap-1 rounded-full border border-subtle bg-surface-2 px-2.5 py-1 font-medium text-secondary">
              <CheckCircle2 className="size-3 text-success-primary" />
              {capabilities.ai_summary_available ? "Claude AI tickets ready" : "Smart ticket extractor"}
            </span>
          </div>
        </div>

        {/* Configuration row (disabled while actively recording) */}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
          <div className="md:col-span-4">
            <label htmlFor="meeting-title-input" className="mb-1 block text-[11px] font-medium text-secondary">
              Meeting title
            </label>
            <input
              id="meeting-title-input"
              type="text"
              disabled={isRecording || isFinalizing}
              value={meetingTitle}
              onChange={(e) => setMeetingTitle(e.target.value)}
              placeholder="e.g. Sprint 14 Planning & Architecture Sync"
              className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-1 px-3 text-primary focus:border-accent-strong focus:outline-none disabled:opacity-60"
            />
          </div>

          <div className="md:col-span-3">
            <label htmlFor="meeting-project-select" className="mb-1 block text-[11px] font-medium text-secondary">
              Target project for tickets
            </label>
            <select
              id="meeting-project-select"
              disabled={isRecording || isFinalizing}
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none disabled:opacity-60"
            >
              <option value="">Choose later</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.identifier} - {p.name}
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-2">
            <label htmlFor="meeting-board-select" className="mb-1 block text-[11px] font-medium text-secondary">
              Miro Board (optional)
            </label>
            <select
              id="meeting-board-select"
              disabled={isRecording || isFinalizing}
              value={selectedBoardId}
              onChange={(e) => setSelectedBoardId(e.target.value)}
              className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none disabled:opacity-60"
            >
              <option value="">None</option>
              {boards.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-3">
            <span className="mb-1 block text-[11px] font-medium text-secondary">Audio capture mode</span>
            <div className="flex h-9 rounded-lg border border-subtle bg-surface-2/60 p-0.5 text-[11px]">
              <button
                type="button"
                disabled={isRecording || isFinalizing}
                onClick={() => setAudioMode("room_mic")}
                title="Recommended when using laptop or external speakers: captures both your voice and speaker audio with echo cancellation OFF (no screen share popup)."
                className={cn(
                  "flex flex-1 items-center justify-center gap-1 rounded-md px-1.5 font-medium transition-colors",
                  audioMode === "room_mic" ? "shadow-xs bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
                )}
              >
                <Volume2 className="size-3.5 shrink-0" />
                <span className="truncate">Mic + Speakers</span>
              </button>
              <button
                type="button"
                disabled={isRecording || isFinalizing}
                onClick={() => setAudioMode("headphones_tab")}
                title="For headphone users: Chrome will ask which browser call tab to capture audio from so both sides are heard."
                className={cn(
                  "flex flex-1 items-center justify-center gap-1 rounded-md px-1.5 font-medium transition-colors",
                  audioMode === "headphones_tab"
                    ? "shadow-xs bg-surface-1 text-primary"
                    : "text-tertiary hover:text-primary"
                )}
              >
                <Headphones className="size-3.5 shrink-0" />
                <span className="truncate">Headphones</span>
              </button>
            </div>
          </div>
        </div>

        {/* Microphone / Virtual Loopback Device selector + Visibility toggle row */}
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-surface-2/50 px-3 py-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <label htmlFor="meeting-device-select" className="font-medium text-secondary">
                Audio input:
              </label>
              <select
                id="meeting-device-select"
                disabled={isRecording || isFinalizing}
                value={selectedDeviceId}
                onChange={(e) => setSelectedDeviceId(e.target.value)}
                className="h-7 max-w-[230px] rounded-md border border-subtle bg-surface-1 px-2 text-[11px] text-primary focus:border-accent-strong focus:outline-none disabled:opacity-60"
              >
                <option value="default">System Default Microphone</option>
                {audioDevices
                  .filter((d) => d.deviceId !== "default")
                  .map((d) => (
                    <option key={d.deviceId} value={d.deviceId}>
                      {d.label}
                    </option>
                  ))}
              </select>
            </div>

            <div className="flex items-center gap-1.5">
              <span className="font-medium text-secondary">Visibility:</span>
              <div className="inline-flex h-7 rounded-md border border-subtle bg-surface-1 p-0.5">
                <button
                  type="button"
                  disabled={isRecording || isFinalizing}
                  onClick={() => setIsPublic(false)}
                  title="Private: only you can view this meeting, transcript, and summary"
                  className={cn(
                    "inline-flex items-center gap-1 rounded px-2 text-[11px] font-medium transition-colors",
                    !isPublic ? "bg-accent-subtle text-accent-primary" : "text-tertiary hover:text-primary"
                  )}
                >
                  <Lock className="size-3" />
                  Private (Only me)
                </button>
                <button
                  type="button"
                  disabled={isRecording || isFinalizing}
                  onClick={() => setIsPublic(true)}
                  title="Public: everyone in this workspace can view this meeting"
                  className={cn(
                    "inline-flex items-center gap-1 rounded px-2 text-[11px] font-medium transition-colors",
                    isPublic ? "bg-accent-subtle text-accent-primary" : "text-tertiary hover:text-primary"
                  )}
                >
                  <Globe className="size-3" />
                  Public (Workspace)
                </button>
              </div>
            </div>
          </div>

          <span className="text-tertiary">
            {audioMode === "room_mic"
              ? "No screen share needed: records your voice + external/system speakers."
              : "Headphones mode: Chrome will ask you to pick the Meet/Teams/Zoom tab with 'Share audio'."}
          </span>
        </div>

        {/* Whisper download / transcription progress banner */}
        {whisperProgress && whisperProgress.status === "loading" && (
          <div className="mt-3 flex items-center gap-3 rounded-lg border border-accent-subtle bg-accent-subtle/40 px-3 py-2 text-[11px] text-primary">
            <Loader2 className="size-3.5 shrink-0 animate-spin text-accent-primary" />
            <div className="flex-1">
              <div className="flex items-center justify-between">
                <span className="font-medium">{whisperProgress.message}</span>
                {typeof whisperProgress.progress === "number" && <span>{whisperProgress.progress}%</span>}
              </div>
              <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-surface-2">
                <div
                  className="h-full bg-accent-primary transition-all duration-200"
                  style={{ width: `${whisperProgress.progress ?? 10}%` }}
                />
              </div>
            </div>
          </div>
        )}

        {/* Action bar OR Active Recording Live Console */}
        {!isRecording && !isFinalizing ? (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-subtle pt-4">
            <label className="text-xs flex cursor-pointer items-center gap-2 text-secondary">
              <input
                type="checkbox"
                checked={autoCreateTickets}
                onChange={(e) => setAutoCreateTickets(e.target.checked)}
                className="accent-accent-primary size-3.5"
              />
              <span>Automatically create Plane tickets as soon as the meeting ends</span>
            </label>

            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept="audio/*,video/webm,video/mp4"
                onChange={(e) => void handleUploadAudioFile(e)}
                className="hidden"
              />
              <button
                type="button"
                disabled={isUploadingAudio}
                onClick={() => fileInputRef.current?.click()}
                className="text-xs inline-flex h-9 items-center gap-1.5 rounded-lg border border-subtle bg-surface-1 px-3 font-medium text-primary hover:bg-surface-2 disabled:opacity-50"
              >
                {isUploadingAudio ? <Loader2 className="size-3.5 animate-spin" /> : <Upload className="size-3.5" />}
                {isUploadingAudio ? uploadStage || "Transcribing..." : "Upload audio"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setPasteTitle(meetingTitle);
                  setPasteModalOpen(true);
                }}
                className="text-xs inline-flex h-9 items-center gap-1.5 rounded-lg border border-subtle bg-surface-1 px-3 font-medium text-primary hover:bg-surface-2"
              >
                <FileText className="size-3.5" />
                Paste / Dictate transcript
              </button>
              <button
                type="button"
                onClick={() => void handleStartRecording()}
                className="text-xs shadow-xs inline-flex h-9 items-center gap-2 rounded-lg bg-accent-primary px-4 font-semibold text-on-color transition-colors hover:bg-accent-primary-hover"
              >
                <Mic className="size-4" />
                Start Recording
              </button>
            </div>
          </div>
        ) : (
          <div className="mt-4 flex flex-col gap-3 rounded-xl border border-accent-strong/40 bg-surface-2/50 p-4">
            {/* Live controls + waveform */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <span className="text-xs inline-flex items-center gap-1.5 rounded-full bg-danger-primary px-2.5 py-1 font-semibold text-on-color">
                  <span className={cn("size-2 rounded-full bg-white", !isPaused && !isFinalizing && "animate-ping")} />
                  {isFinalizing ? "Processing..." : isPaused ? "Paused" : "Recording"}
                </span>
                <span className="font-mono text-sm font-semibold text-primary">{formatDuration(elapsedSeconds)}</span>
                <span className="rounded bg-accent-subtle px-2 py-0.5 text-[10px] font-semibold text-accent-primary">
                  {tabCaptured ? "Tab + Mic" : "Mic + Speakers"}
                </span>
                {chunksUploaded > 0 && (
                  <span className="text-[11px] text-tertiary">{chunksUploaded} Whisper chunk(s) synced</span>
                )}
              </div>

              {/* Animated real-time waveform */}
              <div className="flex h-8 items-center gap-1">
                {WAVE_BAR_KEYS.map((key, idx) => {
                  const weight = 0.35 + Math.sin(idx * 0.7 + elapsedSeconds) * 0.35 + 0.3;
                  const pct = isPaused || isFinalizing ? 15 : Math.max(15, Math.min(100, audioLevel * 100 * weight));
                  return (
                    <span
                      key={key}
                      className="w-1 rounded-full bg-accent-primary transition-all duration-75"
                      style={{ height: `${pct}%` }}
                    />
                  );
                })}
              </div>

              <div className="flex items-center gap-2">
                {!isFinalizing && (
                  <button
                    type="button"
                    onClick={handleTogglePause}
                    className="text-xs inline-flex h-8 items-center gap-1.5 rounded-lg border border-subtle bg-surface-1 px-3 font-medium text-primary hover:bg-surface-2"
                  >
                    {isPaused ? <Play className="size-3.5" /> : <Pause className="size-3.5" />}
                    {isPaused ? "Resume" : "Pause"}
                  </button>
                )}
                <button
                  type="button"
                  disabled={isFinalizing}
                  onClick={() => void handleStopAndFinalize()}
                  className="text-xs shadow-xs inline-flex h-8 items-center gap-1.5 rounded-lg bg-danger-primary px-3.5 font-semibold text-on-color hover:opacity-90 disabled:opacity-60"
                >
                  {isFinalizing ? <Loader2 className="size-3.5 animate-spin" /> : <Square className="size-3.5" />}
                  {isFinalizing ? finalizeStage || "Processing..." : "End Meeting & Generate Tickets"}
                </button>
              </div>
            </div>

            {/* Live transcript preview + optional quick notes */}
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div className="rounded-lg border border-subtle bg-surface-1 p-3">
                <div className="mb-1 flex items-center justify-between gap-2">
                  <p className="text-[11px] font-semibold text-secondary">Live Transcript</p>
                  <div className="flex items-center gap-1.5">
                    {liveProvider && (
                      <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-medium text-tertiary">
                        {liveProvider === "local_whisper" || liveProvider === "whisper"
                          ? "Whisper verified"
                          : "Instant preview (Whisper refines every 15s & on stop)"}
                      </span>
                    )}
                    {(liveTranscript || liveInterim) && (
                      <button
                        type="button"
                        onClick={handleCopyLiveTranscript}
                        title="Copy transcript so far"
                        className="rounded p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
                      >
                        <Copy className="size-3" />
                      </button>
                    )}
                  </div>
                </div>
                <div className="text-xs max-h-28 overflow-y-auto leading-relaxed text-primary">
                  {liveTranscript || liveInterim ? (
                    <>
                      <span>{liveTranscript}</span>
                      {liveInterim && <span className="text-tertiary"> {liveInterim}</span>}
                    </>
                  ) : (
                    <span className="text-tertiary">
                      Recording room audio (mic + speakers). Whisper transcribes in rolling 15-second passes and runs a
                      clean full pass when you hit End Meeting.
                    </span>
                  )}
                </div>
              </div>
              <div className="rounded-lg border border-subtle bg-surface-1 p-3">
                <label htmlFor="live-notes-textarea" className="mb-1 block text-[11px] font-semibold text-secondary">
                  Quick Notes / Wispr Flow Dictation (merged into summary)
                </label>
                <textarea
                  id="live-notes-textarea"
                  rows={3}
                  value={manualNotes}
                  onChange={(e) => setManualNotes(e.target.value)}
                  placeholder="Jot key decisions or dictate extra notes here during the call..."
                  className="text-xs w-full resize-none bg-transparent text-primary placeholder:text-placeholder focus:outline-none"
                />
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Past Meetings List */}
      <section className="flex flex-col gap-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <h2 className="text-lg font-semibold text-primary">Recorded Meetings</h2>
            <span className="text-xs rounded-full bg-surface-2 px-2.5 py-0.5 font-medium text-secondary">
              {filteredMeetings.length}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex h-8 rounded-md border border-subtle bg-surface-2/60 p-0.5 text-[11px]">
              {(
                [
                  { id: "", label: "All" },
                  { id: "private", label: "Private" },
                  { id: "public", label: "Public" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id || "all"}
                  type="button"
                  onClick={() => setVisibilityFilter(opt.id)}
                  className={cn(
                    "rounded px-2.5 font-medium transition-colors",
                    visibilityFilter === opt.id
                      ? "shadow-xs bg-surface-1 text-primary"
                      : "text-tertiary hover:text-primary"
                  )}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-tertiary" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search transcripts & summaries..."
                className="text-xs h-8 w-56 rounded-md border border-subtle bg-surface-1 pr-3 pl-8 text-primary focus:border-accent-strong focus:outline-none"
              />
            </div>
            <select
              value={projectFilter}
              onChange={(e) => setProjectFilter(e.target.value)}
              className="text-xs h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none"
            >
              <option value="">All projects</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.identifier} - {p.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {isLoading ? (
          <div className="flex flex-col gap-2.5">
            {[1, 2, 3].map((k) => (
              <div key={k} className="h-24 animate-pulse rounded-xl border border-subtle bg-surface-2/60" />
            ))}
          </div>
        ) : filteredMeetings.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-subtle bg-surface-2/30 px-6 py-14 text-center">
            <Mic className="mb-2.5 size-8 text-tertiary" />
            <h3 className="text-sm font-semibold text-primary">No meetings recorded yet</h3>
            <p className="text-xs mt-1 max-w-md text-tertiary">
              Hit <strong>Start Recording</strong> above when your next meeting begins, upload an audio file, or paste a
              transcript to see Plane summarize it and generate ready-to-ship tickets.
            </p>
          </div>
        ) : (
          <div className="flex flex-col gap-2.5">
            {filteredMeetings.map((m) => (
              <div
                key={m.id}
                role="presentation"
                onClick={() => navigate(`/${workspaceSlug}/meetings/${m.id}`)}
                className="group hover:shadow-xs flex cursor-pointer items-start justify-between gap-4 rounded-xl border border-subtle bg-surface-1 p-4 transition-all hover:border-strong"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm truncate font-semibold text-primary group-hover:text-accent-primary">
                      {m.title}
                    </h3>
                    {m.project_identifier && (
                      <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold text-secondary">
                        {m.project_identifier}
                      </span>
                    )}
                    {m.board_name && (
                      <span className="inline-flex items-center gap-1 rounded bg-accent-subtle px-1.5 py-0.5 text-[10px] font-medium text-accent-primary">
                        <Shapes className="size-2.5" />
                        {m.board_name}
                      </span>
                    )}
                    <span
                      className={cn(
                        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium",
                        m.is_public ? "bg-success-subtle text-success-primary" : "bg-surface-2 text-secondary"
                      )}
                      title={m.is_public ? "Visible to everyone in this workspace" : "Private: only visible to you"}
                    >
                      {m.is_public ? <Globe className="size-2.5" /> : <Lock className="size-2.5" />}
                      {m.is_public ? "Public" : "Private"}
                    </span>
                    <span className="rounded-full bg-surface-2 px-2 py-0.5 text-[10px] font-medium text-tertiary capitalize">
                      {m.status}
                    </span>
                  </div>

                  {m.summary && <p className="text-xs mt-1.5 line-clamp-2 text-secondary">{m.summary}</p>}

                  <div className="mt-2.5 flex flex-wrap items-center gap-3 text-[11px] text-tertiary">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="size-3" />
                      {formatDateTime(m.created_at)}
                      {m.duration_seconds > 0 ? ` (${formatDuration(m.duration_seconds)})` : ""}
                    </span>
                    <span className="inline-flex items-center gap-1 font-medium text-primary">
                      <Ticket className="size-3 text-accent-primary" />
                      {m.created_ticket_count} / {m.action_item_count} tickets created
                    </span>
                    {m.created_by_name && <span>By {m.created_by_name}</span>}
                  </div>
                </div>

                <button
                  type="button"
                  title="Delete meeting"
                  onClick={(e) => void handleDeleteMeeting(e, m)}
                  className="rounded-lg p-1.5 text-tertiary opacity-0 transition-opacity group-hover:opacity-100 hover:bg-surface-2 hover:text-danger-primary"
                >
                  <Trash2 className="size-4" />
                </button>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Paste / Dictate Transcript Modal */}
      {pasteModalOpen && (
        <div
          role="presentation"
          onClick={() => setPasteModalOpen(false)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setPasteModalOpen(false);
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
        >
          <form
            onSubmit={(e) => void handleSubmitPaste(e)}
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => e.stopPropagation()}
            className="shadow-2xl w-full max-w-2xl rounded-2xl border border-subtle bg-surface-1 p-5"
          >
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-primary">Paste or Dictate Meeting Transcript</h2>
                <p className="text-[11px] text-tertiary">
                  Paste any transcript (or dictate directly with Wispr Flow) and Plane will generate the summary and
                  detailed Plane tickets.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setPasteModalOpen(false)}
                className="rounded-lg p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
              >
                <X className="size-4" />
              </button>
            </div>

            <div className="flex flex-col gap-3">
              <div>
                <label htmlFor="paste-meeting-title" className="text-xs mb-1 block font-medium text-secondary">
                  Meeting title
                </label>
                <input
                  id="paste-meeting-title"
                  type="text"
                  value={pasteTitle}
                  onChange={(e) => setPasteTitle(e.target.value)}
                  placeholder="e.g. Weekly Engineering Standup"
                  className="text-sm h-9 w-full rounded-lg border border-subtle bg-surface-1 px-3 text-primary focus:border-accent-strong focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="paste-meeting-transcript" className="text-xs mb-1 block font-medium text-secondary">
                  Transcript
                </label>
                <textarea
                  id="paste-meeting-transcript"
                  required
                  rows={10}
                  value={pasteTranscript}
                  onChange={(e) => setPasteTranscript(e.target.value)}
                  placeholder="Paste full meeting notes or transcript here..."
                  className="text-xs w-full rounded-lg border border-subtle bg-surface-1 p-3 leading-relaxed text-primary focus:border-accent-strong focus:outline-none"
                />
              </div>
            </div>

            <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
              <div className="inline-flex items-center gap-1.5 text-[11px]">
                <span className="font-medium text-secondary">Visibility:</span>
                <button
                  type="button"
                  onClick={() => setIsPublic(false)}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-md border px-2 py-1 font-medium",
                    !isPublic
                      ? "border-accent-strong bg-accent-subtle text-accent-primary"
                      : "border-subtle text-tertiary hover:text-primary"
                  )}
                >
                  <Lock className="size-3" />
                  Private
                </button>
                <button
                  type="button"
                  onClick={() => setIsPublic(true)}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-md border px-2 py-1 font-medium",
                    isPublic
                      ? "border-accent-strong bg-accent-subtle text-accent-primary"
                      : "border-subtle text-tertiary hover:text-primary"
                  )}
                >
                  <Globe className="size-3" />
                  Public
                </button>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPasteModalOpen(false)}
                  className="text-xs rounded-lg border border-subtle px-3.5 py-2 font-medium text-secondary hover:bg-surface-2"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSubmittingPaste || !pasteTranscript.trim()}
                  className="text-xs inline-flex items-center gap-1.5 rounded-lg bg-accent-primary px-4 py-2 font-semibold text-on-color hover:bg-accent-primary-hover disabled:opacity-50"
                >
                  {isSubmittingPaste ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="size-3.5" />
                  )}
                  {isSubmittingPaste ? "Analyzing..." : "Summarize & Extract Tickets"}
                </button>
              </div>
            </div>
          </form>
        </div>
      )}
    </div>
  );
});
