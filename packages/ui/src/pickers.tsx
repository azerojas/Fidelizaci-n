"use client";
import {
  type FocusEvent,
  type KeyboardEvent,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import {
  addDays,
  addMonths,
  dayText,
  dayTitle,
  monthTitle,
  monthWeeks,
  timesBetween,
  weekdayOf,
} from "./calendar";
import { capital, limaDay } from "./format";
import { Icon } from "./icons";

const ROOM = 360;

function usePopup(box: RefObject<HTMLDivElement | null>) {
  const [open, setOpen] = useState(false);
  const [up, setUp] = useState(false);
  const show = () => {
    const place = box.current?.getBoundingClientRect();
    const below = place ? window.innerHeight - place.bottom : ROOM;
    setUp(below < ROOM && (place?.top ?? 0) > below);
    setOpen(true);
  };
  useEffect(() => {
    if (!open) return;
    const away = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open, box]);
  const leave = (event: FocusEvent) => {
    if (event.relatedTarget && !box.current?.contains(event.relatedTarget)) setOpen(false);
  };
  return { open, up, show, hide: () => setOpen(false), leave };
}

export const optionsOf = (items: readonly { id: string; name: string }[]) =>
  items.map((item) => [item.id, item.name] as const);

export function Select({
  label,
  value,
  onChange,
  options,
  hint,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly (readonly [string, string])[];
  hint?: string;
}) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const typed = useRef({ text: "", at: 0 });
  const { open, up, show, hide, leave } = usePopup(box);
  const current = Math.max(
    options.findIndex(([key]) => key === value),
    0,
  );
  const [active, setActive] = useState(current);
  const start = () => {
    setActive(current);
    show();
  };
  const pick = (index: number) => {
    const option = options[index];
    if (option) onChange(option[0]);
    hide();
  };
  useEffect(() => {
    if (open) list.current?.children[active]?.scrollIntoView({ block: "nearest" });
  }, [open, active]);
  const search = (letter: string) => {
    const now = Date.now();
    const text = (now - typed.current.at < 700 ? typed.current.text : "") + letter.toLowerCase();
    typed.current = { text, at: now };
    return options.findIndex(([, name]) => name.toLowerCase().startsWith(text));
  };
  const press = (event: KeyboardEvent) => {
    const { key } = event;
    const last = options.length - 1;
    const letter = key.length === 1 && key !== " " && !event.ctrlKey && !event.metaKey;
    if (!open) {
      if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(key) && !letter) return;
      event.preventDefault();
      start();
      if (letter) setActive(Math.max(search(key), 0));
      return;
    }
    if (key === "Tab") return hide();
    const moves: Record<string, number> = {
      ArrowDown: Math.min(active + 1, last),
      ArrowUp: Math.max(active - 1, 0),
      Home: 0,
      End: last,
    };
    if (key in moves) setActive(moves[key]!);
    else if (key === "Enter" || key === " ") pick(active);
    else if (key === "Escape") hide();
    else if (letter) {
      const found = search(key);
      if (found >= 0) setActive(found);
    } else return;
    event.preventDefault();
    event.stopPropagation();
  };
  return (
    <div className="field" ref={box} onBlur={leave}>
      <label htmlFor={id}>{label}</label>
      <div className="pick-box">
        <button
          id={id}
          type="button"
          className="picker"
          role="combobox"
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-controls={open ? `${id}-list` : undefined}
          aria-activedescendant={open ? `${id}-${active}` : undefined}
          aria-describedby={hint ? `${id}-hint` : undefined}
          onClick={() => (open ? hide() : start())}
          onKeyDown={press}
        >
          <span>{options[current]?.[1]}</span>
          <Icon name="down" />
        </button>
        {open && (
          <ul
            ref={list}
            id={`${id}-list`}
            role="listbox"
            aria-label={label}
            className={up ? "popup options-list up" : "popup options-list"}
          >
            {options.map(([key, text], index) => (
              <li
                key={key}
                id={`${id}-${index}`}
                role="option"
                aria-selected={key === value}
                className={index === active ? "active" : ""}
                onPointerMove={() => setActive(index)}
                onPointerDown={(event) => event.preventDefault()}
                onClick={() => pick(index)}
              >
                <span>{text}</span>
                {key === value && <Icon name="check" />}
              </li>
            ))}
          </ul>
        )}
      </div>
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

const WEEK = [
  ["lu", "lunes"],
  ["ma", "martes"],
  ["mi", "miércoles"],
  ["ju", "jueves"],
  ["vi", "viernes"],
  ["sá", "sábado"],
  ["do", "domingo"],
] as const;

export function DateField({
  label,
  value,
  onChange,
  min,
  hint,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  min?: string;
  hint?: string;
}) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const grid = useRef<HTMLTableElement>(null);
  const follow = useRef(false);
  const { open, up, show, hide, leave } = usePopup(box);
  const today = limaDay();
  const [active, setActive] = useState(value || today);
  const allowed = (day: string) => !min || day >= min;
  const start = () => {
    follow.current = true;
    setActive(value || today);
    show();
  };
  const pick = (day: string) => {
    onChange(day);
    hide();
    trigger.current?.focus();
  };
  const go = (day: string, focus: boolean) => {
    follow.current = focus;
    setActive(min && day < min ? min : day);
  };
  useEffect(() => {
    if (open && follow.current)
      grid.current?.querySelector<HTMLElement>('button[tabindex="0"]')?.focus();
  }, [open, active]);
  const press = (event: KeyboardEvent) => {
    if (!open) return;
    if (event.key === "Escape") {
      hide();
      trigger.current?.focus();
    } else if (grid.current?.contains(event.target as Node)) {
      const moves: Record<string, string> = {
        ArrowLeft: addDays(active, -1),
        ArrowRight: addDays(active, 1),
        ArrowUp: addDays(active, -7),
        ArrowDown: addDays(active, 7),
        Home: addDays(active, -weekdayOf(active)),
        End: addDays(active, 6 - weekdayOf(active)),
        PageUp: addMonths(active, -1),
        PageDown: addMonths(active, 1),
      };
      const next = moves[event.key];
      if (!next) return;
      go(next, true);
    } else return;
    event.preventDefault();
    event.stopPropagation();
  };
  const month = active.slice(0, 7);
  return (
    <div className="field" ref={box} onBlur={leave} onKeyDown={press}>
      <label htmlFor={id}>{label}</label>
      <div className="pick-box">
        <button
          ref={trigger}
          id={id}
          type="button"
          className="picker"
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-labelledby={`${id}-name ${id}-value`}
          aria-describedby={hint ? `${id}-hint` : undefined}
          onClick={() => (open ? hide() : start())}
        >
          <span className="vh" id={`${id}-name`}>
            {label}
          </span>
          <span id={`${id}-value`}>{value ? capital(dayText(value)) : "Elige un día"}</span>
          <Icon name="calendar" />
        </button>
        {open && (
          <div
            role="dialog"
            aria-label={`Elegir ${label.toLowerCase()}`}
            className={up ? "popup calendar up" : "popup calendar"}
          >
            <header>
              <button
                type="button"
                aria-label="Mes anterior"
                disabled={Boolean(min && month <= min.slice(0, 7))}
                onClick={() => go(addMonths(active, -1), false)}
              >
                <Icon name="back" />
              </button>
              <strong aria-live="polite">{capital(monthTitle(active))}</strong>
              <button
                type="button"
                aria-label="Mes siguiente"
                onClick={() => go(addMonths(active, 1), false)}
              >
                <Icon name="next" />
              </button>
            </header>
            <table ref={grid}>
              <thead>
                <tr>
                  {WEEK.map(([short, long]) => (
                    <th key={short} scope="col" abbr={long}>
                      {short}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {monthWeeks(active).map((week) => (
                  <tr key={week[0]}>
                    {week.map((day) => (
                      <td key={day}>
                        <button
                          type="button"
                          className={day.startsWith(month) ? "" : "outside"}
                          tabIndex={day === active ? 0 : -1}
                          disabled={!allowed(day)}
                          aria-label={dayTitle(day)}
                          aria-pressed={day === value}
                          aria-current={day === today ? "date" : undefined}
                          onClick={() => pick(day)}
                        >
                          {Number(day.slice(8))}
                        </button>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <footer>
              <button type="button" disabled={!allowed(today)} onClick={() => pick(today)}>
                Ir a hoy
              </button>
            </footer>
          </div>
        )}
      </div>
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

export function TimeField({
  label,
  value,
  onChange,
  from = "00:00",
  to = "23:45",
  hint,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  from?: string;
  to?: string;
  hint?: string;
}) {
  const times = timesBetween(from, to);
  const known = times.includes(value) ? times : [value, ...times].sort();
  return (
    <Select
      label={label}
      hint={hint}
      value={value}
      onChange={onChange}
      options={known.map((time) => [time, time] as const)}
    />
  );
}
