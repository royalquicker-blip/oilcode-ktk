import type { ProcessState } from "./types";

export const actionLabels: Record<string, { label: string; danger?: boolean }> = {
  acknowledge_alarm: { label: "Квитировать сигнализацию" },
  request_laboratory_sample: { label: "Запросить лабораторную пробу" },
  request_field_check: { label: "Запросить полевой осмотр" },
  start_backup_pump: { label: "Запустить резервный насос" },
  stop_feed_pump: { label: "Остановить сырьевой насос", danger: true },
  trip_furnace: { label: "Остановить печь", danger: true },
  emergency_shutdown: { label: "Выполнить аварийный останов", danger: true },
  notify_instructor: { label: "Уведомить инструктора" },
  verify_instrument: { label: "Проверить показания КИП" },
  start_ventilation: { label: "Запустить вентиляцию" },
  apply_loto: { label: "Выполнить LOTO" },
  perform_gas_test: { label: "Провести газоанализ" },
  close_work_permit: { label: "Закрыть наряд-допуск" },
  set_feed: { label: "Установить расход сырья" },
  set_furnace_fuel: { label: "Скорректировать топливо печи" },
  set_wash_water: { label: "Скорректировать промывную воду" },
  set_demulsifier: { label: "Скорректировать деэмульгатор" },
};

const conditionLabels: Record<string, string> = {
  elou_out_salt_mg_l: "Соли после ЭЛОУ",
  elou_out_water_pct: "Вода после ЭЛОУ",
  column_pressure_bar: "Давление колонны",
  backup_pump_running: "Резервный насос запущен",
  furnace_trip: "Печь остановлена",
  emergency_shutdown: "Аварийный останов выполнен",
  feed_pump_running: "Сырьевой насос работает",
  ventilation_running: "Вентиляция работает",
};

export function actionLabel(action: string): string {
  return actionLabels[action]?.label ?? action;
}

const alarmLabels: Record<string, string> = {
  FEED_LOW: "Низкий расход сырья",
  FURNACE_TEMP_HIGH: "Высокая температура печи",
  COLUMN_PRESSURE_HIGH: "Высокое давление колонны",
  COLUMN_LEVEL_HIGH: "Высокий уровень куба колонны",
  ELOU_SALT_HIGH: "Повышенное содержание солей после ЭЛОУ",
  ELOU_WATER_HIGH: "Повышенное содержание воды после ЭЛОУ",
  PUMP_SEAL_LEAK: "Утечка через уплотнение насоса",
  POWER_LOSS: "Отключение электроэнергии",
  INSTRUMENT_AIR_LOSS: "Прекращение воздуха КИП",
};

export function alarmLabel(alarm: string): string {
  return alarmLabels[alarm] ?? alarm.replaceAll("_", " ");
}

export function sessionStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    created: "Назначено",
    running: "Выполняется",
    paused: "Приостановлено",
    completed: "Завершено",
  };
  return labels[status] ?? status;
}

export function conditionLabel(field: string, target: number | boolean): string {
  const label = conditionLabels[field] ?? field;
  if (typeof target === "boolean") return `${label}: ${target ? "да" : "нет"}`;
  return `${label}: не выше ${target}`;
}

type ExpectedAction = {
  action: string;
  direction?: "increase" | "decrease" | null;
  min_value?: number | null;
  max_value?: number | null;
};

const actionStateFields: Record<string, string> = {
  set_feed: "feed_flow_m3_h",
  set_furnace_fuel: "furnace_fuel_pct",
  set_wash_water: "wash_water_pct",
  set_demulsifier: "demulsifier_pct",
};

const defaultValues: Record<string, number> = {
  feed_flow_m3_h: 1000,
  furnace_fuel_pct: 60,
  wash_water_pct: 5,
  demulsifier_pct: 100,
};

export function actionRequirement(expected: ExpectedAction): string | null {
  const parts: string[] = [];
  if (expected.direction === "increase") parts.push("увеличить параметр");
  if (expected.direction === "decrease") parts.push("уменьшить параметр");
  if (expected.min_value != null) parts.push(`не ниже ${expected.min_value}`);
  if (expected.max_value != null) parts.push(`не выше ${expected.max_value}`);
  return parts.length ? parts.join(", ") : null;
}

export function actionValueIssue(
  expected: ExpectedAction,
  value: number | boolean | null | undefined,
  initialOverrides: Partial<ProcessState>,
): string | null {
  if (!expected.direction && expected.min_value == null && expected.max_value == null) {
    return null;
  }
  if (typeof value !== "number") return "не задано значение";
  const field = actionStateFields[expected.action];
  const configured = field
    ? initialOverrides[field as keyof ProcessState]
    : undefined;
  const baseline = typeof configured === "number" ? configured : defaultValues[field];
  if (expected.direction === "increase" && baseline != null && value <= baseline) {
    return "параметр не увеличен";
  }
  if (expected.direction === "decrease" && baseline != null && value >= baseline) {
    return "параметр не уменьшен";
  }
  if (expected.min_value != null && value < expected.min_value) {
    return `ниже минимума ${expected.min_value}`;
  }
  if (expected.max_value != null && value > expected.max_value) {
    return `выше максимума ${expected.max_value}`;
  }
  return null;
}
