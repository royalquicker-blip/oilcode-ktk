import type { Scenario } from "../types";
import { actionLabel } from "../training";

interface Props {
  scenarios: Scenario[];
}

const maintenanceActions = new Set([
  "apply_loto",
  "perform_gas_test",
  "close_work_permit",
  "request_field_check",
]);

export function MaintenancePanel({ scenarios }: Props) {
  const maintenanceScenarios = scenarios.filter((scenario) =>
    scenario.expected_actions.some((item) => maintenanceActions.has(item.action)),
  );

  return (
    <div className="maintenance-layout">
      <header className="maintenance-intro">
        <div>
          <p className="eyebrow">Ремонтный персонал</p>
          <h1>Карты безопасной подготовки работ</h1>
          <p>
            Здесь собраны сценарии с полевым осмотром, газоанализом, LOTO и
            закрытием наряда-допуска. Раздел предназначен для подготовки — он
            не отправляет команды в тренажёр.
          </p>
        </div>
        <span className="read-only-badge">Только просмотр</span>
      </header>

      <section className="maintenance-scenarios" aria-label="Сценарии ремонта">
        {maintenanceScenarios.map((scenario) => (
          <article key={scenario.id}>
            <div>
              <span>{scenario.id}</span>
              <strong>{scenario.title}</strong>
              <p>{scenario.description}</p>
            </div>
            <ol>
              {scenario.expected_actions
                .filter((item) => maintenanceActions.has(item.action))
                .map((item) => (
                  <li key={item.action}>
                    <strong>{actionLabel(item.action)}</strong>
                    <span>{item.rationale}</span>
                  </li>
                ))}
            </ol>
          </article>
        ))}
        {!maintenanceScenarios.length && (
          <div className="workflow-empty">
            <strong>Карты ремонта пока не опубликованы</strong>
            <p>После публикации подходящих сценариев они появятся здесь.</p>
          </div>
        )}
      </section>
    </div>
  );
}
