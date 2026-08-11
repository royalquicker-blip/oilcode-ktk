export type Role =
  | "operator"
  | "field_operator"
  | "instructor"
  | "admin"
  | "auditor"
  | "maintenance"
  | "methodologist";

export interface User {
  username: string;
  roles: Role[];
  full_name: string;
  must_change_password: boolean;
}

export interface UserAccount {
  username: string;
  full_name: string;
  roles: Role[];
  active: boolean;
  identity_provider: "local" | "keycloak";
  external_id?: string | null;
  created_at: string;
  must_change_password: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  must_change_password: boolean;
}

export interface Scenario {
  id: string;
  title: string;
  kind: "normal" | "emergency";
  description: string;
  initial_overrides: Partial<ProcessState>;
  source_ref: string;
  tags: string[];
  expected_actions: Array<{
    action: string;
    max_delay_s: number;
    competency: string;
    rationale: string;
    direction?: "increase" | "decrease" | null;
    min_value?: number | null;
    max_value?: number | null;
  }>;
  forbidden_actions: string[];
  success_conditions: Record<string, number | boolean>;
}

export interface ProcessState {
  elapsed_s: number;
  feed_flow_m3_h: number;
  wash_water_pct: number;
  demulsifier_pct: number;
  elou_in_temp_c: number;
  elou_out_water_pct: number;
  elou_out_salt_mg_l: number;
  interface_level_pct: number;
  desalter_voltage_pct: number;
  furnace_out_temp_c: number;
  furnace_fuel_pct: number;
  column_pressure_bar: number;
  column_bottom_level_pct: number;
  crude_density_kg_m3: number;
  crude_water_pct: number;
  crude_salt_mg_l: number;
  crude_sulfur_pct: number;
  crude_light_fraction_pct: number;
  valuable_product_yield_pct: number;
  product_quality_index: number;
  fuel_energy_kwh: number;
  steam_consumption_t: number;
  electricity_kwh: number;
  product_loss_t: number;
  operating_cost_rub: number;
  cooling_pct: number;
  steam_pct: number;
  feed_pump_running: boolean;
  backup_pump_running: boolean;
  ventilation_running: boolean;
  furnace_trip: boolean;
  emergency_shutdown: boolean;
  alarms: string[];
}

export interface TrainingSession {
  id: string;
  scenario_id: string;
  trainee_id: string;
  instructor_id: string;
  mode: "training" | "combat";
  status: "created" | "running" | "paused" | "completed";
  state: ProcessState;
  events: Array<{
    action: string;
    at_s: number;
    actor_id: string;
    actor_role: Role;
    value?: number | boolean | null;
    created_at: string;
  }>;
  telemetry: Array<{
    at_s: number;
    values: Record<string, number>;
    alarms: string[];
  }>;
  assessment_report?: AssessmentReport | null;
  command_feedback?: {
    action: string;
    accepted: boolean;
    message: string;
    effects: string[];
    next_hint?: string | null;
    at_s: number;
  } | null;
  completion_reason?: "success" | "critical_action" | "timeout" | "instructor" | null;
  created_at: string;
  updated_at: string;
}

export interface AssessmentReport {
  total_score: number;
  ready: boolean;
  detected_errors: string[];
  feedback: string[];
  competencies: Array<{ competency: string; score: number }>;
  performance_metrics: {
    detection_time_s?: number | null;
    recovery_time_s?: number | null;
    missed_actions: number;
    incorrect_actions: number;
    unnecessary_actions: number;
    alarm_count: number;
    deviation_integral: number;
    product_loss_t: number;
    extra_energy_kwh: number;
    safety_risk_points: number;
    fuel_overuse_pct: number;
  };
  recommended_scenario_id?: string;
}

export interface AIExplanation {
  request_id: string;
  task_type: "explain_operator_error";
  provider: "llm" | "deterministic_fallback";
  model_alias: string;
  policy_version: string;
  summary: string;
  consequences: string[];
  correct_sequence: string[];
  evidence: Array<{ source_id: string; fact: string }>;
  confidence: number;
}

export interface TrainingAnswer {
  request_id: string;
  task_type: "answer_training_question";
  provider: "llm" | "deterministic_fallback";
  model_alias: string;
  policy_version: string;
  answer: string;
  evidence: Array<{ source_id: string; fact: string }>;
  follow_up: string[];
  confidence: number;
}

export interface LearningProfile {
  trainee_id: string;
  sessions_completed: number;
  overall_score: number;
  competencies: Array<{
    competency: string;
    score: number;
    attempts: number;
    trend: "improving" | "stable" | "declining" | "insufficient_data";
  }>;
  weak_competencies: string[];
  recommendations: Array<{
    scenario_id: string;
    score: number;
    reasons: string[];
  }>;
}

export interface OperatingRecommendation {
  feed_flow_m3_h: number;
  furnace_fuel_pct: number;
  wash_water_pct: number;
  demulsifier_pct: number;
  predicted_yield_pct: number;
  predicted_quality_index: number;
  predicted_cost_rub_h: number;
  safe: boolean;
  explanation: string[];
}

export interface EarlyWarningReport {
  session_id: string;
  generated_at_s: number;
  horizon_s: number;
  warnings: Array<{
    parameter: string;
    current_value: number;
    predicted_value: number;
    limit: number;
    time_to_limit_s?: number | null;
    probability: number;
    severity: "info" | "warning" | "critical";
    evidence: string[];
  }>;
}

export interface ScenarioDraft {
  id: string;
  created_by: string;
  request: {
    incident_description: string;
    difficulty: "junior" | "middle" | "experienced";
    source_refs: string[];
    target_competencies: string[];
    fault_count: number;
  };
  content: {
    title: string;
    description: string;
    kind: "normal" | "emergency";
    disturbances: Array<{ at_s: number; type: string; magnitude?: number | boolean | null }>;
    expected_actions: Scenario["expected_actions"];
    forbidden_actions: string[];
    success_conditions: Record<string, number | boolean>;
    tags: string[];
    rationale: string;
  };
  status: "draft" | "review" | "approved" | "rejected";
  approvals: string[];
  provider: "llm" | "deterministic_fallback";
  model_alias: string;
  validation_errors: string[];
  published_scenario?: Scenario | null;
}

export interface KnowledgeDocument {
  id: string;
  source_id: string;
  title: string;
  text: string;
  created_by: string;
  approved: boolean;
  approved_by?: string | null;
  created_at: string;
}
