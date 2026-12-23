/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
import { useNavigate } from "react-router";
import {
  ArrowDownToLine,
  ArrowLeft,
  ArrowUpToLine,
  Boxes,
  Check,
  Code2,
  Copy,
  Download,
  Frame,
  Globe,
  Grid,
  HelpCircle,
  Image as ImageIcon,
  Layers,
  LayoutGrid,
  Loader2,
  Lock,
  Map as MapIcon,
  Maximize2,
  Mic,
  Minus,
  PenTool,
  Pencil,
  Plus,
  RefreshCw,
  Shapes,
  Sparkles,
  Star,
  StickyNote,
  Ticket,
  Trash2,
  Unlock,
  X,
} from "lucide-react";
import { TOAST_TYPE, setToast } from "@plane/propel/toast";
import { cn } from "@plane/utils";
// services
import { boardService } from "@/services/board.service";
// types
import type {
  IArchNode,
  IBoardCanvasData,
  IBoardDetail,
  IBoardEdge,
  IBoardEmbeddedSnapshot,
  IBoardLinkedIssue,
  IBoardPoint,
  IBoardProjectStateOption,
  IBoardSummary,
  IBoardViewport,
  IEmbedNode,
  IFrameNode,
  ITicketNode,
  TAnchorSide,
  TBoardNode,
  TBoardRenderStyle,
  TBoardTool,
  TConnectorCurve,
  TPenStyle,
  TShapeKind,
  TStrokeStyle,
} from "../types";
import { autoLayoutArchitecture, computeAlignmentGuides } from "./arch-dsl";
import type { IAlignmentGuide } from "./arch-dsl";
import type { IArchGroupPreset, IArchIconSpec } from "./arch-icons";
import { ArchCodeAiDrawer, ArchLibraryDrawer } from "./arch-studio-panels";
import { CanvasEdges } from "./canvas-edges";
import { CanvasMinimap } from "./canvas-minimap";
import { CanvasNode } from "./canvas-node";
import type { TResizeHandle } from "./canvas-node";
import { LeftToolDock, SelectionFormattingBar } from "./canvas-toolbar";
import {
  buildFreehandPath,
  buildVariableWidthStrokePath,
  clampZoom,
  computeFitViewport,
  exportBoardToPng,
  exportBoardToSvg,
  findClosestAnchor,
  generateId,
  getAnchorPoint,
  isNodeInsideFrame,
  isPointNearDrawNode,
  rectsIntersect,
  screenToCanvas,
  snapValue,
} from "./canvas-utils";
import { EmbedDiagramModal } from "./embed-diagram-modal";
import { TicketPickerModal } from "./ticket-picker-modal";

interface HistorySnapshot {
  nodes: TBoardNode[];
  edges: IBoardEdge[];
}

type InteractionState =
  | { kind: "idle" }
  | {
      kind: "pan";
      pointerId: number;
      startClientX: number;
      startClientY: number;
      startVx: number;
      startVy: number;
      isRightButton?: boolean;
      moved?: boolean;
    }
  | {
      kind: "drag";
      pointerId: number;
      startCanvas: IBoardPoint;
      initialPositions: Map<string, { x: number; y: number }>;
      moved: boolean;
    }
  | {
      kind: "resize";
      pointerId: number;
      nodeId: string;
      handle: TResizeHandle;
      startCanvas: IBoardPoint;
      initialRect: { x: number; y: number; width: number; height: number };
    }
  | { kind: "marquee"; pointerId: number; startCanvas: IBoardPoint; currentCanvas: IBoardPoint }
  | {
      kind: "connect";
      pointerId: number;
      fromNodeId?: string;
      fromAnchor?: TAnchorSide;
      fromPoint: IBoardPoint;
      toPoint: IBoardPoint;
    }
  | { kind: "draw"; pointerId: number; points: IBoardPoint[]; penStyle: TPenStyle }
  | { kind: "erase"; pointerId: number; erasedAny: boolean };

interface ContextMenuState {
  screenX: number;
  screenY: number;
  canvasPoint: IBoardPoint;
  nodeId: string | null;
}

const MAX_HISTORY = 60;

interface BoardCanvasRootProps {
  workspaceSlug: string;
  boardId: string;
}

