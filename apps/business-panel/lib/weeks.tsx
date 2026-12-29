import { DataTable, formatShortDate, Icon, Title } from "@fidelizacion/ui";

export interface Week {
  starts_on: string;
  new: number;
  returning: number;
}

const FULL = 86;

function Bar({ week, highest }: { week: Week; highest: number }) {
  const total = week.new + week.returning;
  const share = (people: number) => (people / highest) * FULL;
  const part = (kind: string, top: number, height: number, round: boolean) => (
    <g className={kind}>
      <rect y={`${top}%`} width="100%" height={`${height}%`} rx={round ? 4 : 0} />
      {round && <rect y={`${top + height / 2}%`} width="100%" height={`${height / 2}%`} />}
    </g>
  );
  const top = 100 - share(total);
  const middle = 100 - share(week.returning);
  return (
    <svg aria-hidden="true">
      {week.returning > 0 && part("returning", middle, share(week.returning), week.new === 0)}
      {week.new > 0 && part("new", top, share(week.new), true)}
      {week.new > 0 && week.returning > 0 && (
        <rect className="gap" y={`${middle}%`} width="100%" height="2" />
      )}
      <text x="50%" y={`${top}%`} dy="-6">
        {total}
      </text>
    </svg>
  );
}

export function Weeks({ weeks }: { weeks: readonly Week[] }) {
  const highest = Math.max(...weeks.map((week) => week.new + week.returning), 1);
  const date = (week: Week) => formatShortDate(week.starts_on);
  return (
    <section className="box weeks">
      <div>
        <Title icon="chart">Personas que vinieron cada semana</Title>
        <p className="soft">Cuenta a cada persona una vez por semana. La última sigue en curso.</p>
      </div>
      <ul className="legend-row">
        <li>
          <span className="key returning" />
          Ya habían venido
        </li>
        <li>
          <span className="key new" />
          Vinieron por primera vez
        </li>
      </ul>
      <ol className="columns-chart">
        {weeks.map((week) => (
          <li
            key={week.starts_on}
            tabIndex={0}
            aria-label={`Semana del ${date(week)}: ${week.returning} ya habían venido y ${week.new} vinieron por primera vez`}
          >
            <Bar week={week} highest={highest} />
            <span className="date">{date(week)}</span>
            <span className="tip" aria-hidden="true">
              <span>Semana del {date(week)}</span>
              <span className="line returning">
                <strong>{week.returning}</strong> ya habían venido
              </span>
              <span className="line new">
                <strong>{week.new}</strong> por primera vez
              </span>
            </span>
          </li>
        ))}
      </ol>
      <details>
        <summary>
          Ver los números en una tabla
          <Icon name="down" />
        </summary>
        <DataTable
          label="Personas por semana"
          rows={[...weeks].reverse()}
          rowKey={(week) => week.starts_on}
          columns={[
            { title: "Semana del", kind: "lead", cell: date },
            { title: "Ya habían venido", kind: "number", cell: (week) => week.returning },
            { title: "Por primera vez", kind: "number", cell: (week) => week.new },
            { title: "Total", kind: "number", cell: (week) => week.new + week.returning },
          ]}
        />
      </details>
    </section>
  );
}
