import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIcon,
  AlertIcon,
  BrandLogoIcon,
  CheckIcon,
  CopyIcon,
  InboxIcon,
  LockIcon,
  LogOutIcon,
  PlusIcon,
  RefreshIcon,
  RotateCcwIcon,
  SendIcon,
  ShieldIcon,
  SparklesIcon,
  ToolIcon,
  TrashIcon,
  UsersIcon,
} from "./components/Icons";

type Role = "admin" | "manager" | "member" | "viewer";
type Priority = "low" | "normal" | "high";
type TaskStatus = "open" | "completed";
type StatusFilter = "all" | TaskStatus;
type ActiveTab = "workspace" | "traces" | "users";

type UserProfile = {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  created_at?: string | null;
  permissions?: string[];
  allowed_tools?: string[];
};

type RoleInfo = {
  role: Role;
  description: string;
  permissions: string[];
  allowed_tools: string[];
};

type DemoAccount = {
  email: string;
  full_name: string;
  role: Role;
  password: string;
};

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

type TraceRecord = {
  filename: string;
  trace_id: string;
  event_count: number;
  tool_calls: number;
  errors: number;
  events: Array<{
    timestamp?: string;
    event?: string;
    call_id?: string;
    tool_name?: string;
    actor_role?: string;
    ok?: boolean;
    error_code?: string | null;
    duration_ms?: number;
    hop?: number;
  }>;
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
const TOKEN_KEY = "task_assistant_token";
const MAX_INPUT_CHARS = 2000;

const EXAMPLE_PROMPTS = [
  { text: "Add a high priority task to review open pull requests", tool: "create_task" },
  { text: "List all open tasks", tool: "list_tasks" },
  { text: "Mark task #1 as completed", tool: "update_task" },
];

const ALL_TOOLS = [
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
  const [token, setToken] = useState<string>(() => localStorage.getItem(TOKEN_KEY) || "");
  const [user, setUser] = useState<UserProfile | null>(null);
  const [rolesMatrix, setRolesMatrix] = useState<RoleInfo[]>([]);
  const [demoAccounts, setDemoAccounts] = useState<DemoAccount[]>([]);
  const [authBooting, setAuthBooting] = useState<boolean>(true);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authEmail, setAuthEmail] = useState("");
  const [authName, setAuthName] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authError, setAuthError] = useState("");
  const [authLoading, setAuthLoading] = useState(false);

  const [activeTab, setActiveTab] = useState<ActiveTab>("workspace");
  const [health, setHealth] = useState<HealthState>("checking");
  const [refreshing, setRefreshing] = useState(false);

  const [tasks, setTasks] = useState<Task[]>([]);
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState<Priority>("normal");
  const [creating, setCreating] = useState(false);
  const [taskError, setTaskError] = useState("");
  const [togglingId, setTogglingId] = useState<number | null>(null);

  const [prompt, setPrompt] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
  const [copiedTraceId, setCopiedTraceId] = useState<string | null>(null);

  const [traces, setTraces] = useState<TraceRecord[]>([]);
  const [usersList, setUsersList] = useState<UserProfile[]>([]);
  const [adminError, setAdminError] = useState("");

  const streamEndRef = useRef<HTMLDivElement | null>(null);
  const promptInputRef = useRef<HTMLInputElement | null>(null);

  const perms = useMemo(() => new Set(user?.permissions || []), [user]);
  const canCreate = perms.has("tasks:create");
  const canUpdate = perms.has("tasks:update");
  const canDelete = perms.has("tasks:delete");
  const canChat = perms.has("agent:chat");
  const canReadTraces = perms.has("traces:read");
  const canManageUsers = perms.has("users:manage");

  const signOut = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    setToken("");
    setUser(null);
    setTasks([]);
    setMessages([]);
    setTraces([]);
    setUsersList([]);
    setActiveTab("workspace");
    setTaskError("");
    setAdminError("");
  }, []);

  const authFetch = useCallback(
    async (path: string, init: RequestInit = {}) => {
      const headers = new Headers(init.headers || {});
      if (token) headers.set("Authorization", `Bearer ${token}`);
      if (init.body && !headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
      }
      const res = await fetch(`${API}${path}`, { ...init, headers });
      if (res.status === 401 && token) {
        signOut();
      }
      return res;
    },
    [token, signOut]
  );

  // Load public role metadata, demo accounts & health on startup
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [hRes, rRes, dRes] = await Promise.all([
          fetch(`${API}/api/health`),
          fetch(`${API}/api/auth/roles`),
          fetch(`${API}/api/auth/demo-accounts`),
        ]);
        if (!active) return;
        setHealth(hRes.ok ? "connected" : "unreachable");
        if (rRes.ok) {
          const data = await rRes.json();
          setRolesMatrix(Array.isArray(data.roles) ? data.roles : []);
        }
        if (dRes.ok) {
          const data = await dRes.json();
          setDemoAccounts(data.enabled && Array.isArray(data.accounts) ? data.accounts : []);
        }
      } catch {
        if (active) setHealth("unreachable");
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  // Validate stored token and load user profile
  useEffect(() => {
    if (!token) {
      setUser(null);
      setAuthBooting(false);
      return;
    }
    let active = true;
    setAuthBooting(true);
    (async () => {
      try {
        const res = await fetch(`${API}/api/auth/me`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!active) return;
        if (res.ok) {
          const data = await res.json();
          setUser(data.user);
          setHealth("connected");
        } else {
          signOut();
        }
      } catch {
        if (active) setHealth("unreachable");
      } finally {
        if (active) setAuthBooting(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [token, signOut]);

  const loadTasks = useCallback(async () => {
    if (!token) return;
    try {
      const res = await authFetch("/api/tasks?status=all");
      if (res.ok) {
        const data = await res.json();
        setTasks(Array.isArray(data.tasks) ? data.tasks : []);
        setHealth("connected");
      } else if (res.status !== 401) {
        const data = await res.json().catch(() => null);
        setTaskError(data?.detail?.error?.message || "Could not refresh tasks.");
      }
    } catch {
      setHealth("unreachable");
      setTaskError("Backend API is unreachable.");
    }
  }, [authFetch, token]);

  const loadTraces = useCallback(async () => {
    if (!token || !canReadTraces) return;
    try {
      const res = await authFetch("/api/traces");
      if (res.ok) {
        const data = await res.json();
        setTraces(Array.isArray(data.traces) ? data.traces : []);
      }
    } catch {
      // handled via global health state
    }
  }, [authFetch, token, canReadTraces]);

  const loadUsers = useCallback(async () => {
    if (!token || !canManageUsers) return;
    try {
      const res = await authFetch("/api/users");
      if (res.ok) {
        const data = await res.json();
        setUsersList(Array.isArray(data.users) ? data.users : []);
        setAdminError("");
      }
    } catch {
      setAdminError("Could not load users.");
    }
  }, [authFetch, token, canManageUsers]);

  const refreshAll = useCallback(
    async (showSpinner = false) => {
      if (showSpinner) setRefreshing(true);
      try {
        const hRes = await fetch(`${API}/api/health`);
        setHealth(hRes.ok ? "connected" : "unreachable");
      } catch {
        setHealth("unreachable");
      }
      await Promise.all([loadTasks(), loadTraces(), loadUsers()]);
      if (showSpinner) setRefreshing(false);
    },
    [loadTasks, loadTraces, loadUsers]
  );

  useEffect(() => {
    if (user) {
      loadTasks();
      if (canReadTraces) loadTraces();
      if (canManageUsers) loadUsers();
    }
  }, [user, loadTasks, loadTraces, loadUsers, canReadTraces, canManageUsers]);

  useEffect(() => {
    if (activeTab === "users" && !canManageUsers) {
      setActiveTab("workspace");
    } else if (activeTab === "traces" && !canReadTraces) {
      setActiveTab("workspace");
    }
  }, [activeTab, canManageUsers, canReadTraces]);

  useEffect(() => {
    streamEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, chatLoading]);

  const loginWithCredentials = async (email: string, password: string) => {
    setAuthError("");
    setAuthLoading(true);
    try {
      const res = await fetch(`${API}/api/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setAuthError(
          data?.detail?.error?.message ||
            data?.detail?.[0]?.msg ||
            "Authentication failed. Please check your details."
        );
      } else {
        localStorage.setItem(TOKEN_KEY, data.access_token);
        setToken(data.access_token);
        setUser(data.user);
        setAuthPassword("");
        setHealth("connected");
      }
    } catch {
      setHealth("unreachable");
      setAuthError("Could not reach backend API. Verify the server is running.");
    } finally {
      setAuthLoading(false);
    }
  };

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (authMode === "login") {
      await loginWithCredentials(authEmail, authPassword);
      return;
    }
    setAuthError("");
    setAuthLoading(true);
    try {
      const res = await fetch(`${API}/api/auth/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: authEmail.trim(),
          full_name: authName.trim(),
          password: authPassword,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setAuthError(
          data?.detail?.error?.message ||
            data?.detail?.[0]?.msg ||
            "Registration failed. Please check your details."
        );
      } else {
        localStorage.setItem(TOKEN_KEY, data.access_token);
        setToken(data.access_token);
        setUser(data.user);
        setAuthPassword("");
        setHealth("connected");
      }
    } catch {
      setHealth("unreachable");
      setAuthError("Could not reach backend API. Verify the server is running.");
    } finally {
      setAuthLoading(false);
    }
  };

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
    if (!canCreate) return;
    const cleanTitle = title.trim();
    if (!cleanTitle) {
      setTaskError("Please enter a task title before adding.");
      return;
    }
    setCreating(true);
    setTaskError("");
    try {
      const res = await authFetch("/api/tasks", {
        method: "POST",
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
    if (!canUpdate) return;
    const next: TaskStatus = task.status === "open" ? "completed" : "open";
    setTogglingId(task.id);
    setTaskError("");
    try {
      const res = await authFetch(`/api/tasks/${task.id}`, {
        method: "PATCH",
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

  const handleDeleteTask = async (task: Task) => {
    if (!canDelete) return;
    setTogglingId(task.id);
    setTaskError("");
    try {
      const res = await authFetch(`/api/tasks/${task.id}`, { method: "DELETE" });
      if (!res.ok) {
        const data = await res.json().catch(() => null);
        setTaskError(data?.detail?.error?.message || `Could not delete task #${task.id}.`);
      } else {
        await loadTasks();
      }
    } catch {
      setHealth("unreachable");
      setTaskError("Could not reach backend API to delete task.");
    } finally {
      setTogglingId(null);
    }
  };

  const sendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canChat) return;
    const cleanPrompt = prompt.trim();
    if (!cleanPrompt || chatLoading) return;

    setMessages((prev) => [...prev, { id: makeId(), role: "user", text: cleanPrompt }]);
    setPrompt("");
    setChatLoading(true);

    try {
      const res = await authFetch("/api/agent/chat", {
        method: "POST",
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
              ? `${data?.detail?.error?.message || "OPENAI_API_KEY is not set."} Add your API key in .env to enable live tool calling. You can still manage tasks on the left.`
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
        await Promise.all([loadTasks(), loadTraces()]);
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
          message: "Could not reach the backend API. Verify the server is running and try again.",
        },
      ]);
    } finally {
      setChatLoading(false);
    }
  };

  const handleUpdateUserRole = async (target: UserProfile, updates: { role?: Role; is_active?: boolean }) => {
    setAdminError("");
    try {
      const res = await authFetch(`/api/users/${target.id}/role`, {
        method: "PATCH",
        body: JSON.stringify(updates),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setAdminError(data?.detail?.error?.message || "Could not update user role.");
      } else {
        await loadUsers();
        if (target.id === user?.id) {
          setUser(data.user);
        }
      }
    } catch {
      setAdminError("Could not reach backend API.");
    }
  };

  const copyTraceId = async (traceId: string) => {
    try {
      await navigator.clipboard.writeText(traceId);
      setCopiedTraceId(traceId);
      setTimeout(() => setCopiedTraceId((curr) => (curr === traceId ? null : curr)), 1800);
    } catch {
      // Clipboard may be unavailable.
    }
  };

  const overBudget = prompt.length > MAX_INPUT_CHARS;

  // ─── Unauthenticated Sign In / Register View ──────────────────────
  if (authBooting) {
    return (
      <div className="auth-shell">
        <div className="thinking-bubble">
          <span className="typing-dots" aria-hidden="true"><span /><span /><span /></span>
          <span>Checking session…</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="auth-shell">
        <div className="auth-card">
          <div className="auth-brand">
            <div className="brand-mark">
              <BrandLogoIcon size={20} />
            </div>
            <div>
              <h1 className="brand-title">Task Assistant</h1>
              <p className="brand-subtitle">RBAC-Protected Function-Calling Workspace</p>
            </div>
          </div>

          <div className="auth-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={authMode === "login"}
              className={`segmented-btn ${authMode === "login" ? "segmented-btn--active" : ""}`}
              onClick={() => { setAuthMode("login"); setAuthError(""); }}
              style={{ justifyContent: "center" }}
            >
              Sign In
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={authMode === "register"}
              className={`segmented-btn ${authMode === "register" ? "segmented-btn--active" : ""}`}
              onClick={() => { setAuthMode("register"); setAuthError(""); }}
              style={{ justifyContent: "center" }}
            >
              Create Account
            </button>
          </div>

          <form onSubmit={handleAuthSubmit} className="auth-form">
            {authMode === "register" && (
              <div className="form-field">
                <label className="form-label" htmlFor="auth-name">Full Name</label>
                <input
                  id="auth-name"
                  className="input-field"
                  value={authName}
                  onChange={(e) => setAuthName(e.target.value)}
                  placeholder="Alex Rivera"
                  required
                />
              </div>
            )}

            <div className="form-field">
              <label className="form-label" htmlFor="auth-email">Email Address</label>
              <input
                id="auth-email"
                type="email"
                className="input-field"
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                placeholder="you@example.com"
                required
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="auth-password">Password</label>
              <input
                id="auth-password"
                type="password"
                className="input-field"
                value={authPassword}
                onChange={(e) => setAuthPassword(e.target.value)}
                placeholder={authMode === "register" ? "Minimum 8 characters" : "Enter password"}
                minLength={8}
                required
              />
            </div>

            {authError && (
              <div className="banner banner--error" role="alert">
                <AlertIcon size={16} className="banner-icon" />
                <div className="banner-body"><span>{authError}</span></div>
              </div>
            )}

            <button type="submit" className="btn-primary" disabled={authLoading}>
              <ShieldIcon size={15} />
              <span>
                {authLoading
                  ? "Authenticating…"
                  : authMode === "login"
                  ? "Sign In"
                  : "Create Account"}
              </span>
            </button>
          </form>

          <div className="auth-note">
            <LockIcon size={14} className="banner-icon" />
            <span>
              The <strong>first registered account</strong> automatically becomes{" "}
              <strong>Admin</strong>. Additional accounts start as <strong>Member</strong> and
              can be reassigned by an Admin.
            </span>
          </div>
        </div>

        {demoAccounts.length > 0 && (
          <div className="demo-accounts-card">
            <div className="role-matrix-header">
              <UsersIcon size={14} />
              <span>Quick Demo Login — Click any role to sign in instantly</span>
            </div>
            <div className="demo-accounts-grid">
              {demoAccounts.map((acct) => (
                <button
                  key={acct.email}
                  type="button"
                  className="demo-account-btn"
                  disabled={authLoading}
                  onClick={() => {
                    setAuthMode("login");
                    setAuthEmail(acct.email);
                    setAuthPassword(acct.password);
                    loginWithCredentials(acct.email, acct.password);
                  }}
                >
                  <div className="demo-account-top">
                    <span className="demo-account-name">{acct.full_name}</span>
                    <span className={`role-badge role-badge--${acct.role}`}>{acct.role}</span>
                  </div>
                  <div className="demo-account-creds">
                    <span>Email: {acct.email}</span>
                    <span>Password: {acct.password}</span>
                  </div>
                  <span className="demo-account-cta">Sign in as {acct.role} →</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {rolesMatrix.length > 0 && (
          <div className="role-matrix-card">
            <div className="role-matrix-header">
              <ShieldIcon size={14} />
              <span>Role-Based Access Control Matrix</span>
            </div>
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Role</th>
                    <th>Description</th>
                    <th>Permitted LLM Tools</th>
                  </tr>
                </thead>
                <tbody>
                  {rolesMatrix.map((r) => (
                    <tr key={r.role}>
                      <td><span className={`role-badge role-badge--${r.role}`}>{r.role}</span></td>
                      <td style={{ color: "var(--text-secondary)", fontSize: 12.5 }}>{r.description}</td>
                      <td>
                        <div className="perm-pill-list">
                          {r.allowed_tools.length === 0 ? (
                            <span className="legend-pill">none</span>
                          ) : (
                            r.allowed_tools.map((t) => <span key={t} className="legend-pill">{t}</span>)
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    );
  }

  // ─── Authenticated Role-Aware Workspace ───────────────────────────
  const initials = user.full_name
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0] || "")
    .join("");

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
              <p className="brand-subtitle">RBAC-Protected Function-Calling Workspace</p>
            </div>
          </div>

          <nav className="nav-tabs" aria-label="Primary navigation">
            <button
              type="button"
              className={`nav-tab ${activeTab === "workspace" ? "nav-tab--active" : ""}`}
              onClick={() => setActiveTab("workspace")}
            >
              <BrandLogoIcon size={14} />
              <span>Workspace</span>
            </button>
            {canReadTraces && (
              <button
                type="button"
                className={`nav-tab ${activeTab === "traces" ? "nav-tab--active" : ""}`}
                onClick={() => { setActiveTab("traces"); loadTraces(); }}
              >
                <ActivityIcon size={14} />
                <span>Traces</span>
              </button>
            )}
            {canManageUsers && (
              <button
                type="button"
                className={`nav-tab ${activeTab === "users" ? "nav-tab--active" : ""}`}
                onClick={() => { setActiveTab("users"); loadUsers(); }}
              >
                <UsersIcon size={14} />
                <span>Users &amp; Roles</span>
              </button>
            )}
          </nav>

          <div className="topbar-actions">
            <div
              className={`status-pill ${
                health === "connected" ? "status-pill--ok" : health === "unreachable" ? "status-pill--error" : ""
              }`}
              role="status"
            >
              <span className="status-dot" />
              <span className="status-pill-text">
                {health === "connected" ? "API & DB" : health === "unreachable" ? "Offline" : "…"}
              </span>
            </div>

            <div className="user-chip" title={`${user.email} (${user.role})`}>
              <span className="user-avatar">{initials || "U"}</span>
              <span className="user-name">{user.full_name}</span>
              <span className={`role-badge role-badge--${user.role}`}>{user.role}</span>
            </div>

            <button
              type="button"
              className="icon-btn"
              onClick={() => refreshAll(true)}
              disabled={refreshing}
              title="Refresh data"
              aria-label="Refresh data"
            >
              <RefreshIcon size={15} className={refreshing ? "spin" : ""} />
            </button>

            <button
              type="button"
              className="icon-btn"
              onClick={signOut}
              title="Sign out"
              aria-label="Sign out"
            >
              <LogOutIcon size={15} />
            </button>
          </div>
        </div>
      </header>

      <main className="container">
        {activeTab === "workspace" && (
          <>
            <section className="kpi-grid" aria-label="Task summary metrics">
              <div className="kpi-card">
                <div className="kpi-label"><span>Total Tasks</span><span className="kpi-dot kpi-dot--brand" /></div>
                <div className="kpi-value-row"><span className="kpi-value">{counts.total}</span><span className="kpi-meta">All records</span></div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label"><span>Open</span><span className="kpi-dot kpi-dot--info" /></div>
                <div className="kpi-value-row"><span className="kpi-value">{counts.open}</span><span className="kpi-meta">Active items</span></div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label"><span>Completed</span><span className="kpi-dot kpi-dot--success" /></div>
                <div className="kpi-value-row"><span className="kpi-value">{counts.completed}</span><span className="kpi-meta">{counts.completionPct}% done</span></div>
                <div className="progress-track"><div className="progress-fill" style={{ width: `${counts.completionPct}%` }} /></div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label"><span>High Priority</span><span className="kpi-dot kpi-dot--danger" /></div>
                <div className="kpi-value-row"><span className="kpi-value">{counts.highOpen}</span><span className="kpi-meta">Open urgent</span></div>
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
                      <p className="panel-subtitle">
                        {canDelete
                          ? "Full task CRUD enabled for your role."
                          : canCreate
                          ? "Create, filter, and complete tasks. Deletion requires Manager or Admin."
                          : "Read-only access granted for Viewer role."}
                      </p>
                    </div>
                  </div>
                  <div className="segmented" role="tablist">
                    {(["all", "open", "completed"] as StatusFilter[]).map((key) => {
                      const count = key === "all" ? counts.total : key === "open" ? counts.open : counts.completed;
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

                {!canCreate ? (
                  <div className="readonly-banner">
                    <LockIcon size={14} />
                    <span>Your <strong>{user.role}</strong> role has read-only task access (<code>tasks:read</code>).</span>
                  </div>
                ) : (
                  <div className="task-form-wrap">
                    <form onSubmit={createTask} className="task-form" noValidate>
                      <input
                        className="input-field"
                        value={title}
                        onChange={(e) => { setTitle(e.target.value); if (taskError) setTaskError(""); }}
                        placeholder="Add a new task title…"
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
                        <div className="banner-body"><span>{taskError}</span></div>
                      </div>
                    )}
                  </div>
                )}

                {filteredTasks.length === 0 ? (
                  <div className="empty-state">
                    <div className="empty-icon"><InboxIcon size={26} /></div>
                    <h3 className="empty-title">{tasks.length === 0 ? "No tasks yet" : `No ${filter} tasks`}</h3>
                    <p className="empty-desc">
                      {tasks.length === 0
                        ? canCreate
                          ? "Add your first task above or use the AI Task Assistant."
                          : "No tasks exist yet in this workspace."
                        : "Switch the filter tab to view tasks in other statuses."}
                    </p>
                  </div>
                ) : (
                  <ul className="task-list">
                    {filteredTasks.map((task) => {
                      const isCompleted = task.status === "completed";
                      const isBusy = togglingId === task.id;
                      return (
                        <li key={task.id} className={`task-row ${isCompleted ? "task-row--completed" : ""}`}>
                          <div className="task-main">
                            <button
                              type="button"
                              className={`check-toggle ${isCompleted ? "check-toggle--checked" : ""}`}
                              onClick={() => toggleTask(task)}
                              disabled={isBusy || !canUpdate}
                              title={canUpdate ? "Toggle status" : "Requires tasks:update permission"}
                            >
                              {isCompleted && <CheckIcon size={13} />}
                            </button>
                            <div className="task-content">
                              <div className="task-title-line">
                                <span className="task-id">#{task.id}</span>
                                <span className="task-title" title={task.title}>{task.title}</span>
                              </div>
                              <div className="task-meta">
                                <span className={`badge badge--${task.priority}`}>
                                  <span className="badge-dot" />{task.priority}
                                </span>
                                <span className={`badge badge--${task.status}`}>{task.status}</span>
                              </div>
                            </div>
                          </div>

                          <div className="task-actions-group">
                            {canUpdate && (
                              <button
                                type="button"
                                className={`task-action-btn ${isCompleted ? "task-action-btn--reopen" : ""}`}
                                onClick={() => toggleTask(task)}
                                disabled={isBusy}
                              >
                                {isCompleted ? (<><RotateCcwIcon size={13} /><span>Reopen</span></>) : (<><CheckIcon size={13} /><span>Complete</span></>)}
                              </button>
                            )}
                            {canDelete && (
                              <button
                                type="button"
                                className="delete-btn"
                                onClick={() => handleDeleteTask(task)}
                                disabled={isBusy}
                                title={`Delete task #${task.id}`}
                                aria-label={`Delete task #${task.id}`}
                              >
                                <TrashIcon size={14} />
                              </button>
                            )}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}

                <div className="panel-footer">
                  <span>Showing <strong>{filteredTasks.length}</strong> of <strong>{counts.total}</strong> tasks</span>
                  <span className="mono">{API || "same-origin /api proxy"}</span>
                </div>
              </section>

              {/* Right Panel: AI Assistant */}
              <section className="panel panel--assistant" aria-labelledby="assistant-heading">
                <div className="panel-header">
                  <div className="panel-heading-group">
                    <div className="panel-icon"><SparklesIcon size={17} /></div>
                    <div>
                      <h2 id="assistant-heading" className="panel-title">AI Task Assistant</h2>
                      <p className="panel-subtitle">Tools are filtered &amp; enforced by your RBAC role.</p>
                    </div>
                  </div>
                  <div className="assistant-header-right">
                    <span className="feature-badge"><ToolIcon size={12} /><span>Function Calling</span></span>
                    {messages.length > 0 && (
                      <button type="button" className="icon-btn icon-btn--compact" onClick={() => setMessages([])}>
                        <TrashIcon size={13} /><span>Clear</span>
                      </button>
                    )}
                  </div>
                </div>

                {!canChat ? (
                  <div className="empty-state" style={{ margin: "auto 0" }}>
                    <div className="empty-icon"><LockIcon size={24} /></div>
                    <h3 className="empty-title">AI Assistant Restricted</h3>
                    <p className="empty-desc">
                      Your <strong>{user.role}</strong> role does not include the{" "}
                      <code>agent:chat</code> permission. Ask an Admin to upgrade your role to{" "}
                      <strong>Member</strong>, <strong>Manager</strong>, or <strong>Admin</strong>.
                    </p>
                  </div>
                ) : (
                  <>
                    <div className="chat-stream" role="log" aria-live="polite">
                      {messages.length === 0 && !chatLoading ? (
                        <div className="welcome-card">
                          <h3 className="welcome-title"><SparklesIcon size={15} /><span>Ask in natural language</span></h3>
                          <p className="welcome-text">
                            Tool calls are strictly allowlisted and checked against your{" "}
                            <strong>{user.role}</strong> role permissions before executing.
                          </p>
                          <div className="prompt-chips">
                            {EXAMPLE_PROMPTS.map((item) => (
                              <button
                                key={item.text}
                                type="button"
                                className="prompt-chip"
                                onClick={() => { setPrompt(item.text); promptInputRef.current?.focus(); }}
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
                                <div className={`banner ${msg.kind === "warning" ? "banner--warning" : "banner--error"}`} role="alert">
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
                                    <span>Tool Activity ({msg.toolActivity.length}{msg.toolActivity.length > 0 ? ` · ${totalMs.toFixed(1)} ms` : ""})</span>
                                    <span className={`trace-status ${getTraceStatusClass(msg.status)}`}>{msg.status}</span>
                                  </div>
                                  {msg.traceId && (
                                    <button type="button" className="trace-id-btn" onClick={() => copyTraceId(msg.traceId)}>
                                      <CopyIcon size={11} />
                                      <span>{copiedTraceId === msg.traceId ? "Copied!" : `trace:${msg.traceId}`}</span>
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
                                          <span className={`trace-outcome-icon ${act.ok ? "trace-outcome-icon--ok" : "trace-outcome-icon--err"}`}>
                                            {act.ok ? <CheckIcon size={11} /> : <AlertIcon size={11} />}
                                          </span>
                                          <code className="tool-name">{act.tool}</code>
                                          <span className={`trace-outcome-text ${act.ok ? "" : "trace-outcome-text--err"}`}>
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
                            <span className="typing-dots" aria-hidden="true"><span /><span /><span /></span>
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
                        />
                        <button type="submit" className="btn-primary" disabled={chatLoading || !prompt.trim() || overBudget}>
                          <SendIcon size={15} />
                          <span>{chatLoading ? "Running…" : "Send"}</span>
                        </button>
                      </form>
                      <div className="composer-meta">
                        <div className="tool-legend">
                          {ALL_TOOLS.filter((t) => (user.allowed_tools || []).includes(t.name)).map((tool) => (
                            <span key={tool.name} className="legend-pill" title={tool.desc}>{tool.name}</span>
                          ))}
                        </div>
                        <span className={`char-counter ${overBudget ? "char-counter--warn" : ""}`}>
                          {prompt.length}/{MAX_INPUT_CHARS}
                        </span>
                      </div>
                    </div>
                  </>
                )}
              </section>
            </div>
          </>
        )}

        {/* Traces Tab (Manager & Admin) */}
        {activeTab === "traces" && canReadTraces && (
          <section className="panel">
            <div className="panel-header">
              <div className="panel-heading-group">
                <div className="panel-icon"><ActivityIcon size={17} /></div>
                <div>
                  <h2 className="panel-title">Execution Traces</h2>
                  <p className="panel-subtitle">Structured, redacted JSON traces visible to Manager &amp; Admin roles.</p>
                </div>
              </div>
              <span className="count-chip">{traces.length}</span>
            </div>
            {traces.length === 0 ? (
              <div className="empty-state">
                <div className="empty-icon"><ActivityIcon size={24} /></div>
                <h3 className="empty-title">No traces recorded yet</h3>
                <p className="empty-desc">Run cli_runner.py or send a message to the AI assistant to generate traces.</p>
              </div>
            ) : (
              <div className="traces-grid">
                {traces.map((tr) => (
                  <div key={tr.filename} className="trace-card">
                    <div className="trace-header">
                      <div className="trace-header-left">
                        <span className="mono">{tr.filename}</span>
                      </div>
                      <span className={`trace-status ${tr.errors > 0 ? "trace-status--warn" : "trace-status--ok"}`}>
                        {tr.tool_calls} tools · {tr.errors} err
                      </span>
                    </div>
                    <ul className="trace-list">
                      {tr.events.map((ev, idx) => (
                        <li key={idx} className="trace-row">
                          <div className="trace-row-left">
                            <code className="tool-name">{ev.tool_name || ev.event}</code>
                            <span className={`trace-outcome-text ${ev.ok === false ? "trace-outcome-text--err" : ""}`}>
                              {ev.event === "tool_call" ? (ev.ok ? "ok" : ev.error_code || "error") : ev.event}
                            </span>
                          </div>
                          {typeof ev.duration_ms === "number" && (
                            <span className="trace-duration">{ev.duration_ms} ms</span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {/* Users & Roles Tab (Admin Only) */}
        {activeTab === "users" && canManageUsers && (
          <section className="panel">
            <div className="panel-header">
              <div className="panel-heading-group">
                <div className="panel-icon"><UsersIcon size={17} /></div>
                <div>
                  <h2 className="panel-title">Users &amp; Role Management</h2>
                  <p className="panel-subtitle">Admin-only controls to assign RBAC roles and manage active status.</p>
                </div>
              </div>
              <span className="count-chip">{usersList.length}</span>
            </div>

            {adminError && (
              <div style={{ padding: "12px 20px 0" }}>
                <div className="banner banner--error" role="alert">
                  <AlertIcon size={16} className="banner-icon" />
                  <div className="banner-body"><span>{adminError}</span></div>
                </div>
              </div>
            )}

            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>User</th>
                    <th>Email</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {usersList.map((u) => (
                    <tr key={u.id}>
                      <td className="mono">#{u.id}</td>
                      <td><strong>{u.full_name}</strong>{u.id === user.id ? " (You)" : ""}</td>
                      <td className="mono" style={{ fontSize: 12 }}>{u.email}</td>
                      <td>
                        <select
                          className="select-field"
                          style={{ height: 32, fontSize: 12 }}
                          value={u.role}
                          onChange={(e) => handleUpdateUserRole(u, { role: e.target.value as Role })}
                          aria-label={`Role for ${u.email}`}
                        >
                          <option value="admin">admin</option>
                          <option value="manager">manager</option>
                          <option value="member">member</option>
                          <option value="viewer">viewer</option>
                        </select>
                      </td>
                      <td>
                        <span className={`badge ${u.is_active ? "badge--completed" : "badge--high"}`}>
                          {u.is_active ? "Active" : "Disabled"}
                        </span>
                      </td>
                      <td>
                        <button
                          type="button"
                          className="task-action-btn"
                          onClick={() => handleUpdateUserRole(u, { is_active: !u.is_active })}
                        >
                          {u.is_active ? "Deactivate" : "Activate"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