export const BoardCanvasRoot = observer(function BoardCanvasRoot({ workspaceSlug, boardId }: BoardCanvasRootProps) {
  const navigate = useNavigate();
  const containerRef = useRef<HTMLDivElement | null>(null);

  // Board metadata & server state
  const [board, setBoard] = useState<IBoardDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [titleDraft, setTitleDraft] = useState("");
  const [editingTitle, setEditingTitle] = useState(false);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "dirty">("saved");
  const [isUpdatingVisibility, setIsUpdatingVisibility] = useState(false);

  // Live hydrated Plane work items & embedded architecture boards
  const [linkedIssues, setLinkedIssues] = useState<Record<string, IBoardLinkedIssue>>({});
  const [projectStates, setProjectStates] = useState<Record<string, IBoardProjectStateOption[]>>({});
  const [embeddedBoards, setEmbeddedBoards] = useState<Record<string, IBoardEmbeddedSnapshot>>({});
  const [embedModalOpen, setEmbedModalOpen] = useState(false);
  const [isRefreshingIssues, setIsRefreshingIssues] = useState(false);

  // Canvas state
  const [nodes, setNodes] = useState<TBoardNode[]>([]);
  const [edges, setEdges] = useState<IBoardEdge[]>([]);
  const [viewport, setViewport] = useState<IBoardViewport>({ x: 0, y: 0, zoom: 1 });
  const [containerSize, setContainerSize] = useState({ width: 1200, height: 800 });

  // History
  const [past, setPast] = useState<HistorySnapshot[]>([]);
  const [future, setFuture] = useState<HistorySnapshot[]>([]);

  // Tool & UI state
  const [activeTool, setActiveTool] = useState<TBoardTool>("select");
  const [activeShapeKind, setActiveShapeKind] = useState<TShapeKind>("rounded");
  const [activeStickyColor, setActiveStickyColor] = useState("#FEF08A");
  const [activePenColor, setActivePenColor] = useState("#1E293B");
  const [activePenWidth, setActivePenWidth] = useState(3);
  const [activePenStyle, setActivePenStyle] = useState<TPenStyle>("pen");
  const [stylusAutoDraw, setStylusAutoDraw] = useState(true);
  const [selectedNodeIds, setSelectedNodeIds] = useState<Set<string>>(new Set());
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [editingNodeId, setEditingNodeId] = useState<string | null>(null);
  const [showGrid, setShowGrid] = useState(true);
  const [snapToGrid, setSnapToGrid] = useState(false);
  const [showMinimap, setShowMinimap] = useState(true);
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [framesMenuOpen, setFramesMenuOpen] = useState(false);
  const [spacePressed, setSpacePressed] = useState(false);
  const [contextMenu, setContextMenu] = useState<ContextMenuState | null>(null);

  // Architecture Studio (Eraser / Lucidchart / Excalidraw) state
  const [renderStyle, setRenderStyle] = useState<TBoardRenderStyle>("clean");
  const [archLibraryOpen, setArchLibraryOpen] = useState(false);
  const [codeAiOpen, setCodeAiOpen] = useState(false);
  const [isGeneratingArch, setIsGeneratingArch] = useState(false);
  const [defaultEdgeCurve, setDefaultEdgeCurve] = useState<TConnectorCurve>("elbow");
  const [defaultEdgeStrokeStyle, setDefaultEdgeStrokeStyle] = useState<TStrokeStyle>("solid");
  const [alignmentGuides, setAlignmentGuides] = useState<IAlignmentGuide[]>([]);
  const archDropOffsetRef = useRef(0);

  // Ticket modal & sticky-to-ticket conversion
  const [ticketModalOpen, setTicketModalOpen] = useState(false);
  const [ticketModalTab, setTicketModalTab] = useState<"link" | "create">("link");
  const [convertingNode, setConvertingNode] = useState<TBoardNode | null>(null);
  const [pendingTicketDropPoint, setPendingTicketDropPoint] = useState<IBoardPoint | null>(null);

  // Clipboard & interaction refs
  const clipboardRef = useRef<TBoardNode[]>([]);
  const suppressNextContextMenuRef = useRef(false);
  const [interaction, setInteraction] = useState<InteractionState>({ kind: "idle" });
  const interactionRef = useRef<InteractionState>({ kind: "idle" });
  const updateInteraction = (next: InteractionState) => {
    interactionRef.current = next;
    setInteraction(next);
  };

  // Multi-touch pinch-to-zoom & pan tracking (for iPad / tablets)
  const activeTouchesRef = useRef<Map<number, { x: number; y: number }>>(new Map());
  const pinchStartRef = useRef<{
    dist: number;
    midX: number;
    midY: number;
    viewport: IBoardViewport;
  } | null>(null);

  // Refs to latest state for autosave & pointer listeners
  const nodesRef = useRef(nodes);
  const edgesRef = useRef(edges);
  const viewportRef = useRef(viewport);
  const renderStyleRef = useRef(renderStyle);
  const hydratedRef = useRef(false);
  const saveTimerRef = useRef<number | null>(null);

  nodesRef.current = nodes;
  edgesRef.current = edges;
  viewportRef.current = viewport;
  renderStyleRef.current = renderStyle;

  // Measure container (must re-run after isLoading flips to false so containerRef.current exists)
  useEffect(() => {
    if (isLoading) return;
    const el = containerRef.current;
    if (!el) return;
    const updateSize = () => setContainerSize({ width: el.clientWidth, height: el.clientHeight });
    updateSize();
    const ro = new ResizeObserver(updateSize);
    ro.observe(el);
    return () => ro.disconnect();
  }, [isLoading]);

  // Load board from backend
  useEffect(() => {
    let cancelled = false;
    hydratedRef.current = false;
    setIsLoading(true);
    const loadBoard = async () => {
      try {
        const res = await boardService.getBoard(workspaceSlug, boardId);
        if (cancelled) return;
        setBoard(res);
        setTitleDraft(res.name);
        const loadedNodes = Array.isArray(res.data?.nodes) ? res.data.nodes : [];
        const loadedEdges = Array.isArray(res.data?.edges) ? res.data.edges : [];
        setNodes(loadedNodes);
        setEdges(loadedEdges);
        setRenderStyle(res.data?.renderStyle === "sketch" ? "sketch" : "clean");
        setLinkedIssues(res.linked_issues || {});
        setProjectStates(res.project_states || {});
        setEmbeddedBoards(res.embedded_boards || {});
        if (res.data?.viewport && typeof res.data.viewport.zoom === "number") {
          setViewport(res.data.viewport);
        } else if (loadedNodes.length > 0 && containerRef.current) {
          setViewport(
            computeFitViewport(loadedNodes, containerRef.current.clientWidth, containerRef.current.clientHeight)
          );
        } else {
          setViewport({ x: 0, y: 0, zoom: 1 });
        }
        setPast([]);
        setFuture([]);
        setSaveState("saved");
        window.setTimeout(() => {
          hydratedRef.current = true;
        }, 50);
      } catch {
        if (!cancelled) {
          setToast({ type: TOAST_TYPE.ERROR, title: "Board not found" });
          navigate(`/${workspaceSlug}/boards`);
        }
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    };
    void loadBoard();
    return () => {
      cancelled = true;
    };
  }, [workspaceSlug, boardId, navigate]);

  // Debounced autosave
  const persistCanvas = useCallback(
    async (data: IBoardCanvasData) => {
      setSaveState("saving");
      try {
        await boardService.updateBoard(workspaceSlug, boardId, { data });
        setSaveState("saved");
      } catch {
        setSaveState("dirty");
      }
    },
    [workspaceSlug, boardId]
  );

  const scheduleSave = useCallback(() => {
    if (!hydratedRef.current) return;
    setSaveState("dirty");
    if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => {
      void persistCanvas({
        version: 1,
        nodes: nodesRef.current,
        edges: edgesRef.current,
        viewport: viewportRef.current,
        renderStyle: renderStyleRef.current,
      });
    }, 850);
  }, [persistCanvas]);

  useEffect(() => {
    return () => {
      if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    };
  }, []);

  // History helper: call BEFORE mutating nodes/edges
  const pushHistory = useCallback(() => {
    const snap: HistorySnapshot = {
      nodes: structuredClone(nodesRef.current),
      edges: structuredClone(edgesRef.current),
    };
    setPast((prev) => [...prev.slice(-(MAX_HISTORY - 1)), snap]);
    setFuture([]);
  }, []);

  const commitChange = useCallback(
    (nextNodes: TBoardNode[], nextEdges: IBoardEdge[], recordHistory = true) => {
      if (recordHistory) pushHistory();
      setNodes(nextNodes);
      setEdges(nextEdges);
      nodesRef.current = nextNodes;
      edgesRef.current = nextEdges;
      scheduleSave();
    },
    [pushHistory, scheduleSave]
  );

  const handleUndo = useCallback(() => {
    setPast((prev) => {
      if (prev.length === 0) return prev;
      const previous = prev[prev.length - 1];
      setFuture((f) => [
        { nodes: structuredClone(nodesRef.current), edges: structuredClone(edgesRef.current) },
        ...f.slice(0, MAX_HISTORY - 1),
      ]);
      setNodes(previous.nodes);
      setEdges(previous.edges);
      nodesRef.current = previous.nodes;
      edgesRef.current = previous.edges;
      setSelectedNodeIds(new Set());
      setSelectedEdgeId(null);
      scheduleSave();
      return prev.slice(0, -1);
    });
  }, [scheduleSave]);

  const handleRedo = useCallback(() => {
    setFuture((prev) => {
      if (prev.length === 0) return prev;
      const next = prev[0];
      setPast((p) => [
        ...p.slice(-(MAX_HISTORY - 1)),
        { nodes: structuredClone(nodesRef.current), edges: structuredClone(edgesRef.current) },
      ]);
      setNodes(next.nodes);
      setEdges(next.edges);
      nodesRef.current = next.nodes;
      edgesRef.current = next.edges;
      setSelectedNodeIds(new Set());
      setSelectedEdgeId(null);
      scheduleSave();
      return prev.slice(1);
    });
  }, [scheduleSave]);

  // Derived selections
  const selectedNodes = useMemo(() => nodes.filter((n) => selectedNodeIds.has(n.id)), [nodes, selectedNodeIds]);
  const selectedEdge = useMemo(
    () => (selectedEdgeId ? (edges.find((e) => e.id === selectedEdgeId) ?? null) : null),
    [edges, selectedEdgeId]
  );
  const frames = useMemo(() => nodes.filter((n) => n.type === "frame"), [nodes]);
  const existingIssueIds = useMemo(() => {
    const ids = new Set<string>();
    for (const n of nodes) {
      if (n.type === "ticket") ids.add(n.issueId);
    }
    return ids;
  }, [nodes]);

  const maxZIndex = useMemo(() => {
    let max = 2;
    for (const n of nodes) {
      if (n.type !== "frame" && (n.zIndex ?? 2) > max) max = n.zIndex ?? 2;
    }
    return max;
  }, [nodes]);

  // Viewport actions
  const handleFitToScreen = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    setViewport(computeFitViewport(nodesRef.current, el.clientWidth, el.clientHeight));
  }, []);

  const handleZoomBy = useCallback((factor: number) => {
    const el = containerRef.current;
    if (!el) return;
    const cx = el.clientWidth / 2;
    const cy = el.clientHeight / 2;
    setViewport((prev) => {
      const nextZoom = clampZoom(prev.zoom * factor);
      const ratio = nextZoom / prev.zoom;
      return {
        x: cx - (cx - prev.x) * ratio,
        y: cy - (cy - prev.y) * ratio,
        zoom: nextZoom,
      };
    });
  }, []);

  const handleJumpToFrame = (frame: TBoardNode) => {
    const el = containerRef.current;
    if (!el) return;
    setViewport(computeFitViewport([frame], el.clientWidth, el.clientHeight, 80));
    setSelectedNodeIds(new Set([frame.id]));
    setFramesMenuOpen(false);
  };

  // Native wheel handler for buttery trackpad pan + pinch/Ctrl zoom toward cursor
  // Must depend on isLoading so it binds once the canvas container mounts after loading finishes
  useEffect(() => {
    if (isLoading) return;
    const el = containerRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) {
        const zoomFactor = Math.exp(-e.deltaY * 0.008);
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        setViewport((prev) => {
          const nextZoom = clampZoom(prev.zoom * zoomFactor);
          const ratio = nextZoom / prev.zoom;
          return {
            x: mx - (mx - prev.x) * ratio,
            y: my - (my - prev.y) * ratio,
            zoom: nextZoom,
          };
        });
      } else {
        setViewport((prev) => ({
          ...prev,
          x: prev.x - e.deltaX,
          y: prev.y - e.deltaY,
        }));
      }
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [isLoading]);

  // Delete / Duplicate / Layering
  const handleDeleteSelection = useCallback(() => {
    if (selectedEdgeId) {
      commitChange(
        nodesRef.current,
        edgesRef.current.filter((e) => e.id !== selectedEdgeId)
      );
      setSelectedEdgeId(null);
      return;
    }
    if (selectedNodeIds.size === 0) return;
    const removable = new Set(nodesRef.current.filter((n) => selectedNodeIds.has(n.id) && !n.locked).map((n) => n.id));
    if (removable.size === 0) return;
    const nextNodes = nodesRef.current.filter((n) => !removable.has(n.id));
    const nextEdges = edgesRef.current.filter(
      (e) => (!e.fromNodeId || !removable.has(e.fromNodeId)) && (!e.toNodeId || !removable.has(e.toNodeId))
    );
    commitChange(nextNodes, nextEdges);
    setSelectedNodeIds(new Set());
  }, [selectedEdgeId, selectedNodeIds, commitChange]);

  const handleDuplicateSelection = useCallback(() => {
    const toClone = nodesRef.current.filter((n) => selectedNodeIds.has(n.id));
    if (toClone.length === 0) return;
    let z = maxZIndex + 1;
    const clones = toClone.map((n) =>
      Object.assign(structuredClone(n), {
        id: generateId(n.type),
        x: n.x + 28,
        y: n.y + 28,
        locked: false,
        zIndex: n.type === "frame" ? 0 : z++,
      })
    );
    commitChange([...nodesRef.current, ...clones], edgesRef.current);
    setSelectedNodeIds(new Set(clones.map((c) => c.id)));
  }, [selectedNodeIds, maxZIndex, commitChange]);

  const handleUpdateSelectedNodes = useCallback(
    (patch: Partial<TBoardNode>) => {
      if (selectedNodeIds.size === 0) return;
      const nextNodes = nodesRef.current.map((n) =>
        selectedNodeIds.has(n.id) ? ({ ...n, ...patch } as TBoardNode) : n
      );
      commitChange(nextNodes, edgesRef.current);
    },
    [selectedNodeIds, commitChange]
  );

  const handleUpdateEdge = useCallback(
    (edgeId: string, patch: Partial<IBoardEdge>) => {
      const nextEdges = edgesRef.current.map((e) => (e.id === edgeId ? { ...e, ...patch } : e));
      commitChange(nodesRef.current, nextEdges);
    },
    [commitChange]
  );

  const handleBringForward = useCallback(() => {
    if (selectedNodeIds.size === 0) return;
    let z = maxZIndex + 1;
    const nextNodes = nodesRef.current.map((n) =>
      selectedNodeIds.has(n.id) && n.type !== "frame" ? { ...n, zIndex: z++ } : n
    );
    commitChange(nextNodes, edgesRef.current);
  }, [selectedNodeIds, maxZIndex, commitChange]);

  const handleSendBackward = useCallback(() => {
    if (selectedNodeIds.size === 0) return;
    const nextNodes = nodesRef.current.map((n) =>
      selectedNodeIds.has(n.id) && n.type !== "frame" ? { ...n, zIndex: 1 } : n
    );
    commitChange(nextNodes, edgesRef.current);
  }, [selectedNodeIds, commitChange]);

  // Keyboard shortcuts (Miro-style)
  useEffect(() => {
    const isTypingTarget = (target: EventTarget | null) => {
      if (!(target instanceof HTMLElement)) return false;
      const tag = target.tagName;
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.code === "Space" && !isTypingTarget(e.target)) {
        e.preventDefault();
        setSpacePressed(true);
        return;
      }
      if (isTypingTarget(e.target) || ticketModalOpen) return;

      const meta = e.metaKey || e.ctrlKey;
      if (meta && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) handleRedo();
        else handleUndo();
        return;
      }
      if (meta && e.key.toLowerCase() === "d") {
        e.preventDefault();
        handleDuplicateSelection();
        return;
      }
      if (meta && e.key.toLowerCase() === "c") {
        const picked = nodesRef.current.filter((n) => selectedNodeIds.has(n.id));
        if (picked.length > 0) clipboardRef.current = structuredClone(picked);
        return;
      }
      if (meta && e.key.toLowerCase() === "v") {
        if (clipboardRef.current.length > 0) {
          e.preventDefault();
          const clones = clipboardRef.current.map((n) => ({
            ...structuredClone(n),
            id: generateId(n.type),
            x: n.x + 36,
            y: n.y + 36,
            locked: false,
          }));
          clipboardRef.current = clones;
          commitChange([...nodesRef.current, ...clones], edgesRef.current);
          setSelectedNodeIds(new Set(clones.map((c) => c.id)));
        }
        return;
      }
      if (meta && e.key.toLowerCase() === "a") {
        e.preventDefault();
        setSelectedNodeIds(new Set(nodesRef.current.map((n) => n.id)));
        setSelectedEdgeId(null);
        return;
      }

      if (e.key === "Backspace" || e.key === "Delete") {
        e.preventDefault();
        handleDeleteSelection();
        return;
      }
      if (e.key === "Escape") {
        setSelectedNodeIds(new Set());
        setSelectedEdgeId(null);
        setEditingNodeId(null);
        setContextMenu(null);
        setActiveTool("select");
        setShowShortcuts(false);
        return;
      }

      switch (e.key.toLowerCase()) {
        case "v":
          setActiveTool("select");
          break;
        case "h":
          setActiveTool("hand");
          break;
        case "n":
          setActiveTool("sticky");
          break;
        case "s":
          setActiveTool("shape");
          break;
        case "t":
          setActiveTool("text");
          break;
        case "l":
          setActiveTool("connector");
          break;
        case "f":
          setActiveTool("frame");
          break;
        case "p":
          setActiveTool("draw");
          break;
        case "e":
          setActiveTool("eraser");
          break;
        case "i":
          setConvertingNode(null);
          setPendingTicketDropPoint(null);
          setTicketModalTab("link");
          setTicketModalOpen(true);
          break;
        case "0":
          handleFitToScreen();
          break;
        case "?":
          setShowShortcuts((v) => !v);
          break;
      }
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (e.code === "Space") setSpacePressed(false);
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, [
    ticketModalOpen,
    selectedNodeIds,
    handleUndo,
    handleRedo,
    handleDuplicateSelection,
    handleDeleteSelection,
    handleFitToScreen,
    commitChange,
  ]);

  // Spawn a new element at canvas point
  const createNodeAt = (tool: TBoardTool, pt: IBoardPoint) => {
    const x = snapValue(pt.x, snapToGrid);
    const y = snapValue(pt.y, snapToGrid);
    let node: TBoardNode | null = null;
    if (tool === "sticky") {
      node = {
        id: generateId("sticky"),
        type: "sticky",
        x: x - 90,
        y: y - 90,
        width: 180,
        height: 180,
        fill: activeStickyColor,
        text: "",
        fontSize: 14,
        zIndex: maxZIndex + 1,
      };
    } else if (tool === "shape") {
      node = {
        id: generateId("shape"),
        type: "shape",
        shapeKind: activeShapeKind,
        x: x - 95,
        y: y - 48,
        width: activeShapeKind === "diamond" ? 150 : 190,
        height: activeShapeKind === "diamond" ? 120 : 96,
        fill: "#EFF6FF",
        stroke: "#3B82F6",
        strokeWidth: 2,
        strokeStyle: "solid",
        text: "",
        fontSize: 14,
        fontWeight: "semibold",
        zIndex: maxZIndex + 1,
      };
    } else if (tool === "text") {
      node = {
        id: generateId("text"),
        type: "text",
        x,
        y: y - 16,
        width: 240,
        height: 48,
        text: "",
        fontSize: 22,
        fontWeight: "semibold",
        zIndex: maxZIndex + 1,
      };
    } else if (tool === "frame") {
      node = {
        id: generateId("frame"),
        type: "frame",
        x: x - 240,
        y: y - 180,
        width: 480,
        height: 360,
        title: `Frame ${frames.length + 1}`,
        fill: "#F8FAFC",
        stroke: "#CBD5E1",
        zIndex: 0,
      };
    }
    if (!node) return;
    commitChange([...nodesRef.current, node], edgesRef.current);
    setSelectedNodeIds(new Set([node.id]));
    setSelectedEdgeId(null);
    setActiveTool("select");
    if (node.type === "sticky" || node.type === "text" || node.type === "shape") {
      setEditingNodeId(node.id);
    }
  };

  // Erase any freehand draw strokes touching the canvas point
  const eraseAtPoint = useCallback(
    (pt: IBoardPoint, alreadyRecorded: boolean): boolean => {
      const hitIds = new Set<string>();
      for (const n of nodesRef.current) {
        if (!n.locked && isPointNearDrawNode(pt, n, 14 / Math.max(0.4, viewportRef.current.zoom))) {
          hitIds.add(n.id);
        }
      }
      if (hitIds.size === 0) return false;
      if (!alreadyRecorded) pushHistory();
      const nextNodes = nodesRef.current.filter((n) => !hitIds.has(n.id));
      setNodes(nextNodes);
      nodesRef.current = nextNodes;
      scheduleSave();
      return true;
    },
    [pushHistory, scheduleSave]
  );

  // Pointer down on canvas background (mouse, touch, and Apple Pencil / stylus)
  const handleCanvasPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = containerRef.current;
    if (!el) return;
    setFramesMenuOpen(false);
    setContextMenu(null);
    setEditingNodeId(null);

    // Track multi-touch pointers for iPad two-finger pan & pinch zoom
    if (e.pointerType === "touch") {
      activeTouchesRef.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (activeTouchesRef.current.size === 2) {
        const pts = Array.from(activeTouchesRef.current.values());
        pinchStartRef.current = {
          dist: Math.max(1, Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y)),
          midX: (pts[0].x + pts[1].x) / 2,
          midY: (pts[0].y + pts[1].y) / 2,
          viewport: { ...viewportRef.current },
        };
        updateInteraction({ kind: "idle" });
        return;
      }
    }

    const rect = el.getBoundingClientRect();
    const isStylus = e.pointerType === "pen";
    const pressure = isStylus && e.pressure > 0 ? e.pressure : undefined;
    const canvasPt: IBoardPoint = {
      ...screenToCanvas(e.clientX, e.clientY, rect, viewport),
      ...(pressure !== undefined ? { p: pressure } : {}),
    };

    // Stylus eraser button (e.g. Surface Pen tail / Wacom eraser) or Eraser tool
    if (activeTool === "eraser" || (isStylus && e.button === 5)) {
      const hit = eraseAtPoint(canvasPt, false);
      updateInteraction({ kind: "erase", pointerId: e.pointerId, erasedAny: hit });
      return;
    }

    // Apple Pencil / stylus auto-ink (palm rejection: stylus writes directly!)
    if (activeTool === "draw" || (isStylus && stylusAutoDraw)) {
      if (e.button === 0 || isStylus) {
        updateInteraction({
          kind: "draw",
          pointerId: e.pointerId,
          points: [canvasPt],
          penStyle: activePenStyle,
        });
        return;
      }
    }

    // Middle mouse, right-click drag (Miro pan), Space+drag, or Hand tool -> Pan
    if (e.button === 1 || e.button === 2 || spacePressed || activeTool === "hand") {
      updateInteraction({
        kind: "pan",
        pointerId: e.pointerId,
        startClientX: e.clientX,
        startClientY: e.clientY,
        startVx: viewportRef.current.x,
        startVy: viewportRef.current.y,
        isRightButton: e.button === 2,
        moved: false,
      });
      return;
    }

    if (e.button !== 0) return;

    if (activeTool === "sticky" || activeTool === "shape" || activeTool === "text" || activeTool === "frame") {
      createNodeAt(activeTool, canvasPt);
      return;
    }

    if (activeTool === "connector") {
      updateInteraction({
        kind: "connect",
        pointerId: e.pointerId,
        fromPoint: canvasPt,
        toPoint: canvasPt,
      });
      return;
    }

    // Single-finger touch drag on empty canvas pans naturally on iPad/tablet when Apple Pencil is used for writing
    if (e.pointerType === "touch") {
      setSelectedNodeIds(new Set());
      setSelectedEdgeId(null);
      updateInteraction({
        kind: "pan",
        pointerId: e.pointerId,
        startClientX: e.clientX,
        startClientY: e.clientY,
        startVx: viewport.x,
        startVy: viewport.y,
      });
      return;
    }

    // Mouse: clear selection & start marquee box selection
    setSelectedNodeIds(new Set());
    setSelectedEdgeId(null);
    updateInteraction({
      kind: "marquee",
      pointerId: e.pointerId,
      startCanvas: canvasPt,
      currentCanvas: canvasPt,
    });
  };

  // Pointer down on a node
  const handleNodePointerDown = (e: React.PointerEvent, node: TBoardNode) => {
    const isStylus = e.pointerType === "pen";
    // Let pen/eraser/hand/space/middle/right-drag (and sticky/shape/text placement over locked/backdrop nodes) pass straight through
    if (
      spacePressed ||
      activeTool === "hand" ||
      activeTool === "draw" ||
      activeTool === "eraser" ||
      (isStylus && stylusAutoDraw) ||
      ((activeTool === "sticky" || activeTool === "shape" || activeTool === "text") &&
        (node.locked || node.type === "frame" || node.type === "embed")) ||
      e.button === 1 ||
      e.button === 2
    ) {
      return;
    }

    e.stopPropagation();
    setContextMenu(null);

    const el = containerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const canvasPt = screenToCanvas(e.clientX, e.clientY, rect, viewport);

    if (activeTool === "connector") {
      const side = findClosestAnchor(node, canvasPt);
      const fromPt = getAnchorPoint(node, side);
      updateInteraction({
        kind: "connect",
        pointerId: e.pointerId,
        fromNodeId: node.id,
        fromAnchor: side,
        fromPoint: fromPt,
        toPoint: canvasPt,
      });
      return;
    }

    if (editingNodeId && editingNodeId !== node.id) {
      setEditingNodeId(null);
    }

    let nextSelected = new Set(selectedNodeIds);
    if (e.shiftKey) {
      if (nextSelected.has(node.id)) nextSelected.delete(node.id);
      else nextSelected.add(node.id);
    } else if (!nextSelected.has(node.id)) {
      nextSelected = new Set([node.id]);
    }
    setSelectedNodeIds(nextSelected);
    setSelectedEdgeId(null);

    if (node.locked || e.button !== 0) return;

    // Collect nodes to move (including children inside any selected Frame!)
    const movingIds = new Set<string>();
    for (const id of nextSelected) {
      const candidate = nodesRef.current.find((n) => n.id === id);
      if (!candidate || candidate.locked) continue;
      movingIds.add(candidate.id);
      if (candidate.type === "frame") {
        for (const child of nodesRef.current) {
          if (!child.locked && isNodeInsideFrame(child, candidate)) {
            movingIds.add(child.id);
          }
        }
      }
    }

    const initialPositions = new Map<string, { x: number; y: number }>();
    for (const n of nodesRef.current) {
      if (movingIds.has(n.id)) initialPositions.set(n.id, { x: n.x, y: n.y });
    }

    updateInteraction({
      kind: "drag",
      pointerId: e.pointerId,
      startCanvas: canvasPt,
      initialPositions,
      moved: false,
    });
  };

  // Pointer down on resize handle
  const handleResizePointerDown = (e: React.PointerEvent, node: TBoardNode, handle: TResizeHandle) => {
    const el = containerRef.current;
    if (!el || node.locked) return;
    const rect = el.getBoundingClientRect();
    const canvasPt = screenToCanvas(e.clientX, e.clientY, rect, viewport);
    pushHistory();
    updateInteraction({
      kind: "resize",
      pointerId: e.pointerId,
      nodeId: node.id,
      handle,
      startCanvas: canvasPt,
      initialRect: { x: node.x, y: node.y, width: node.width, height: node.height },
    });
  };

  // Pointer down on connector anchor dot
  const handleAnchorPointerDown = (e: React.PointerEvent, node: TBoardNode, side: TAnchorSide) => {
    const fromPt = getAnchorPoint(node, side);
    updateInteraction({
      kind: "connect",
      pointerId: e.pointerId,
      fromNodeId: node.id,
      fromAnchor: side,
      fromPoint: fromPt,
      toPoint: fromPt,
    });
  };

  // Right-click context menu on canvas or node (suppressed if user right-dragged to pan)
  const handleContextMenu = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    if (suppressNextContextMenuRef.current) {
      suppressNextContextMenuRef.current = false;
      return;
    }
    const el = containerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const canvasPt = screenToCanvas(e.clientX, e.clientY, rect, viewport);
    const nodeEl = (e.target as HTMLElement | null)?.closest("[data-node-id]");
    const hitNodeId = nodeEl?.getAttribute("data-node-id") ?? null;
    if (hitNodeId && !selectedNodeIds.has(hitNodeId)) {
      setSelectedNodeIds(new Set([hitNodeId]));
      setSelectedEdgeId(null);
    }
    setContextMenu({
      screenX: Math.min(e.clientX - rect.left, Math.max(12, rect.width - 210)),
      screenY: Math.min(e.clientY - rect.top, Math.max(12, rect.height - 260)),
      canvasPoint: canvasPt,
      nodeId: hitNodeId,
    });
  };

  // Global window pointer move & up during active interaction (supports Apple Pencil coalesced events + 2-finger pinch!)
  useEffect(() => {
    const onPointerMove = (e: PointerEvent) => {
      const el = containerRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();

      // Handle two-finger pinch-to-zoom & pan on iPad/tablets
      if (e.pointerType === "touch" && activeTouchesRef.current.has(e.pointerId)) {
        activeTouchesRef.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (activeTouchesRef.current.size === 2 && pinchStartRef.current) {
          const pts = Array.from(activeTouchesRef.current.values());
          const dist = Math.max(1, Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y));
          const midX = (pts[0].x + pts[1].x) / 2;
          const midY = (pts[0].y + pts[1].y) / 2;
          const start = pinchStartRef.current;
          const nextZoom = clampZoom(start.viewport.zoom * (dist / start.dist));
          const ratio = nextZoom / start.viewport.zoom;
          const startLocalX = start.midX - rect.left;
          const startLocalY = start.midY - rect.top;
          const curLocalX = midX - rect.left;
          const curLocalY = midY - rect.top;
          setViewport({
            x: curLocalX - (startLocalX - start.viewport.x) * ratio,
            y: curLocalY - (startLocalY - start.viewport.y) * ratio,
            zoom: nextZoom,
          });
          return;
        }
      }

      const cur = interactionRef.current;
      if (cur.kind === "idle" || cur.pointerId !== e.pointerId) return;

      if (cur.kind === "pan") {
        const dx = e.clientX - cur.startClientX;
        const dy = e.clientY - cur.startClientY;
        if (cur.isRightButton && Math.hypot(dx, dy) > 4) {
          cur.moved = true;
          suppressNextContextMenuRef.current = true;
        }
        setViewport((prev) => ({ ...prev, x: cur.startVx + dx, y: cur.startVy + dy }));
        return;
      }

      const pt = screenToCanvas(e.clientX, e.clientY, rect, viewportRef.current);

      if (cur.kind === "drag") {
        const dx = pt.x - cur.startCanvas.x;
        const dy = pt.y - cur.startCanvas.y;
        if (!cur.moved && Math.hypot(dx, dy) > 2) {
          pushHistory();
          cur.moved = true;
        }
        if (!cur.moved) return;

        // Smart Lucidchart/Figma alignment snapping when dragging a single non-frame node
        let snapDx = dx;
        let snapDy = dy;
        let nextGuides: IAlignmentGuide[] = [];
        if (cur.initialPositions.size === 1 && !snapToGrid) {
          const [[draggedId, origPos]] = Array.from(cur.initialPositions.entries());
          const draggedNode = nodesRef.current.find((n) => n.id === draggedId);
          if (draggedNode && draggedNode.type !== "frame" && draggedNode.type !== "draw") {
            const others = nodesRef.current.filter((n) => n.id !== draggedId);
            const snapped = computeAlignmentGuides(
              { x: origPos.x + dx, y: origPos.y + dy, width: draggedNode.width, height: draggedNode.height },
              others,
              6
            );
            snapDx = snapped.x - origPos.x;
            snapDy = snapped.y - origPos.y;
            nextGuides = snapped.guides;
          }
        }
        setAlignmentGuides(nextGuides);

        const nextNodes = nodesRef.current.map((n) => {
          const orig = cur.initialPositions.get(n.id);
          if (!orig) return n;
          return {
            ...n,
            x: snapValue(orig.x + snapDx, snapToGrid),
            y: snapValue(orig.y + snapDy, snapToGrid),
          };
        });
        setNodes(nextNodes);
        nodesRef.current = nextNodes;
        return;
      }

      if (cur.kind === "resize") {
        const dx = pt.x - cur.startCanvas.x;
        const dy = pt.y - cur.startCanvas.y;
        const r = cur.initialRect;
        let nx = r.x;
        let ny = r.y;
        let nw = r.width;
        let nh = r.height;
        const targetNode = nodesRef.current.find((n) => n.id === cur.nodeId);
        const minW =
          targetNode?.type === "ticket"
            ? 210
            : targetNode?.type === "embed"
              ? 320
              : targetNode?.type === "frame"
                ? 180
                : targetNode?.type === "arch"
                  ? 140
                  : targetNode?.type === "sticky"
                    ? 100
                    : 80;
        const minH =
          targetNode?.type === "ticket"
            ? 92
            : targetNode?.type === "embed"
              ? 220
              : targetNode?.type === "frame"
                ? 120
                : targetNode?.type === "arch"
                  ? 58
                  : targetNode?.type === "sticky"
                    ? 80
                    : 44;

        if (cur.handle.includes("e")) nw = Math.max(minW, r.width + dx);
        if (cur.handle.includes("s")) nh = Math.max(minH, r.height + dy);
        if (cur.handle.includes("w")) {
          nw = Math.max(minW, r.width - dx);
          nx = r.x + (r.width - nw);
        }
        if (cur.handle.includes("n")) {
          nh = Math.max(minH, r.height - dy);
          ny = r.y + (r.height - nh);
        }

        const nextNodes = nodesRef.current.map((n) =>
          n.id === cur.nodeId
            ? {
                ...n,
                x: snapValue(nx, snapToGrid),
                y: snapValue(ny, snapToGrid),
                width: snapValue(nw, snapToGrid),
                height: snapValue(nh, snapToGrid),
              }
            : n
        );
        setNodes(nextNodes);
        nodesRef.current = nextNodes;
        return;
      }

      if (cur.kind === "marquee") {
        updateInteraction({ ...cur, currentCanvas: pt });
        return;
      }

      if (cur.kind === "connect") {
        updateInteraction({ ...cur, toPoint: pt });
        return;
      }

      if (cur.kind === "erase") {
        const erased = eraseAtPoint(pt, cur.erasedAny);
        if (erased && !cur.erasedAny) {
          cur.erasedAny = true;
        }
        return;
      }

      if (cur.kind === "draw") {
        // Capture high-frequency Apple Pencil / stylus coalesced events for razor-sharp handwriting
        const samples = typeof e.getCoalescedEvents === "function" ? e.getCoalescedEvents() : [e];
        const eventList = samples.length > 0 ? samples : [e];
        const nextPoints = [...cur.points];
        for (const ev of eventList) {
          const samplePt = screenToCanvas(ev.clientX, ev.clientY, rect, viewportRef.current);
          const last = nextPoints[nextPoints.length - 1];
          if (!last || Math.hypot(samplePt.x - last.x, samplePt.y - last.y) >= 1.8) {
            const p = ev.pointerType === "pen" && ev.pressure > 0 ? ev.pressure : undefined;
            nextPoints.push(p !== undefined ? { ...samplePt, p } : samplePt);
          }
        }
        if (nextPoints.length !== cur.points.length) {
          updateInteraction({ ...cur, points: nextPoints });
        }
      }
    };

    const onPointerUp = (e: PointerEvent) => {
      if (e.pointerType === "touch") {
        activeTouchesRef.current.delete(e.pointerId);
        if (activeTouchesRef.current.size < 2) {
          pinchStartRef.current = null;
        }
      }

      const cur = interactionRef.current;
      if (cur.kind === "idle" || cur.pointerId !== e.pointerId) return;

      if (cur.kind === "drag") {
        setAlignmentGuides([]);
        if (cur.moved) scheduleSave();
      } else if (cur.kind === "resize") {
        scheduleSave();
      } else if (cur.kind === "marquee") {
        const rx = Math.min(cur.startCanvas.x, cur.currentCanvas.x);
        const ry = Math.min(cur.startCanvas.y, cur.currentCanvas.y);
        const rw = Math.abs(cur.currentCanvas.x - cur.startCanvas.x);
        const rh = Math.abs(cur.currentCanvas.y - cur.startCanvas.y);
        if (rw > 4 || rh > 4) {
          const box = { x: rx, y: ry, width: rw, height: rh };
          const hit = nodesRef.current.filter((n) => rectsIntersect(box, n)).map((n) => n.id);
          setSelectedNodeIds(new Set(hit));
        }
      } else if (cur.kind === "connect") {
        const dist = Math.hypot(cur.toPoint.x - cur.fromPoint.x, cur.toPoint.y - cur.fromPoint.y);
        if (dist > 16) {
          const targetNode = nodesRef.current
            .toReversed()
            .find(
              (n) =>
                n.id !== cur.fromNodeId &&
                n.type !== "draw" &&
                cur.toPoint.x >= n.x - 10 &&
                cur.toPoint.x <= n.x + n.width + 10 &&
                cur.toPoint.y >= n.y - 10 &&
                cur.toPoint.y <= n.y + n.height + 10
            );
          const newEdge: IBoardEdge = {
            id: generateId("edge"),
            fromNodeId: cur.fromNodeId,
            fromAnchor: cur.fromAnchor,
            fromPoint: cur.fromNodeId ? undefined : cur.fromPoint,
            toNodeId: targetNode?.id,
            toAnchor: targetNode ? findClosestAnchor(targetNode, cur.toPoint) : undefined,
            toPoint: targetNode ? undefined : cur.toPoint,
            color: defaultEdgeStrokeStyle === "dashed" ? "#64748B" : "#334155",
            strokeWidth: 2,
            strokeStyle: defaultEdgeStrokeStyle,
            curve: defaultEdgeCurve,
            endArrow: true,
          };
          commitChange(nodesRef.current, [...edgesRef.current, newEdge]);
          setSelectedEdgeId(newEdge.id);
          setSelectedNodeIds(new Set());
          setActiveTool("select");
        }
      } else if (cur.kind === "draw" && cur.points.length > 0) {
        let minX = Infinity;
        let minY = Infinity;
        let maxX = -Infinity;
        let maxY = -Infinity;
        for (const p of cur.points) {
          minX = Math.min(minX, p.x);
          minY = Math.min(minY, p.y);
          maxX = Math.max(maxX, p.x);
          maxY = Math.max(maxY, p.y);
        }
        const relPoints = cur.points.map((p) => ({
          x: Math.round((p.x - minX) * 10) / 10,
          y: Math.round((p.y - minY) * 10) / 10,
          ...(typeof p.p === "number" ? { p: Math.round(p.p * 100) / 100 } : {}),
        }));
        const drawNode: TBoardNode = {
          id: generateId("draw"),
          type: "draw",
          x: minX,
          y: minY,
          width: Math.max(8, maxX - minX),
          height: Math.max(8, maxY - minY),
          points: relPoints,
          stroke: activePenColor,
          strokeWidth: cur.penStyle === "highlighter" ? Math.max(12, activePenWidth) : activePenWidth,
          penStyle: cur.penStyle,
          zIndex: maxZIndex + 1,
        };
        commitChange([...nodesRef.current, drawNode], edgesRef.current);
      }

      updateInteraction({ kind: "idle" });
    };

    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    window.addEventListener("pointercancel", onPointerUp);
    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      window.removeEventListener("pointercancel", onPointerUp);
    };
  }, [
    snapToGrid,
    activePenColor,
    activePenWidth,
    defaultEdgeCurve,
    defaultEdgeStrokeStyle,
    maxZIndex,
    pushHistory,
    scheduleSave,
    commitChange,
    eraseAtPoint,
  ]);

  // Text editing inside nodes
  const handleChangeNodeText = (nodeId: string, value: string) => {
    const nextNodes = nodesRef.current.map((n) => {
      if (n.id !== nodeId) return n;
      if (n.type === "frame") return { ...n, title: value };
      if (n.type === "arch") return { ...n, label: value };
      if (n.type === "sticky" || n.type === "shape" || n.type === "text") return { ...n, text: value };
      return n;
    });
    setNodes(nextNodes);
    nodesRef.current = nextNodes;
    scheduleSave();
  };

  const handleChangeNodeSublabel = (nodeId: string, sublabel: string) => {
    const nextNodes = nodesRef.current.map((n) => (n.id === nodeId && n.type === "arch" ? { ...n, sublabel } : n));
    setNodes(nextNodes);
    nodesRef.current = nextNodes;
    scheduleSave();
  };

  // Architecture Studio: Place cloud/system icon node from Library Drawer
  const handlePlaceArchNode = (spec: IArchIconSpec) => {
    const center = getDropCenter();
    const step = (archDropOffsetRef.current++ % 6) * 24;
    const node: IArchNode = {
      id: generateId("arch"),
      type: "arch",
      x: Math.round(center.x - 102 + step),
      y: Math.round(center.y - 42 + step),
      width: 204,
      height: 84,
      iconKey: spec.key,
      label: spec.label,
      sublabel: spec.sublabel,
      provider: spec.provider,
      accentColor: spec.accent,
      fill: "#FFFFFF",
      stroke: spec.accent,
      zIndex: maxZIndex + 1,
    };
    commitChange([...nodesRef.current, node], edgesRef.current);
    setSelectedNodeIds(new Set([node.id]));
    setSelectedEdgeId(null);
    setActiveTool("select");
  };

  const handlePlaceGroupPreset = (preset: IArchGroupPreset) => {
    const center = getDropCenter();
    const frame: IFrameNode = {
      id: generateId("frame"),
      type: "frame",
      x: Math.round(center.x - preset.width / 2),
      y: Math.round(center.y - preset.height / 2),
      width: preset.width,
      height: preset.height,
      title: preset.title,
      badge: preset.badge,
      fill: preset.fill,
      stroke: preset.stroke,
      strokeStyle: preset.strokeStyle,
      zIndex: 0,
    };
    commitChange([frame, ...nodesRef.current], edgesRef.current);
    setSelectedNodeIds(new Set([frame.id]));
    setSelectedEdgeId(null);
    setActiveTool("select");
  };

  const handleAutoLayout = (direction: "LR" | "TB" = "LR") => {
    if (nodesRef.current.length === 0) return;
    const laidOut = autoLayoutArchitecture(nodesRef.current, edgesRef.current, direction);
    commitChange(laidOut.nodes, laidOut.edges);
    if (containerRef.current) {
      setViewport(
        computeFitViewport(laidOut.nodes, containerRef.current.clientWidth, containerRef.current.clientHeight)
      );
    }
    setToast({
      type: TOAST_TYPE.SUCCESS,
      title: "Architecture auto-laid out",
      message: direction === "LR" ? "Arranged cleanly left to right." : "Arranged cleanly top to bottom.",
    });
  };

  const handleApplyParsedDiagram = (parsedNodes: TBoardNode[], parsedEdges: IBoardEdge[], replace: boolean) => {
    if (parsedNodes.length === 0) {
      setToast({ type: TOAST_TYPE.WARNING, title: "No nodes found in diagram code" });
      return;
    }
    const baseNodes = replace ? [] : nodesRef.current;
    const baseEdges = replace ? [] : edgesRef.current;
    const offsetY = !replace && baseNodes.length > 0 ? Math.max(...baseNodes.map((n) => n.y + n.height)) + 100 : 0;
    const shifted = parsedNodes.map((n) => ({ ...n, y: Math.round(n.y + offsetY) }));
    const nextNodes = [...baseNodes, ...shifted];
    const nextEdges = [...baseEdges, ...parsedEdges];
    commitChange(nextNodes, nextEdges);
    if (containerRef.current) {
      setViewport(computeFitViewport(nextNodes, containerRef.current.clientWidth, containerRef.current.clientHeight));
    }
    setToast({
      type: TOAST_TYPE.SUCCESS,
      title: "Diagram applied to canvas",
      message: `Placed ${parsedNodes.length} elements and ${parsedEdges.length} connectors.`,
    });
  };

  const handleGenerateArchitecture = async (
    prompt: string,
    direction: "LR" | "TB",
    replace: boolean
  ): Promise<string | null> => {
    setIsGeneratingArch(true);
    try {
      const res = await boardService.generateArchitecture(workspaceSlug, boardId, {
        prompt,
        direction,
        replace,
        apply: false,
      });
      handleApplyParsedDiagram(res.nodes, res.edges, replace);
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: `Generated "${res.title}"`,
        message: `Designed via ${res.model} with Eraser DSL synced.`,
      });
      return res.eraser_dsl;
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not generate architecture diagram" });
      return null;
    } finally {
      setIsGeneratingArch(false);
    }
  };

  const handleToggleRenderStyle = () => {
    const next: TBoardRenderStyle = renderStyle === "clean" ? "sketch" : "clean";
    setRenderStyle(next);
    renderStyleRef.current = next;
    scheduleSave();
  };

  const handleExportPng = async () => {
    try {
      const filename = `${(board?.name || "architecture").toLowerCase().replace(/[^a-z0-9]+/g, "-")}.png`;
      await exportBoardToPng(nodes, edges, filename);
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not export PNG" });
    }
  };

  // Embed another workspace Board / Architecture Diagram live onto this canvas
  const handleEmbedBoard = async (sourceSummary: IBoardSummary, lockAsBackground: boolean) => {
    try {
      const detail = await boardService.getBoard(workspaceSlug, sourceSummary.id);
      const snapshot: IBoardEmbeddedSnapshot = {
        id: detail.id,
        name: detail.name,
        icon_color: detail.icon_color,
        updated_at: detail.updated_at,
        renderStyle: detail.data?.renderStyle || "clean",
        nodes: (detail.data?.nodes || []).filter((n) => n.type !== "embed"),
        edges: detail.data?.edges || [],
      };
      setEmbeddedBoards((prev) => ({ ...prev, [detail.id]: snapshot }));
      const center = getDropCenter();
      const embedNode: IEmbedNode = {
        id: generateId("embed"),
        type: "embed",
        sourceBoardId: detail.id,
        title: detail.name,
        x: Math.round(center.x - 380),
        y: Math.round(center.y - 230),
        width: 760,
        height: 460,
        locked: lockAsBackground,
        zIndex: 0,
      };
      commitChange([embedNode, ...nodesRef.current], edgesRef.current);
      if (lockAsBackground) {
        setSelectedNodeIds(new Set());
        setActiveTool("draw");
      } else {
        setSelectedNodeIds(new Set([embedNode.id]));
        setActiveTool("select");
      }
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: `Embedded "${detail.name}"`,
        message: lockAsBackground
          ? "Locked as background layer so you can draw, highlight, and drop stickies/tickets right on top."
          : "Drag or resize the embedded diagram, or click 'Write on Top' to annotate over it.",
      });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not load diagram to embed" });
    }
  };

  const handleToggleLockEmbed = (nodeId: string, nextLocked: boolean, startDrawing = false) => {
    const nextNodes = nodesRef.current.map((n) => (n.id === nodeId ? { ...n, locked: nextLocked } : n));
    commitChange(nextNodes, edgesRef.current);
    if (nextLocked) {
      setSelectedNodeIds(new Set());
      if (startDrawing) setActiveTool("draw");
      setToast({
        type: TOAST_TYPE.INFO,
        title: "Diagram locked for markup",
        message: "Write with pen/Apple Pencil or place stickies & Plane tickets directly on top.",
      });
    } else {
      setSelectedNodeIds(new Set([nodeId]));
      setActiveTool("select");
    }
  };

  const handleRefreshEmbed = async (sourceBoardId: string) => {
    try {
      const detail = await boardService.getBoard(workspaceSlug, sourceBoardId);
      setEmbeddedBoards((prev) => ({
        ...prev,
        [detail.id]: {
          id: detail.id,
          name: detail.name,
          icon_color: detail.icon_color,
          updated_at: detail.updated_at,
          renderStyle: detail.data?.renderStyle || "clean",
          nodes: (detail.data?.nodes || []).filter((n) => n.type !== "embed"),
          edges: detail.data?.edges || [],
        },
      }));
      setToast({ type: TOAST_TYPE.SUCCESS, title: `Synced latest "${detail.name}"` });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not refresh embedded diagram" });
    }
  };

  const handleUnpackEmbed = (embedNode: IEmbedNode) => {
    const snapshot = embeddedBoards[embedNode.sourceBoardId];
    if (!snapshot || snapshot.nodes.length === 0) {
      setToast({ type: TOAST_TYPE.WARNING, title: "Embedded diagram has no elements to unpack" });
      return;
    }
    const minX = Math.min(...snapshot.nodes.map((n) => n.x));
    const minY = Math.min(...snapshot.nodes.map((n) => n.y));
    const idMap = new Map<string, string>();
    const clonedNodes: TBoardNode[] = snapshot.nodes.map((n) => {
      const newId = generateId(n.type);
      idMap.set(n.id, newId);
      return {
        ...n,
        id: newId,
        x: Math.round(embedNode.x + (n.x - minX) + 24),
        y: Math.round(embedNode.y + (n.y - minY) + 24),
        locked: false,
      };
    });
    const clonedEdges: IBoardEdge[] = [];
    for (const e of snapshot.edges) {
      clonedEdges.push({
        ...e,
        id: generateId("edge"),
        fromNodeId: e.fromNodeId ? idMap.get(e.fromNodeId) : undefined,
        toNodeId: e.toNodeId ? idMap.get(e.toNodeId) : undefined,
      });
    }
    const remaining = nodesRef.current.filter((n) => n.id !== embedNode.id);
    commitChange([...remaining, ...clonedNodes], [...edgesRef.current, ...clonedEdges]);
    setSelectedNodeIds(new Set(clonedNodes.map((n) => n.id)));
    setActiveTool("select");
    setToast({
      type: TOAST_TYPE.SUCCESS,
      title: "Unpacked editable copy onto canvas",
      message: `Added ${clonedNodes.length} elements and ${clonedEdges.length} connectors.`,
    });
  };

  // 1-click Annotate Mode: lock all architecture/zone/embed nodes so user can freely draw & drop stickies/tickets on top!
  const archBackdropNodes = useMemo(
    () => nodes.filter((n) => n.type === "arch" || n.type === "frame" || n.type === "embed"),
    [nodes]
  );
  const isAnnotateLocked = archBackdropNodes.length > 0 && archBackdropNodes.every((n) => Boolean(n.locked));

  const handleToggleAnnotateMode = () => {
    if (archBackdropNodes.length === 0) {
      setActiveTool(activeTool === "draw" ? "select" : "draw");
      return;
    }
    const nextLocked = !isAnnotateLocked;
    const nextNodes = nodesRef.current.map((n) =>
      n.type === "arch" || n.type === "frame" || n.type === "embed" ? { ...n, locked: nextLocked } : n
    );
    commitChange(nextNodes, edgesRef.current);
    setSelectedNodeIds(new Set());
    if (nextLocked) {
      setActiveTool("draw");
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: "Annotate mode ON",
        message: "Architecture diagram locked. Write with Pen/Apple Pencil or add stickies & tickets on top.",
      });
    } else {
      setActiveTool("select");
      setToast({ type: TOAST_TYPE.INFO, title: "Diagram unlocked for editing" });
    }
  };

  // Helper to get default placement point (either right-click point or viewport center)
  const getDropCenter = () => {
    if (pendingTicketDropPoint) return pendingTicketDropPoint;
    const el = containerRef.current;
    return el
      ? screenToCanvas(
          el.getBoundingClientRect().left + el.clientWidth / 2,
          el.getBoundingClientRect().top + el.clientHeight / 2,
          el.getBoundingClientRect(),
          viewportRef.current
        )
      : { x: 200, y: 200 };
  };

  // Ticket callbacks: Link existing tickets onto canvas
  const handleLinkIssues = (
    chosenIssues: IBoardLinkedIssue[],
    stateMap: Record<string, IBoardProjectStateOption[]>
  ) => {
    setLinkedIssues((prev) => {
      const next = { ...prev };
      for (const issue of chosenIssues) next[issue.id] = issue;
      return next;
    });
    setProjectStates((prev) => ({ ...prev, ...stateMap }));

    const center = getDropCenter();
    setPendingTicketDropPoint(null);

    const cols = Math.min(3, chosenIssues.length);
    const cardW = 310;
    const cardH = 136;
    const gap = 24;
    const startX = center.x - (cols * cardW + (cols - 1) * gap) / 2;
    const startY = center.y - cardH / 2;

    let z = maxZIndex + 1;
    const newTicketNodes: ITicketNode[] = chosenIssues.map((issue, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      return {
        id: generateId("ticket"),
        type: "ticket",
        x: startX + col * (cardW + gap),
        y: startY + row * (cardH + gap),
        width: cardW,
        height: cardH,
        issueId: issue.id,
        projectId: issue.project_id,
        snapshot: {
          identifier: issue.identifier,
          name: issue.name,
          project_id: issue.project_id,
          project_name: issue.project_name,
          project_identifier: issue.project_identifier,
          priority: issue.priority,
          state_name: issue.state_name,
          state_color: issue.state_color,
          state_group: issue.state_group,
        },
        zIndex: z++,
      };
    });

    commitChange([...nodesRef.current, ...newTicketNodes], edgesRef.current);
    setSelectedNodeIds(new Set(newTicketNodes.map((n) => n.id)));
    setSelectedEdgeId(null);
    setActiveTool("select");
    setToast({
      type: TOAST_TYPE.SUCCESS,
      title:
        chosenIssues.length === 1
          ? `Added ${chosenIssues[0].identifier} to board`
          : `Added ${chosenIssues.length} tickets to board`,
      message: "Drag the card anywhere on the canvas to position it.",
    });
  };

  // Ticket callback: Created new Plane ticket (or converted sticky/shape in place!)
  const handleCreatedIssue = (issue: IBoardLinkedIssue, states: IBoardProjectStateOption[]) => {
    setLinkedIssues((prev) => ({ ...prev, [issue.id]: issue }));
    setProjectStates((prev) => ({ ...prev, [issue.project_id]: states }));

    const snapshot = {
      identifier: issue.identifier,
      name: issue.name,
      project_id: issue.project_id,
      project_name: issue.project_name,
      project_identifier: issue.project_identifier,
      priority: issue.priority,
      state_name: issue.state_name,
      state_color: issue.state_color,
      state_group: issue.state_group,
    };

    if (convertingNode) {
      const replaced: ITicketNode = {
        id: convertingNode.id,
        type: "ticket",
        x: convertingNode.x,
        y: convertingNode.y,
        width: Math.max(300, convertingNode.width),
        height: Math.max(134, Math.min(180, convertingNode.height)),
        issueId: issue.id,
        projectId: issue.project_id,
        snapshot,
        zIndex: convertingNode.zIndex ?? maxZIndex + 1,
      };
      const nextNodes = nodesRef.current.map((n) => (n.id === convertingNode.id ? replaced : n));
      commitChange(nextNodes, edgesRef.current);
      setSelectedNodeIds(new Set([replaced.id]));
      setConvertingNode(null);
      return;
    }

    const center = getDropCenter();
    setPendingTicketDropPoint(null);

    const newTicket: ITicketNode = {
      id: generateId("ticket"),
      type: "ticket",
      x: center.x - 155,
      y: center.y - 68,
      width: 310,
      height: 136,
      issueId: issue.id,
      projectId: issue.project_id,
      snapshot,
      zIndex: maxZIndex + 1,
    };
    commitChange([...nodesRef.current, newTicket], edgesRef.current);
    setSelectedNodeIds(new Set([newTicket.id]));
  };

  // Inline ticket state/priority update directly from card
  const handleQuickUpdateIssue = async (issueId: string, patch: { state_id?: string; priority?: string }) => {
    try {
      const updated = await boardService.quickUpdateIssue(workspaceSlug, issueId, patch);
      setLinkedIssues((prev) => ({ ...prev, [updated.id]: updated }));
      const nextNodes = nodesRef.current.map((n) =>
        n.type === "ticket" && n.issueId === issueId
          ? {
              ...n,
              snapshot: {
                identifier: updated.identifier,
                name: updated.name,
                project_id: updated.project_id,
                project_name: updated.project_name,
                project_identifier: updated.project_identifier,
                priority: updated.priority,
                state_name: updated.state_name,
                state_color: updated.state_color,
                state_group: updated.state_group,
              },
            }
          : n
      );
      setNodes(nextNodes);
      nodesRef.current = nextNodes;
      scheduleSave();
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not update work item" });
    }
  };

  const handleRefreshLiveTickets = async () => {
    setIsRefreshingIssues(true);
    try {
      const refreshed = await boardService.getBoard(workspaceSlug, boardId);
      setLinkedIssues(refreshed.linked_issues || {});
      setProjectStates(refreshed.project_states || {});
      setToast({ type: TOAST_TYPE.SUCCESS, title: "Synced live Plane work items" });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Failed to sync work items" });
    } finally {
      setIsRefreshingIssues(false);
    }
  };

  const handleCommitTitle = async () => {
    setEditingTitle(false);
    const trimmed = titleDraft.trim();
    if (!trimmed || !board || trimmed === board.name) {
      setTitleDraft(board?.name || "Untitled board");
      return;
    }
    setBoard({ ...board, name: trimmed });
    try {
      await boardService.updateBoard(workspaceSlug, boardId, { name: trimmed });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Failed to rename board" });
    }
  };

  const handleToggleStar = async () => {
    if (!board) return;
    const next = !board.is_starred;
    setBoard({ ...board, is_starred: next });
    try {
      await boardService.updateBoard(workspaceSlug, boardId, { is_starred: next });
    } catch {
      setBoard({ ...board, is_starred: !next });
    }
  };

  const handleSetVisibility = async (nextPublic: boolean) => {
    if (!board || isUpdatingVisibility || board.is_public === nextPublic) return;
    setIsUpdatingVisibility(true);
    try {
      const updated = await boardService.updateBoard(workspaceSlug, boardId, { is_public: nextPublic });
      setBoard({ ...board, is_public: updated.is_public, visibility: updated.visibility });
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: nextPublic ? "Board is now Public" : "Board is now Private",
        message: nextPublic ? "Everyone in this workspace can now see this board." : "Only you can see this board now.",
      });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not update board visibility" });
    } finally {
      setIsUpdatingVisibility(false);
    }
  };

  const handleCopyLink = () => {
    const url = `${window.location.origin}/${workspaceSlug}/boards/${boardId}`;
    void navigator.clipboard.writeText(url);
    setToast({ type: TOAST_TYPE.SUCCESS, title: "Link copied" });
  };

  const handleExportSvg = () => {
    const svg = exportBoardToSvg(nodes, edges, linkedIssues);
    const blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(board?.name || "board").toLowerCase().replace(/[^a-z0-9]+/g, "-")}.svg`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (isLoading) {
    return (
      <div className="flex h-full w-full items-center justify-center bg-surface-2/40">
        <div className="text-xs shadow-sm flex items-center gap-2.5 rounded-xl border border-subtle bg-surface-1 px-4 py-3 font-medium text-secondary">
          <Loader2 className="size-4 animate-spin text-accent-primary" />
          Loading infinite canvas...
        </div>
      </div>
    );
  }

  const cursorClass =
    interaction.kind === "pan"
      ? "cursor-grabbing"
      : spacePressed || activeTool === "hand"
        ? "cursor-grab"
        : activeTool === "draw" ||
            activeTool === "eraser" ||
            activeTool === "connector" ||
            activeTool === "shape" ||
            activeTool === "frame"
          ? "cursor-crosshair"
          : "cursor-default";

  const gridSpacing = Math.max(12, 24 * viewport.zoom);
  const marqueeRect =
    interaction.kind === "marquee"
      ? {
          x: Math.min(interaction.startCanvas.x, interaction.currentCanvas.x),
          y: Math.min(interaction.startCanvas.y, interaction.currentCanvas.y),
          width: Math.abs(interaction.currentCanvas.x - interaction.startCanvas.x),
          height: Math.abs(interaction.currentCanvas.y - interaction.startCanvas.y),
        }
      : null;

  const liveDrawVariablePath =
    interaction.kind === "draw" && interaction.penStyle === "pen"
      ? buildVariableWidthStrokePath(interaction.points, activePenWidth)
      : null;

  const contextNode = contextMenu?.nodeId ? (nodes.find((n) => n.id === contextMenu.nodeId) ?? null) : null;

  return (
    <div
      ref={containerRef}
      onPointerDown={handleCanvasPointerDown}
      onContextMenu={handleContextMenu}
      className={cn(
        "relative h-full w-full touch-none overflow-hidden bg-[#F8FAFC] select-none dark:bg-[#0F1218]",
        cursorClass
      )}
      style={
        showGrid
          ? {
              backgroundImage: "radial-gradient(circle, rgba(148,163,184,0.42) 1.2px, transparent 1.2px)",
              backgroundSize: `${gridSpacing}px ${gridSpacing}px`,
              backgroundPosition: `${viewport.x}px ${viewport.y}px`,
            }
          : undefined
      }
    >
      {/* Transformed Infinite World Layer */}
      <div
        className="pointer-events-none absolute top-0 left-0 origin-top-left will-change-transform"
        style={{
          transform: `translate3d(${viewport.x}px, ${viewport.y}px, 0) scale(${viewport.zoom})`,
        }}
      >
        {/* Connectors & Draft Arrow SVG Layer */}
        <CanvasEdges
          nodes={nodes}
          edges={edges}
          selectedEdgeId={selectedEdgeId}
          defaultCurve={defaultEdgeCurve}
          renderStyle={renderStyle}
          guides={alignmentGuides}
          draftEdge={
            interaction.kind === "connect"
              ? {
                  fromNodeId: interaction.fromNodeId,
                  fromAnchor: interaction.fromAnchor,
                  fromPoint: interaction.fromPoint,
                  toPoint: interaction.toPoint,
                }
              : null
          }
          onSelectEdge={(edgeId) => {
            setSelectedEdgeId(edgeId);
            setSelectedNodeIds(new Set());
          }}
          onUpdateEdgeLabel={(edgeId, label) => handleUpdateEdge(edgeId, { label })}
        />

        {/* Nodes Layer */}
        <div className="pointer-events-auto">
          {nodes.map((node) => (
            <CanvasNode
              key={node.id}
              node={node}
              workspaceSlug={workspaceSlug}
              isSelected={selectedNodeIds.has(node.id)}
              isSingleSelected={selectedNodeIds.size === 1 && selectedNodeIds.has(node.id)}
              isEditing={editingNodeId === node.id}
              isConnectorMode={activeTool === "connector" || interaction.kind === "connect"}
              renderStyle={renderStyle}
              linkedIssue={node.type === "ticket" ? linkedIssues[node.issueId] : undefined}
              embeddedBoard={node.type === "embed" ? embeddedBoards[node.sourceBoardId] : undefined}
              projectStates={node.type === "ticket" ? projectStates[node.projectId] : undefined}
              onPointerDown={handleNodePointerDown}
              onStartEdit={(id) => setEditingNodeId(id)}
              onEndEdit={() => setEditingNodeId(null)}
              onChangeText={handleChangeNodeText}
              onChangeSublabel={handleChangeNodeSublabel}
              onResizePointerDown={handleResizePointerDown}
              onAnchorPointerDown={handleAnchorPointerDown}
              onQuickUpdateIssue={handleQuickUpdateIssue}
              onToggleLockEmbed={handleToggleLockEmbed}
              onRefreshEmbed={(id) => void handleRefreshEmbed(id)}
              onUnpackEmbed={handleUnpackEmbed}
              onOpenEmbeddedBoard={(id) => navigate(`/${workspaceSlug}/boards/${id}`)}
            />
          ))}
        </div>

        {/* Live Freehand / Apple Pencil Stroke Preview */}
        {interaction.kind === "draw" && interaction.points.length > 0 && (
          <svg
            className="pointer-events-none absolute inset-0 overflow-visible"
            style={{
              width: 1,
              height: 1,
              opacity: interaction.penStyle === "highlighter" ? 0.36 : 1,
              mixBlendMode: interaction.penStyle === "highlighter" ? "multiply" : undefined,
            }}
          >
            {liveDrawVariablePath ? (
              <path d={liveDrawVariablePath} fill={activePenColor} />
            ) : (
              <path
                d={buildFreehandPath(interaction.points)}
                fill="none"
                stroke={activePenColor}
                strokeWidth={interaction.penStyle === "highlighter" ? Math.max(12, activePenWidth) : activePenWidth}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            )}
          </svg>
        )}

        {/* Marquee Selection Box */}
        {marqueeRect && (
          <div
            className="pointer-events-none absolute border border-accent-strong bg-accent-subtle/40"
            style={{
              left: marqueeRect.x,
              top: marqueeRect.y,
              width: marqueeRect.width,
              height: marqueeRect.height,
            }}
          />
        )}
      </div>

      {/* Floating Top-Left Pill (Miro signature header) */}
      <div
        onPointerDown={(e) => e.stopPropagation()}
        className="pointer-events-auto absolute top-3.5 left-3.5 z-30 flex items-center gap-1.5 rounded-xl border border-subtle bg-surface-1/95 px-2.5 py-1.5 shadow-[0_6px_24px_rgba(15,23,42,0.1)] backdrop-blur-sm"
      >
        <button
          type="button"
          title="Back to Boards"
          onClick={() => navigate(`/${workspaceSlug}/boards`)}
          className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
        >
          <ArrowLeft className="size-4" />
        </button>

        <span
          className="flex size-6 flex-shrink-0 items-center justify-center rounded-md text-white"
          style={{ backgroundColor: board?.icon_color || "#3F76FF" }}
        >
          <Shapes className="size-3.5" />
        </span>

        {editingTitle ? (
          <input
            type="text"
            value={titleDraft}
            onChange={(e) => setTitleDraft(e.target.value)}
            onBlur={() => void handleCommitTitle()}
            onKeyDown={(e) => {
              if (e.key === "Enter") void handleCommitTitle();
              if (e.key === "Escape") {
                setTitleDraft(board?.name || "Untitled board");
                setEditingTitle(false);
              }
            }}
            className="text-xs h-7 w-48 rounded-md border border-accent-strong bg-surface-1 px-2 font-semibold text-primary focus:outline-none"
          />
        ) : (
          <button
            type="button"
            onClick={() => setEditingTitle(true)}
            className="text-xs max-w-[220px] truncate rounded-md px-1.5 py-1 font-semibold text-primary hover:bg-surface-2"
            title="Click to rename board"
          >
            {board?.name || "Untitled board"}
          </button>
        )}

        {board?.project_identifier && (
          <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold text-secondary">
            {board.project_identifier}
          </span>
        )}

        <button
          type="button"
          onClick={() => void handleToggleStar()}
          title={board?.is_starred ? "Remove star" : "Star board"}
          className={cn(
            "rounded-md p-1 hover:bg-surface-2",
            board?.is_starred ? "text-warning-primary" : "text-tertiary"
          )}
        >
          <Star className={cn("size-3.5", board?.is_starred && "fill-current")} />
        </button>

        <div className="bg-subtle mx-0.5 h-4 w-px" />

        {board?.can_change_visibility ? (
          <div className="text-xs inline-flex h-7 items-center rounded-lg border border-subtle bg-surface-2/60 p-0.5">
            <button
              type="button"
              disabled={isUpdatingVisibility}
              onClick={() => void handleSetVisibility(false)}
              title="Private: only you can see this board"
              className={cn(
                "inline-flex h-full items-center gap-1 rounded-md px-2 text-[11px] font-medium transition-colors",
                !board.is_public ? "shadow-xs bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
              )}
            >
              <Lock className="size-3" />
              Private
            </button>
            <button
              type="button"
              disabled={isUpdatingVisibility}
              onClick={() => void handleSetVisibility(true)}
              title="Public: anyone in this workspace can see this board"
              className={cn(
                "inline-flex h-full items-center gap-1 rounded-md px-2 text-[11px] font-medium transition-colors",
                board.is_public
                  ? "shadow-xs bg-success-subtle text-success-primary"
                  : "text-tertiary hover:text-primary"
              )}
            >
              <Globe className="size-3" />
              Public
            </button>
          </div>
        ) : (
          board && (
            <span
              className="inline-flex h-7 items-center gap-1 rounded-lg border border-subtle px-2 text-[11px] font-medium text-tertiary"
              title={
                board.is_public ? "Anyone in this workspace can see this board" : "Only the owner can see this board"
              }
            >
              {board.is_public ? <Globe className="size-3" /> : <Lock className="size-3" />}
              {board.is_public ? "Public" : "Private"}
            </span>
          )
        )}

        <button
          type="button"
          onClick={handleCopyLink}
          title="Copy link to this board"
          className="rounded-md p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
        >
          <Copy className="size-3.5" />
        </button>

        <div className="bg-subtle mx-0.5 h-4 w-px" />

        <span className="flex items-center gap-1 px-1 text-[11px] text-tertiary">
          {saveState === "saving" ? (
            <>
              <Loader2 className="size-3 animate-spin" />
              Saving
            </>
          ) : saveState === "dirty" ? (
            "Unsaved"
          ) : (
            <>
              <Check className="size-3 text-success-primary" />
              Saved
            </>
          )}
        </span>
      </div>

      {/* Floating Top-Right Actions Pill */}
      <div
        onPointerDown={(e) => e.stopPropagation()}
        className="pointer-events-auto absolute top-3.5 right-3.5 z-30 flex items-center gap-1.5 rounded-xl border border-subtle bg-surface-1/95 p-1.5 shadow-[0_6px_24px_rgba(15,23,42,0.1)] backdrop-blur-sm"
      >
        {frames.length > 0 && (
          <div className="relative">
            <button
              type="button"
              onClick={() => setFramesMenuOpen((v) => !v)}
              className="text-xs inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 font-medium text-secondary hover:bg-surface-2 hover:text-primary"
            >
              <Frame className="size-3.5" />
              Frames ({frames.length})
            </button>
            {framesMenuOpen && (
              <div className="shadow-xl absolute top-9 right-0 z-40 w-52 rounded-xl border border-subtle bg-surface-1 py-1.5">
                {frames.map((fr) => (
                  <button
                    key={fr.id}
                    type="button"
                    onClick={() => handleJumpToFrame(fr)}
                    className="text-xs flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
                  >
                    <span
                      className="size-3 rounded-sm border border-black/15"
                      style={{ backgroundColor: fr.fill || "#FFFFFF" }}
                    />
                    <span className="truncate">{fr.type === "frame" ? fr.title : "Frame"}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {existingIssueIds.size > 0 && (
          <button
            type="button"
            title="Sync live Plane work items"
            disabled={isRefreshingIssues}
            onClick={() => void handleRefreshLiveTickets()}
            className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
          >
            <RefreshCw className={cn("size-3.5", isRefreshingIssues && "animate-spin")} />
          </button>
        )}

        <button
          type="button"
          title={
            showGrid
              ? snapToGrid
                ? "Grid + Snap ON (click to hide grid)"
                : "Grid ON (click to enable snap)"
              : "Show dot grid"
          }
          onClick={() => {
            if (!showGrid) {
              setShowGrid(true);
            } else if (!snapToGrid) {
              setSnapToGrid(true);
            } else {
              setShowGrid(false);
              setSnapToGrid(false);
            }
          }}
          className={cn(
            "flex size-7 items-center justify-center rounded-lg",
            snapToGrid
              ? "bg-accent-subtle text-accent-primary"
              : showGrid
                ? "text-primary hover:bg-surface-2"
                : "text-tertiary hover:bg-surface-2"
          )}
        >
          <Grid className="size-3.5" />
        </button>

        {/* Architecture Studio controls: Library, AI & Code, Clean/Sketch (Excalidraw), Auto-Layout */}
        <button
          type="button"
          title="Open Cloud & Architecture Shape Library (AWS, K8s, Data, AI, Zones)"
          onClick={() => setArchLibraryOpen((v) => !v)}
          className={cn(
            "text-xs inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 font-medium transition-colors",
            archLibraryOpen ? "bg-accent-subtle text-accent-primary" : "text-primary hover:bg-surface-2"
          )}
        >
          <Boxes className="size-3.5" />
          <span className="hidden sm:inline">Arch Icons</span>
        </button>

        <button
          type="button"
          title="Open Eraser Diagram-as-Code & Claude AI Architect"
          onClick={() => setCodeAiOpen((v) => !v)}
          className={cn(
            "text-xs inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 font-medium transition-colors",
            codeAiOpen ? "bg-accent-subtle text-accent-primary" : "text-primary hover:bg-surface-2"
          )}
        >
          <Sparkles className="size-3.5 text-accent-primary" />
          <span className="hidden sm:inline">AI &amp; Code</span>
          <Code2 className="hidden size-3 text-tertiary md:inline" />
        </button>

        <button
          type="button"
          title={
            renderStyle === "sketch"
              ? "Excalidraw Sketch mode ON (click for Clean Lucidchart/Eraser mode)"
              : "Clean mode ON (click for Excalidraw Hand-Drawn Sketch mode)"
          }
          onClick={handleToggleRenderStyle}
          className={cn(
            "text-xs inline-flex h-7 items-center gap-1 rounded-lg px-2 font-medium transition-colors",
            renderStyle === "sketch"
              ? "bg-accent-subtle text-accent-primary"
              : "text-secondary hover:bg-surface-2 hover:text-primary"
          )}
        >
          <Pencil className="size-3.5" />
          <span className="hidden lg:inline">{renderStyle === "sketch" ? "Sketch" : "Clean"}</span>
        </button>

        <button
          type="button"
          title="Embed another Architecture Diagram / Board live onto this canvas so you can write & annotate on top"
          onClick={() => setEmbedModalOpen(true)}
          className="text-xs inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 font-medium text-primary transition-colors hover:bg-surface-2"
        >
          <Layers className="size-3.5 text-accent-primary" />
          <span className="hidden md:inline">Embed</span>
        </button>

        <button
          type="button"
          title={
            isAnnotateLocked
              ? "Annotate Mode ON (diagram locked so you can write & drop stickies on top). Click to unlock."
              : "Lock diagram layer and switch to Pen so you can write/annotate directly on top"
          }
          onClick={handleToggleAnnotateMode}
          className={cn(
            "text-xs inline-flex h-7 items-center gap-1 rounded-lg px-2 font-medium transition-colors",
            isAnnotateLocked
              ? "bg-warning-subtle text-warning-primary"
              : "text-secondary hover:bg-surface-2 hover:text-primary"
          )}
        >
          <PenTool className="size-3.5" />
          <span className="hidden xl:inline">{isAnnotateLocked ? "Unlock" : "Annotate"}</span>
        </button>

        <button
          type="button"
          title="Auto-layout architecture cleanly (Left to Right)"
          onClick={() => handleAutoLayout("LR")}
          className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
        >
          <LayoutGrid className="size-3.5" />
        </button>

        <div className="bg-subtle h-4 w-px" />

        <button
          type="button"
          title="Record meeting for this board"
          onClick={() => navigate(`/${workspaceSlug}/meetings?boardId=${boardId}`)}
          className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
        >
          <Mic className="size-3.5" />
        </button>

        <button
          type="button"
          title="Export high-res PNG"
          onClick={() => void handleExportPng()}
          className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
        >
          <ImageIcon className="size-3.5" />
        </button>

        <button
          type="button"
          title="Export board as SVG"
          onClick={handleExportSvg}
          className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
        >
          <Download className="size-3.5" />
        </button>

        <div className="bg-subtle h-4 w-px" />

        <button
          type="button"
          onClick={() => {
            setConvertingNode(null);
            setPendingTicketDropPoint(null);
            setTicketModalTab("link");
            setTicketModalOpen(true);
          }}
          className="text-xs shadow-xs inline-flex h-7 items-center gap-1.5 rounded-lg bg-accent-primary px-3 font-semibold text-on-color transition-colors hover:bg-accent-primary-hover"
        >
          <Ticket className="size-3.5" />
          Add Ticket
        </button>
      </div>

      {/* Contextual Formatting Bar above selected items */}
      <div onPointerDown={(e) => e.stopPropagation()}>
        <SelectionFormattingBar
          selectedNodes={selectedNodes}
          selectedEdge={selectedEdge}
          onUpdateNodes={handleUpdateSelectedNodes}
          onUpdateEdge={handleUpdateEdge}
          onBringForward={handleBringForward}
          onSendBackward={handleSendBackward}
          onDuplicate={handleDuplicateSelection}
          onDelete={handleDeleteSelection}
          onConvertToTicket={(node) => {
            setConvertingNode(node);
            setTicketModalTab("create");
            setTicketModalOpen(true);
          }}
        />
      </div>

      {/* Left Vertical Miro Tool Dock + Undo/Redo */}
      <div onPointerDown={(e) => e.stopPropagation()}>
        <LeftToolDock
          activeTool={activeTool}
          activeShapeKind={activeShapeKind}
          activeStickyColor={activeStickyColor}
          activePenColor={activePenColor}
          activePenWidth={activePenWidth}
          activePenStyle={activePenStyle}
          stylusAutoDraw={stylusAutoDraw}
          canUndo={past.length > 0}
          canRedo={future.length > 0}
          onSelectTool={setActiveTool}
          onSelectShapeKind={setActiveShapeKind}
          onSelectStickyColor={setActiveStickyColor}
          onChangePenColor={setActivePenColor}
          onChangePenWidth={setActivePenWidth}
          onChangePenStyle={setActivePenStyle}
          onToggleStylusAutoDraw={() => setStylusAutoDraw((v) => !v)}
          onOpenTicketModal={() => {
            setConvertingNode(null);
            setPendingTicketDropPoint(null);
            setTicketModalTab("link");
            setTicketModalOpen(true);
          }}
          onUndo={handleUndo}
          onRedo={handleRedo}
        />
      </div>

      {/* Left Docked Architecture Shape Library Drawer (Miro / Lucidchart pattern) */}
      {archLibraryOpen && (
        <ArchLibraryDrawer
          defaultCurve={defaultEdgeCurve}
          defaultStrokeStyle={defaultEdgeStrokeStyle}
          onChangeConnectorDefaults={(curve, style) => {
            setDefaultEdgeCurve(curve);
            setDefaultEdgeStrokeStyle(style);
          }}
          onPlaceArchNode={handlePlaceArchNode}
          onPlaceGroupPreset={handlePlaceGroupPreset}
          onClose={() => setArchLibraryOpen(false)}
        />
      )}

      {/* Right Docked Eraser Diagram-as-Code & Claude AI Architect Drawer */}
      {codeAiOpen && (
        <ArchCodeAiDrawer
          nodes={nodes}
          edges={edges}
          isGenerating={isGeneratingArch}
          onGenerateWithAi={handleGenerateArchitecture}
          onApplyParsedDiagram={handleApplyParsedDiagram}
          onClose={() => setCodeAiOpen(false)}
        />
      )}

      {/* Right-Click Miro Context Menu */}
      {contextMenu && (
        <div
          onPointerDown={(e) => e.stopPropagation()}
          style={{ left: contextMenu.screenX, top: contextMenu.screenY }}
          className="text-xs shadow-2xl pointer-events-auto absolute z-50 w-52 rounded-xl border border-subtle bg-surface-1 py-1.5"
        >
          {contextNode ? (
            <>
              {(contextNode.type === "sticky" || contextNode.type === "shape" || contextNode.type === "text") && (
                <button
                  type="button"
                  onClick={() => {
                    setConvertingNode(contextNode);
                    setTicketModalTab("create");
                    setTicketModalOpen(true);
                    setContextMenu(null);
                  }}
                  className="flex w-full items-center gap-2 px-3 py-1.5 text-left font-medium text-accent-primary hover:bg-surface-2"
                >
                  <Ticket className="size-3.5" />
                  Convert to Plane Ticket
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  handleDuplicateSelection();
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
              >
                <Copy className="size-3.5 text-secondary" />
                Duplicate
              </button>
              <button
                type="button"
                onClick={() => {
                  handleBringForward();
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
              >
                <ArrowUpToLine className="size-3.5 text-secondary" />
                Bring to front
              </button>
              <button
                type="button"
                onClick={() => {
                  handleSendBackward();
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
              >
                <ArrowDownToLine className="size-3.5 text-secondary" />
                Send to back
              </button>
              <button
                type="button"
                onClick={() => {
                  handleUpdateSelectedNodes({ locked: !contextNode.locked });
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
              >
                {contextNode.locked ? (
                  <Unlock className="size-3.5 text-secondary" />
                ) : (
                  <Lock className="size-3.5 text-secondary" />
                )}
                {contextNode.locked ? "Unlock" : "Lock"}
              </button>
              <div className="bg-subtle my-1 h-px" />
              <button
                type="button"
                onClick={() => {
                  handleDeleteSelection();
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-danger-primary hover:bg-surface-2"
              >
                <Trash2 className="size-3.5" />
                Delete
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={() => {
                  createNodeAt("sticky", contextMenu.canvasPoint);
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
              >
                <StickyNote className="size-3.5 text-warning-primary" />
                Add sticky note here
              </button>
              <button
                type="button"
                onClick={() => {
                  createNodeAt("frame", contextMenu.canvasPoint);
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
              >
                <Frame className="size-3.5 text-secondary" />
                Add frame here
              </button>
              <button
                type="button"
                onClick={() => {
                  setConvertingNode(null);
                  setPendingTicketDropPoint(contextMenu.canvasPoint);
                  setTicketModalTab("link");
                  setTicketModalOpen(true);
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left font-medium text-accent-primary hover:bg-surface-2"
              >
                <Ticket className="size-3.5" />
                Link or create ticket here
              </button>
              <div className="bg-subtle my-1 h-px" />
              <button
                type="button"
                onClick={() => {
                  handleFitToScreen();
                  setContextMenu(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
              >
                <Maximize2 className="size-3.5 text-secondary" />
                Fit board to screen
              </button>
            </>
          )}
        </div>
      )}

      {/* Empty Canvas Welcome Hint */}
      {nodes.length === 0 && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <div className="shadow-sm pointer-events-auto flex max-w-md flex-col items-center rounded-2xl border border-dashed border-strong bg-surface-1/85 px-6 py-5 text-center backdrop-blur-xs">
            <p className="text-sm font-semibold text-primary">Your infinite planning canvas is ready</p>
            <p className="text-xs mt-1 text-tertiary">
              Drop sticky notes, shapes, frames, connectors, write with Apple Pencil / Pen, or link and create live
              Plane work items.
            </p>
            <div className="mt-3.5 flex flex-wrap justify-center gap-2">
              <button
                type="button"
                onPointerDown={(e) => e.stopPropagation()}
                onClick={() => setActiveTool("sticky")}
                className="text-xs rounded-lg border border-subtle bg-surface-1 px-3 py-1.5 font-medium text-primary hover:bg-surface-2"
              >
                + Sticky note (N)
              </button>
              <button
                type="button"
                onPointerDown={(e) => e.stopPropagation()}
                onClick={() => setActiveTool("draw")}
                className="text-xs rounded-lg border border-subtle bg-surface-1 px-3 py-1.5 font-medium text-primary hover:bg-surface-2"
              >
                Pen / Stylus (P)
              </button>
              <button
                type="button"
                onPointerDown={(e) => e.stopPropagation()}
                onClick={() => {
                  setConvertingNode(null);
                  setPendingTicketDropPoint(null);
                  setTicketModalTab("link");
                  setTicketModalOpen(true);
                }}
                className="text-xs inline-flex items-center gap-1.5 rounded-lg bg-accent-primary px-3 py-1.5 font-medium text-on-color hover:bg-accent-primary-hover"
              >
                <Ticket className="size-3.5" />
                Add Ticket (I)
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Bottom-Right Minimap & Zoom Control Pill (Miro signature) */}
      <div
        onPointerDown={(e) => e.stopPropagation()}
        className="pointer-events-none absolute right-3.5 bottom-3.5 z-30 flex flex-col items-end gap-2.5"
      >
        {showMinimap && (
          <CanvasMinimap nodes={nodes} viewport={viewport} containerSize={containerSize} onNavigate={setViewport} />
        )}

        <div className="pointer-events-auto flex items-center gap-1 rounded-xl border border-subtle bg-surface-1/95 px-2 py-1 shadow-[0_6px_24px_rgba(15,23,42,0.12)] backdrop-blur-sm">
          <button
            type="button"
            title="Fit to screen (0)"
            onClick={handleFitToScreen}
            className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
          >
            <Maximize2 className="size-3.5" />
          </button>
          <button
            type="button"
            title="Zoom out"
            onClick={() => handleZoomBy(0.85)}
            className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
          >
            <Minus className="size-3.5" />
          </button>
          <button
            type="button"
            title="Reset zoom to 100%"
            onClick={() => setViewport((v) => ({ ...v, zoom: 1 }))}
            className="text-xs min-w-[46px] rounded-lg px-1.5 py-1 text-center font-semibold text-primary hover:bg-surface-2"
          >
            {Math.round(viewport.zoom * 100)}%
          </button>
          <button
            type="button"
            title="Zoom in"
            onClick={() => handleZoomBy(1.18)}
            className="flex size-7 items-center justify-center rounded-lg text-secondary hover:bg-surface-2 hover:text-primary"
          >
            <Plus className="size-3.5" />
          </button>
          <div className="bg-subtle mx-0.5 h-4 w-px" />
          <button
            type="button"
            title="Toggle minimap"
            onClick={() => setShowMinimap((v) => !v)}
            className={cn(
              "flex size-7 items-center justify-center rounded-lg",
              showMinimap ? "bg-accent-subtle text-accent-primary" : "text-secondary hover:bg-surface-2"
            )}
          >
            <MapIcon className="size-3.5" />
          </button>
          <button
            type="button"
            title="Keyboard shortcuts (?)"
            onClick={() => setShowShortcuts((v) => !v)}
            className={cn(
              "flex size-7 items-center justify-center rounded-lg",
              showShortcuts ? "bg-accent-subtle text-accent-primary" : "text-secondary hover:bg-surface-2"
            )}
          >
            <HelpCircle className="size-3.5" />
          </button>
        </div>
      </div>

      {/* Keyboard Shortcuts Popover */}
      {showShortcuts && (
        <div
          onPointerDown={(e) => e.stopPropagation()}
          className="shadow-2xl pointer-events-auto absolute right-3.5 bottom-16 z-40 w-80 rounded-xl border border-subtle bg-surface-1 p-4"
        >
          <div className="mb-2.5 flex items-center justify-between">
            <h3 className="text-xs font-semibold text-primary">Shortcuts &amp; iPad / Stylus</h3>
            <button
              type="button"
              onClick={() => setShowShortcuts(false)}
              className="rounded p-0.5 text-tertiary hover:bg-surface-2"
            >
              <X className="size-3.5" />
            </button>
          </div>
          <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11px]">
            {[
              ["V", "Select"],
              ["H / Space", "Pan canvas"],
              ["N", "Sticky note"],
              ["S", "Shape"],
              ["T", "Text"],
              ["L", "Connector"],
              ["F", "Frame"],
              ["P", "Pen / Highlighter"],
              ["E", "Stroke eraser"],
              ["I", "Add / Link ticket"],
              ["0", "Fit to screen"],
              ["Cmd + Z", "Undo"],
              ["Cmd + D", "Duplicate"],
              ["Apple Pencil", "Auto-writes ink"],
              ["2-finger pinch", "Zoom & pan"],
              ["Right-click", "Context menu"],
            ].map(([key, desc]) => (
              <div key={key} className="flex items-center justify-between gap-2">
                <span className="text-secondary">{desc}</span>
                <kbd className="font-mono rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold text-primary">
                  {key}
                </kbd>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Embed Live Architecture Diagram / Board Modal */}
      <EmbedDiagramModal
        workspaceSlug={workspaceSlug}
        currentBoardId={boardId}
        isOpen={embedModalOpen}
        onClose={() => setEmbedModalOpen(false)}
        onSelectBoard={handleEmbedBoard}
      />

      {/* Link / Create Plane Ticket Modal */}
      <TicketPickerModal
        isOpen={ticketModalOpen}
        workspaceSlug={workspaceSlug}
        defaultProjectId={board?.project_id ?? null}
        existingIssueIds={existingIssueIds}
        initialTab={ticketModalTab}
        initialCreateTitle={convertingNode && "text" in convertingNode ? convertingNode.text.slice(0, 200) : ""}
        convertingNodeLabel={convertingNode ? convertingNode.type : null}
        onClose={() => {
          setTicketModalOpen(false);
          setConvertingNode(null);
          setPendingTicketDropPoint(null);
        }}
        onLinkIssues={handleLinkIssues}
        onCreatedIssue={handleCreatedIssue}
      />
    </div>
  );
});
