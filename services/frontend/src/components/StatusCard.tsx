interface StatusCardProps {
  name: string
}

export default function StatusCard({ name }: StatusCardProps) {
  return (
    <article className="status-card">
      <h3 className="status-card__name">{name}</h3>
      <p className="status-card__status">
        Status: <span className="status-card__status-value">Not connected</span>
      </p>
    </article>
  )
}
