import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertIcon,
  BrandLogoIcon,
  CheckIcon,
  CopyIcon,
  InboxIcon,
  PlusIcon,
  RefreshIcon,
  RotateCcwIcon,
  SendIcon,
  SparklesIcon,
  ToolIcon,
  TrashIcon,
} from "./components/Icons";

type Priority = "low" | "normal" | "high";
type TaskStatus = "open" | "completed";
type StatusFilter = "all" | TaskStatus;

type Task = {
  id: number;
  title: string;
  priority: Priority;
  status: TaskStatus;
};

type ToolActivity = {
  call_id: string;
  tool: string;
  ok: boolean;
  error_code: string | null;
  duration_ms: number;
};

type ChatMessage =
  | { id: string; role: "user"; text: string }
  | {
      id: string;
      role: "assistant";
      text: string;
      status: string;
      traceId: string;
      toolActivity: ToolActivity[];
    }
  | {
      id: string;
      role: "error";
      title: string;
      message: string;
      kind: "warning" | "error";
    };

type HealthState = "checking" | "connected" | "unreachable";

const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const MAX_INPUT_CHARS = 2000;

const EXAMPLE_PROMPTS = [
  { text: "Add a high priority task to review open pull requests", tool: "create_task" },
  { text: "List all open tasks", tool: "list_tasks" },
  { text: "Mark task #1 as completed", tool: "update_task" },
];

const ALLOWLISTED_TOOLS = [
  { name: "create_task", desc: "Create a new task with title & priority" },
  { name: "list_tasks", desc: "List tasks filtered by status" },
  { name: "update_task", desc: "Mark a task open or completed by ID" },
];

function getTraceStatusClass(status: string): string {
  if (status === "ok") return "trace-status--ok";
  if (status === "hop_limit" || status === "quarantined" || status === "budget_rejected") {
    return "trace-status--warn";
  }
  return "trace-status--error";
}

