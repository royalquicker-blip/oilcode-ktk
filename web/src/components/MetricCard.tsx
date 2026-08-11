interface Props {
  label: string;
  value: string;
  unit?: string;
  state?: "normal" | "warning" | "alarm";
}

export function MetricCard({
  label,
  value,
  unit,
  state = "normal",
}: Props) {
  return (
    <div className={`metric metric--${state}`}>
      <span className="metric__label">{label}</span>
      <strong className="metric__value">{value}</strong>
      {unit && <span className="metric__unit">{unit}</span>}
    </div>
  );
}
