import type {
  AIExplanation,
  EarlyWarningReport,
  LearningProfile,
  KnowledgeDocument,
  OperatingRecommendation,
  AssessmentReport,
  Scenario,
  TokenResponse,
  TrainingSession,
  User,
  UserAccount,
  Role,
  ScenarioDraft,
  TrainingAnswer,
} from "./types";

const API_BASE = "/api";

export class ApiClient {
  constructor(private readonly tokenProvider: () => Promise<string>) {}

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const token = await this.tokenProvider();
    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        ...init?.headers,
      },
    });
    if (!response.ok) {
      const body = await response.text();
      let message = body;
      try {
        const payload = JSON.parse(body) as { detail?: string };
        message = payload.detail ?? body;
      } catch {
        // Plain-text errors are already suitable for display.
      }
      throw new Error(message || `Ошибка запроса · HTTP ${response.status}`);
    }
    if (response.status === 204) return undefined as T;
    return response.json() as Promise<T>;
  }

  me = () => this.request<User>("/v1/me");
  changePassword = (currentPassword: string, newPassword: string) =>
    this.request<TokenResponse>("/v1/auth/change-password", {
      method: "POST",
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    });
  scenarios = () => this.request<Scenario[]>("/v1/scenarios");
  sessions = () => this.request<TrainingSession[]>("/v1/sessions");
  users = () => this.request<UserAccount[]>("/v1/users");
  syncUsers = () =>
    this.request<UserAccount[]>("/v1/users/sync", { method: "POST" });

  createUser = (payload: {
    username: string;
    full_name: string;
    password: string;
    roles: Role[];
  }) =>
    this.request<UserAccount>("/v1/users", {
      method: "POST",
      body: JSON.stringify(payload),
    });

  createSession = (
    scenarioId: string,
    traineeId: string,
    mode: TrainingSession["mode"],
    feedstock?: {
      name: string;
      density_kg_m3: number;
      water_pct: number;
      salt_mg_l: number;
      sulfur_pct: number;
      light_fraction_pct: number;
    },
  ) =>
    this.request<TrainingSession>("/v1/sessions", {
      method: "POST",
      body: JSON.stringify({
        scenario_id: scenarioId,
        trainee_id: traineeId,
        mode,
        feedstock,
      }),
    });

  startTraining = (scenarioId: string) =>
    this.request<TrainingSession>("/v1/sessions/self", {
      method: "POST",
      body: JSON.stringify({ scenario_id: scenarioId }),
    });

  control = (sessionId: string, status: TrainingSession["status"]) =>
    this.request<TrainingSession>(`/v1/sessions/${sessionId}/control`, {
      method: "POST",
      body: JSON.stringify({ status }),
    });

  command = (
    sessionId: string,
    action: string,
    value?: number | boolean,
  ) =>
    this.request<TrainingSession>(`/v1/sessions/${sessionId}/commands`, {
      method: "POST",
      body: JSON.stringify({ action, value }),
    });

  complete = (sessionId: string) =>
    this.request<AssessmentReport>(`/v1/sessions/${sessionId}/complete`, {
      method: "POST",
    });

  explainErrors = (sessionId: string) =>
    this.request<AIExplanation>(`/v1/sessions/${sessionId}/ai/explanation`, {
      method: "POST",
    });

  askInstructor = (sessionId: string, question: string) =>
    this.request<TrainingAnswer>(`/v1/sessions/${sessionId}/ai/question`, {
      method: "POST",
      body: JSON.stringify({ question }),
    });

  learningProfile = (traineeId: string) =>
    this.request<LearningProfile>(
      `/v1/trainees/${encodeURIComponent(traineeId)}/learning-profile`,
    );

  optimization = (sessionId: string) =>
    this.request<OperatingRecommendation>(
      `/v1/sessions/${sessionId}/optimization`,
    );

  earlyWarning = (sessionId: string, horizonS = 240) =>
    this.request<EarlyWarningReport>(
      `/v1/sessions/${sessionId}/early-warning?horizon_s=${horizonS}`,
    );

  scenarioDrafts = () => this.request<ScenarioDraft[]>("/v1/scenario-drafts");

  createScenarioDraft = (payload: {
    incident_description: string;
    difficulty: "junior" | "middle" | "experienced";
    source_refs: string[];
    target_competencies: string[];
    fault_count: number;
  }) =>
    this.request<ScenarioDraft>("/v1/scenario-drafts", {
      method: "POST",
      body: JSON.stringify(payload),
    });

  reviewScenarioDraft = (draftId: string, approve: boolean) =>
    this.request<ScenarioDraft>(`/v1/scenario-drafts/${draftId}/review`, {
      method: "POST",
      body: JSON.stringify({ approve }),
    });

  knowledgeDocuments = () =>
    this.request<KnowledgeDocument[]>("/v1/knowledge-documents");

  createKnowledgeDocument = (payload: {
    source_id: string;
    title: string;
    text: string;
  }) =>
    this.request<KnowledgeDocument>("/v1/knowledge-documents", {
      method: "POST",
      body: JSON.stringify(payload),
    });

  approveKnowledgeDocument = (documentId: string) =>
    this.request<KnowledgeDocument>(
      `/v1/knowledge-documents/${documentId}/approve`,
      { method: "POST" },
    );

  deleteSession = (sessionId: string) =>
    this.request<void>(`/v1/sessions/${sessionId}`, { method: "DELETE" });

  deleteCompletedSessions = () =>
    this.request<{ deleted: number }>("/v1/sessions", { method: "DELETE" });

  async sessionSocket(sessionId: string): Promise<WebSocket> {
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const token = await this.tokenProvider();
    return new WebSocket(
      `${protocol}://${window.location.host}/ws/v1/ws/sessions/${sessionId}`,
      ["oilcode", token],
    );
  }
}

export async function login(
  username: string,
  password: string,
): Promise<string> {
  const response = await fetch(`${API_BASE}/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!response.ok) throw new Error("Неверный логин или пароль");
  const payload = (await response.json()) as { access_token: string };
  return payload.access_token;
}