function makeId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export default function App() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [health, setHealth] = useState<HealthState>("checking");
  const [refreshing, setRefreshing] = useState(false);

  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState<Priority>("normal");
  const [creating, setCreating] = useState(false);
  const [taskError, setTaskError] = useState("");
  const [togglingId, setTogglingId] = useState<number | null>(null);

  const [prompt, setPrompt] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
  const [copiedTraceId, setCopiedTraceId] = useState<string | null>(null);

  const streamEndRef = useRef<HTMLDivElement | null>(null);
  const promptInputRef = useRef<HTMLInputElement | null>(null);

  const checkHealthAndLoadTasks = useCallback(async (showSpinner = false) => {
    if (showSpinner) setRefreshing(true);
    try {
      const [healthRes, tasksRes] = await Promise.all([
        fetch(`${API}/api/health`),
        fetch(`${API}/api/tasks?status=all`),
      ]);
      if (healthRes.ok) {
        setHealth("connected");
      } else {
        setHealth("unreachable");
      }
      if (tasksRes.ok) {
        const data = await tasksRes.json();
        setTasks(Array.isArray(data.tasks) ? data.tasks : []);
        setTaskError("");
      } else {
        setTaskError("Failed to load tasks from the backend API.");
      }
    } catch {
      setHealth("unreachable");
      setTaskError("Backend API is unreachable. Check that the server is running.");
    } finally {
      if (showSpinner) setRefreshing(false);
    }
  }, []);

  const loadTasks = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/tasks?status=all`);
      if (res.ok) {
        const data = await res.json();
        setTasks(Array.isArray(data.tasks) ? data.tasks : []);
        setHealth("connected");
      } else {
        setTaskError("Could not refresh tasks.");
      }
    } catch {
      setHealth("unreachable");
      setTaskError("Backend API is unreachable.");
    }
  }, []);

  useEffect(() => {
    checkHealthAndLoadTasks();
  }, [checkHealthAndLoadTasks]);

  useEffect(() => {
    streamEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, chatLoading]);

  const counts = useMemo(() => {
    const total = tasks.length;
    const completed = tasks.filter((t) => t.status === "completed").length;
    const open = total - completed;
    const highOpen = tasks.filter((t) => t.status === "open" && t.priority === "high").length;
    const completionPct = total === 0 ? 0 : Math.round((completed / total) * 100);
    return { total, open, completed, highOpen, completionPct };
  }, [tasks]);

  const filteredTasks = useMemo(() => {
    if (filter === "all") return tasks;
    return tasks.filter((t) => t.status === filter);
  }, [tasks, filter]);

  const createTask = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanTitle = title.trim();
    if (!cleanTitle) {
      setTaskError("Please enter a task title before adding.");
      return;
    }
    setCreating(true);
    setTaskError("");
    try {
      const res = await fetch(`${API}/api/tasks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: cleanTitle, priority }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => null);
        setTaskError(data?.detail?.error?.message || "Could not create task.");
      } else {
        setTitle("");
        await loadTasks();
      }
    } catch {
      setHealth("unreachable");
      setTaskError("Could not reach backend API to create task.");
    } finally {
      setCreating(false);
    }
  };

  const toggleTask = async (task: Task) => {
    const next: TaskStatus = task.status === "open" ? "completed" : "open";
    setTogglingId(task.id);
    setTaskError("");
    try {
      const res = await fetch(`${API}/api/tasks/${task.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: next }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => null);
        setTaskError(data?.detail?.error?.message || `Could not update task #${task.id}.`);
      } else {
        await loadTasks();
      }
    } catch {
      setHealth("unreachable");
      setTaskError("Could not reach backend API to update task.");
    } finally {
      setTogglingId(null);
    }
  };

  const sendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanPrompt = prompt.trim();
    if (!cleanPrompt || chatLoading) return;

    setMessages((prev) => [...prev, { id: makeId(), role: "user", text: cleanPrompt }]);
    setPrompt("");
    setChatLoading(true);

    try {
      const res = await fetch(`${API}/api/agent/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: cleanPrompt }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const code = data?.detail?.error?.code;
        const isUnconfigured = res.status === 503 || code === "provider_unconfigured";
        setMessages((prev) => [
          ...prev,
          {
            id: makeId(),
            role: "error",
            kind: isUnconfigured ? "warning" : "error",
            title: isUnconfigured ? "AI Provider Not Configured" : "Assistant Request Failed",
            message: isUnconfigured
              ? `${data?.detail?.error?.message || "OPENAI_API_KEY is not set."} Add your API key in backend/.env to enable tool calling. You can still manage tasks directly on the left.`
              : data?.detail?.error?.message || "An unexpected error occurred while running the assistant.",
          },
        ]);
      } else {
        setMessages((prev) => [
          ...prev,
          {
            id: makeId(),
            role: "assistant",
            text: data.answer || "Done.",
            status: data.status || "ok",
            traceId: data.trace_id || "",
            toolActivity: Array.isArray(data.tool_activity) ? data.tool_activity : [],
          },
        ]);
        await loadTasks();
      }
    } catch {
      setHealth("unreachable");
      setMessages((prev) => [
        ...prev,
        {
          id: makeId(),
          role: "error",
          kind: "error",
          title: "Connection Error",
          message: "Could not reach the backend API. Verify that the server is running and try again.",
        },
      ]);
    } finally {
      setChatLoading(false);
    }
  };

  const applyExamplePrompt = (text: string) => {
    setPrompt(text);
    promptInputRef.current?.focus();
  };

  const copyTraceId = async (traceId: string) => {
    try {
      await navigator.clipboard.writeText(traceId);
      setCopiedTraceId(traceId);
      setTimeout(() => setCopiedTraceId((curr) => (curr === traceId ? null : curr)), 1800);
    } catch {
      // Clipboard API may be unavailable in restricted contexts.
    }
  };

  const overBudget = prompt.length > MAX_INPUT_CHARS;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-mark">
              <BrandLogoIcon size={20} />
            </div>
            <div className="brand-text">
              <h1 className="brand-title">Task Assistant</h1>
              <p className="brand-subtitle">Structured Function-Calling Workspace</p>
            </div>
          </div>

          <div className="topbar-actions">
            <div
              className={`status-pill ${
                health === "connected"
                  ? "status-pill--ok"
                  : health === "unreachable"
                  ? "status-pill--error"
                  : ""
              }`}
              role="status"
              aria-live="polite"
            >
              <span className="status-dot" />
              <span className="status-pill-text">
                {health === "connected"
                  ? "API & DB connected"
                  : health === "unreachable"
                  ? "API unreachable"
                  : "Connecting…"}
              </span>
            </div>
            <button
              type="button"
              className="icon-btn"
              onClick={() => checkHealthAndLoadTasks(true)}
              disabled={refreshing}
              title="Refresh tasks and connection status"
              aria-label="Refresh tasks and connection status"
            >
              <RefreshIcon size={15} className={refreshing ? "spin" : ""} />
            </button>
          </div>
        </div>
      </header>

      <main className="container">
        <section className="kpi-grid" aria-label="Task summary metrics">
          <div className="kpi-card">
            <div className="kpi-label">
              <span>Total Tasks</span>
              <span className="kpi-dot kpi-dot--brand" />
            </div>
            <div className="kpi-value-row">
              <span className="kpi-value">{counts.total}</span>
              <span className="kpi-meta">All records</span>
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>Open</span>
              <span className="kpi-dot kpi-dot--info" />
            </div>
            <div className="kpi-value-row">
              <span className="kpi-value">{counts.open}</span>
              <span className="kpi-meta">Active items</span>
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>Completed</span>
              <span className="kpi-dot kpi-dot--success" />
            </div>
            <div className="kpi-value-row">
              <span className="kpi-value">{counts.completed}</span>
              <span className="kpi-meta">{counts.completionPct}% done</span>
            </div>
            <div className="progress-track" aria-hidden="true">
              <div className="progress-fill" style={{ width: `${counts.completionPct}%` }} />
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>High Priority</span>
              <span className="kpi-dot kpi-dot--danger" />
            </div>
            <div className="kpi-value-row">
              <span className="kpi-value">{counts.highOpen}</span>
              <span className="kpi-meta">Open urgent</span>
            </div>
          </div>
        </section>

        <div className="workspace">
          {/* Left Panel: Task Board */}
          <section className="panel" aria-labelledby="tasks-heading">
            <div className="panel-header">
              <div className="panel-heading-group">
                <div>
                  <div className="panel-title-row">
                    <h2 id="tasks-heading" className="panel-title">Tasks</h2>
                    <span className="count-chip">{filteredTasks.length}</span>
                  </div>
                  <p className="panel-subtitle">Create, filter, and complete tasks directly or via AI.</p>
                </div>
              </div>

              <div className="segmented" role="tablist" aria-label="Filter tasks by status">
                {(["all", "open", "completed"] as StatusFilter[]).map((key) => {
                  const count =
                    key === "all" ? counts.total : key === "open" ? counts.open : counts.completed;
                  return (
                    <button
                      key={key}
                      type="button"
                      role="tab"
                      aria-selected={filter === key}
                      className={`segmented-btn ${filter === key ? "segmented-btn--active" : ""}`}
                      onClick={() => setFilter(key)}
                    >
                      <span>{key.charAt(0).toUpperCase() + key.slice(1)}</span>
                      <span className="segmented-count">{count}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="task-form-wrap">
              <form onSubmit={createTask} className="task-form" noValidate>
                <input
                  className="input-field"
                  value={title}
                  onChange={(e) => {
                    setTitle(e.target.value);
                    if (taskError) setTaskError("");
                  }}
                  placeholder="Add a new task title (e.g. Finalize API schema)…"
                  maxLength={200}
                  aria-label="New task title"
                />
                <select
                  className="select-field"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as Priority)}
                  aria-label="Task priority"
                >
                  <option value="low">Low priority</option>
                  <option value="normal">Normal priority</option>
                  <option value="high">High priority</option>
                </select>
                <button type="submit" className="btn-primary" disabled={creating}>
                  <PlusIcon size={16} />
                  <span>{creating ? "Adding…" : "Add Task"}</span>
                </button>
              </form>

              {taskError && (
                <div className="banner banner--error task-form-banner" role="alert">
                  <AlertIcon size={16} className="banner-icon" />
                  <div className="banner-body">
                    <span>{taskError}</span>
                  </div>
                </div>
              )}
            </div>

            {filteredTasks.length === 0 ? (
              <div className="empty-state">
                <div className="empty-icon">
                  <InboxIcon size={26} />
                </div>
                <h3 className="empty-title">
                  {tasks.length === 0 ? "No tasks yet" : `No ${filter} tasks`}
                </h3>
                <p className="empty-desc">
                  {tasks.length === 0
                    ? "Add your first task above, or ask the AI Task Assistant to create one using function calling."
                    : `Try switching the filter tab to see tasks in other statuses.`}
                </p>
              </div>
            ) : (
              <ul className="task-list">
                {filteredTasks.map((task) => {
                  const isCompleted = task.status === "completed";
                  const isBusy = togglingId === task.id;
                  return (
                    <li
                      key={task.id}
                      className={`task-row ${isCompleted ? "task-row--completed" : ""}`}
                    >
                      <div className="task-main">
                        <button
                          type="button"
                          className={`check-toggle ${isCompleted ? "check-toggle--checked" : ""}`}
                          onClick={() => toggleTask(task)}
                          disabled={isBusy}
                          aria-label={
                            isCompleted
                              ? `Reopen task #${task.id}: ${task.title}`
                              : `Mark task #${task.id} completed: ${task.title}`
                          }
                        >
                          {isCompleted && <CheckIcon size={13} />}
                        </button>

                        <div className="task-content">
                          <div className="task-title-line">
                            <span className="task-id">#{task.id}</span>
                            <span className="task-title" title={task.title}>
                              {task.title}
                            </span>
                          </div>
                          <div className="task-meta">
                            <span className={`badge badge--${task.priority}`}>
                              <span className="badge-dot" />
                              {task.priority}
                            </span>
                            <span className={`badge badge--${task.status}`}>
                              {task.status}
                            </span>
                          </div>
                        </div>
                      </div>

                      <button
                        type="button"
                        className={`task-action-btn ${isCompleted ? "task-action-btn--reopen" : ""}`}
                        onClick={() => toggleTask(task)}
                        disabled={isBusy}
                      >
                        {isCompleted ? (
                          <>
                            <RotateCcwIcon size={13} />
                            <span>Reopen</span>
                          </>
                        ) : (
                          <>
                            <CheckIcon size={13} />
                            <span>Complete</span>
                          </>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}

            <div className="panel-footer">
              <span>
                Showing <strong>{filteredTasks.length}</strong> of <strong>{counts.total}</strong>{" "}
                {counts.total === 1 ? "task" : "tasks"}
              </span>
              <span className="mono">{API || "same-origin /api proxy"}</span>
            </div>
          </section>

          {/* Right Panel: AI Task Assistant */}
          <section className="panel panel--assistant" aria-labelledby="assistant-heading">
            <div className="panel-header">
              <div className="panel-heading-group">
                <div className="panel-icon">
                  <SparklesIcon size={17} />
                </div>
                <div>
                  <h2 id="assistant-heading" className="panel-title">AI Task Assistant</h2>
                  <p className="panel-subtitle">Runs allowlisted tools with structured trace logs.</p>
                </div>
              </div>

              <div className="assistant-header-right">
                <span className="feature-badge">
                  <ToolIcon size={12} />
                  <span>Function Calling</span>
                </span>
                {messages.length > 0 && (
                  <button
                    type="button"
                    className="icon-btn icon-btn--compact"
                    onClick={() => setMessages([])}
                    title="Clear conversation"
                    aria-label="Clear conversation"
                  >
                    <TrashIcon size={13} />
                    <span>Clear</span>
                  </button>
                )}
              </div>
            </div>

            <div className="chat-stream" role="log" aria-live="polite" aria-label="Assistant conversation">
              {messages.length === 0 && !chatLoading ? (
                <div className="welcome-card">
                  <h3 className="welcome-title">
                    <SparklesIcon size={15} />
                    <span>Ask in natural language</span>
                  </h3>
                  <p className="welcome-text">
                    The assistant translates your request into validated JSON Schema tool calls,
                    executes them safely against the task database, and displays each call trace
                    with latency and status.
                  </p>
                  <div className="prompt-chips">
                    {EXAMPLE_PROMPTS.map((item) => (
                      <button
                        key={item.text}
                        type="button"
                        className="prompt-chip"
                        onClick={() => applyExamplePrompt(item.text)}
                      >
                        <span>“{item.text}”</span>
                        <span className="prompt-chip-tag">{item.tool}</span>
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((msg) => {
                  if (msg.role === "user") {
                    return (
                      <div key={msg.id} className="msg msg--user">
                        <span className="msg-label">You</span>
                        <div className="bubble bubble--user">{msg.text}</div>
                      </div>
                    );
                  }

                  if (msg.role === "error") {
                    return (
                      <div key={msg.id} className="msg msg--assistant">
                        <span className="msg-label">System</span>
                        <div
                          className={`banner ${
                            msg.kind === "warning" ? "banner--warning" : "banner--error"
                          }`}
                          role="alert"
                        >
                          <AlertIcon size={16} className="banner-icon" />
                          <div className="banner-body">
                            <strong>{msg.title}</strong>
                            <span>{msg.message}</span>
                          </div>
                        </div>
                      </div>
                    );
                  }

                  const totalMs = msg.toolActivity.reduce((acc, a) => acc + (a.duration_ms || 0), 0);

                  return (
                    <div key={msg.id} className="msg msg--assistant">
                      <span className="msg-label">Assistant</span>
                      <div className="bubble bubble--assistant">{msg.text}</div>

                      <div className="trace-card">
                        <div className="trace-header">
                          <div className="trace-header-left">
                            <ToolIcon size={12} />
                            <span>
                              Tool Activity ({msg.toolActivity.length}
                              {msg.toolActivity.length > 0
                                ? ` · ${totalMs.toFixed(1)} ms`
                                : ""}
                              )
                            </span>
                            <span className={`trace-status ${getTraceStatusClass(msg.status)}`}>
                              {msg.status}
                            </span>
                          </div>

                          {msg.traceId && (
                            <button
                              type="button"
                              className="trace-id-btn"
                              onClick={() => copyTraceId(msg.traceId)}
                              title="Copy trace ID"
                            >
                              <CopyIcon size={11} />
                              <span>
                                {copiedTraceId === msg.traceId
                                  ? "Copied!"
                                  : `trace:${msg.traceId}`}
                              </span>
                            </button>
                          )}
                        </div>

                        {msg.toolActivity.length === 0 ? (
                          <div className="trace-empty">No tool calls were required for this turn.</div>
                        ) : (
                          <ul className="trace-list">
                            {msg.toolActivity.map((act) => (
                              <li key={act.call_id} className="trace-row">
                                <div className="trace-row-left">
                                  <span
                                    className={`trace-outcome-icon ${
                                      act.ok
                                        ? "trace-outcome-icon--ok"
                                        : "trace-outcome-icon--err"
                                    }`}
                                    aria-label={act.ok ? "Success" : "Error"}
                                  >
                                    {act.ok ? <CheckIcon size={11} /> : <AlertIcon size={11} />}
                                  </span>
                                  <code className="tool-name">{act.tool}</code>
                                  <span
                                    className={`trace-outcome-text ${
                                      act.ok ? "" : "trace-outcome-text--err"
                                    }`}
                                  >
                                    {act.ok ? "Executed" : `Error (${act.error_code || "unknown"})`}
                                  </span>
                                </div>
                                <span className="trace-duration">{act.duration_ms} ms</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  );
                })
              )}

              {chatLoading && (
                <div className="msg msg--assistant">
                  <span className="msg-label">Assistant</span>
                  <div className="thinking-bubble">
                    <span className="typing-dots" aria-hidden="true">
                      <span />
                      <span />
                      <span />
                    </span>
                    <span>Running tool-calling loop…</span>
                  </div>
                </div>
              )}
              <div ref={streamEndRef} />
            </div>

            <div className="composer-wrap">
              <form onSubmit={sendChat} className="composer-form">
                <input
                  ref={promptInputRef}
                  className="input-field"
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  placeholder="Ask to create, list, or complete tasks…"
                  disabled={chatLoading}
                  aria-label="Message for AI Task Assistant"
                />
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={chatLoading || !prompt.trim() || overBudget}
                >
                  <SendIcon size={15} />
                  <span>{chatLoading ? "Running…" : "Send"}</span>
                </button>
              </form>

              <div className="composer-meta">
                <div className="tool-legend" aria-label="Allowlisted tools">
                  {ALLOWLISTED_TOOLS.map((tool) => (
                    <span key={tool.name} className="legend-pill" title={tool.desc}>
                      {tool.name}
                    </span>
                  ))}
                </div>
                <span className={`char-counter ${overBudget ? "char-counter--warn" : ""}`}>
                  {prompt.length}/{MAX_INPUT_CHARS}
                </span>
              </div>
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}
