"use client";
import QRCode from "qrcode";
import {
  type ButtonHTMLAttributes,
  type FormEvent,
  type InputHTMLAttributes,
  type HTMLAttributes,
  type ReactNode,
  type Ref,
  type TextareaHTMLAttributes,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { formatTime } from "./format";
import { useInterval, useLoad } from "./hooks";
import { Icon, type IconName, Plate } from "./icons";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  tone?: "main" | "plain" | "text" | "danger";
  busy?: boolean;
};

export function Button({ tone = "main", busy, disabled, type, className, ...rest }: ButtonProps) {
  return (
    <button
      type={type ?? "button"}
      className={`button ${tone} ${className ?? ""}`}
      disabled={disabled || busy}
      aria-busy={busy}
      {...rest}
    />
  );
}

type FieldProps = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  hint?: string;
  unit?: string;
  icon?: IconName;
};

const ICONS: Record<string, IconName> = {
  email: "mail",
  tel: "phone",
  password: "lock",
  url: "link",
  search: "search",
};

export function Field({ label, hint, unit, icon, type, ...rest }: FieldProps) {
  const id = useId();
  const ref = useRef<HTMLInputElement>(null);
  const [shown, setShown] = useState(false);
  const step = (direction: "stepUp" | "stepDown") => {
    const input = ref.current;
    if (!input) return;
    input[direction]();
    input.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const sign = icon ?? ICONS[type ?? ""];
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="control">
        {unit ? (
          <span className="unit" aria-hidden="true">
            {unit}
          </span>
        ) : (
          sign && <Icon name={sign} />
        )}
        <input
          ref={ref}
          id={id}
          type={shown ? "text" : type}
          aria-describedby={hint ? `${id}-hint` : undefined}
          {...rest}
        />
        {type === "password" && (
          <button
            type="button"
            aria-label="Ver lo que escribo"
            aria-pressed={shown}
            onClick={() => setShown(!shown)}
          >
            <Icon name="eye" />
          </button>
        )}
        {type === "number" && (
          <span className="stepper" aria-hidden="true">
            <button type="button" tabIndex={-1} onClick={() => step("stepDown")}>
              <Icon name="down" />
            </button>
            <button type="button" tabIndex={-1} onClick={() => step("stepUp")}>
              <Icon name="up" />
            </button>
          </span>
        )}
      </div>
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

export interface Option {
  value: string;
  text: string;
  note?: string;
}

export function Choice({
  label,
  value,
  onChange,
  options,
  layout = "list",
}: {
  label: string;
  value: string | null;
  onChange: (value: string) => void;
  options: readonly Option[];
  layout?: "list" | "chips" | "grid";
}) {
  const name = useId();
  return (
    <fieldset className={`choices ${layout}`}>
      <legend className="legend">{label}</legend>
      <div className="options">
        {options.map((option) => (
          <label key={option.value}>
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={option.value === value}
              onChange={() => onChange(option.value)}
            />
            <span>{option.text}</span>
            {option.note && <small>{option.note}</small>}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function MoneyField({
  label,
  value,
  onChange,
  hint,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: string;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="money">
        <span aria-hidden="true">S/</span>
        <input
          id={id}
          inputMode="decimal"
          autoComplete="off"
          placeholder="0.00"
          required
          aria-describedby={hint ? `${id}-hint` : undefined}
          value={value}
          onChange={(event) => onChange(event.target.value.replace(/[^\d.,]/g, ""))}
        />
      </div>
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

export function TextArea({
  label,
  hint,
  ...rest
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea id={id} rows={3} aria-describedby={hint ? `${id}-hint` : undefined} {...rest} />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

export function Switch({
  checked,
  onChange,
  label,
  note,
  disabled,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  note?: string;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <button
      type="button"
      className="switch"
      role="switch"
      aria-checked={checked}
      aria-labelledby={id}
      aria-describedby={note ? `${id}-note` : undefined}
      disabled={disabled}
      onClick={() => onChange(!checked)}
    >
      <span>
        <strong id={id}>{label}</strong>
        {note && <small id={`${id}-note`}>{note}</small>}
      </span>
      <span className="track" aria-hidden="true" />
    </button>
  );
}

export function Tabs({
  label,
  value,
  onChange,
  options,
  pills = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly (readonly [string, string])[];
  pills?: boolean;
}) {
  return (
    <div className={pills ? "tabbar pills" : "tabbar"} role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={key} type="button" aria-pressed={key === value} onClick={() => onChange(key)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export function Adder({
  label,
  title,
  icon,
  add = true,
  name,
  wide = false,
  children,
}: {
  label: string;
  title: string;
  icon?: IconName;
  add?: boolean;
  name?: string;
  wide?: boolean;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (open) body.current?.querySelector<HTMLElement>("input, textarea, .picker")?.focus();
  }, [open]);
  return (
    <>
      <Button
        tone="plain"
        className="adder"
        aria-label={name}
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        {add && <Icon name="plus" />}
        {label}
      </Button>
      {open &&
        createPortal(
          <Sheet icon={icon} title={title} wide={wide} onClose={() => setOpen(false)}>
            <div ref={body}>{children(() => setOpen(false))}</div>
          </Sheet>,
          document.body,
        )}
    </>
  );
}

type TitleProps = HTMLAttributes<HTMLHeadingElement> & {
  level?: 1 | 2 | 3;
  icon?: IconName;
  ref?: Ref<HTMLHeadingElement>;
};

export function Title({ level = 2, icon, children, ...rest }: TitleProps) {
  const Tag = `h${level}` as const;
  return (
    <Tag className={icon ? "title" : undefined} {...rest}>
      {icon && <Plate name={icon} />}
      <span>{children}</span>
    </Tag>
  );
}

export function Cover({
  icon,
  title,
  note,
  action,
  titleRef,
  children,
}: {
  icon: IconName;
  title: string;
  note?: ReactNode;
  action?: ReactNode;
  titleRef?: Ref<HTMLHeadingElement>;
  children?: ReactNode;
}) {
  return (
    <header className="cover rays">
      <div className="cover-line">
        <div>
          <Title level={1} icon={icon} ref={titleRef} tabIndex={titleRef ? -1 : undefined}>
            {title}
          </Title>
          {note && <p>{note}</p>}
        </div>
        {action}
      </div>
      {children}
    </header>
  );
}

const HUES = ["blue", "green", "gold", "violet", "wine"];

export function Who({ name, note }: { name: string; note?: ReactNode }) {
  const letters = name.match(/\p{L}/u) && !/\d/.test(name) ? name.trim().split(/\s+/) : [];
  const initials = letters
    .slice(0, 2)
    .map((word) => word[0])
    .join("")
    .toUpperCase();
  const seed = [...name].reduce((sum, letter) => sum + letter.charCodeAt(0), 0);
  return (
    <span className="who">
      <span className={`plate ${HUES[seed % HUES.length]}`} aria-hidden="true">
        {initials || <Icon name="person" />}
      </span>
      <span>
        {name}
        {note && <small>{note}</small>}
      </span>
    </span>
  );
}

export function StepTitle({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => ref.current?.focus(), []);
  return (
    <h1 ref={ref} tabIndex={-1}>
      {children}
    </h1>
  );
}

export function Notice({
  tone,
  icon,
  title,
  children,
}: {
  tone?: "warn" | "ok";
  icon?: IconName;
  title: string;
  children?: ReactNode;
}) {
  return (
    <section className={`notice ${tone ?? ""}`}>
      <Title icon={icon}>{title}</Title>
      {children}
    </section>
  );
}

export function Countdown({ until }: { until: string }) {
  const [now, setNow] = useState(() => Date.now());
  useInterval(() => setNow(Date.now()), 1000);
  const left = Math.max(Math.ceil((Date.parse(until) - now) / 1000), 0);
  const text = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  const spoken = left <= 10 ? "Quedan 10 segundos" : left <= 60 ? "Queda 1 minuto" : "";
  return (
    <>
      <strong aria-hidden="true">{text}</strong>
      <span className="vh" role="status">
        {spoken}
      </span>
    </>
  );
}

export function OfflineBar() {
  const [offline, setOffline] = useState<string | null>(null);
  useEffect(() => {
    const update = () => setOffline(navigator.onLine ? null : formatTime(new Date().toISOString()));
    update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);
  return (
    <div role="status">
      {offline && (
        <p className="offline">Sin internet. Ves los datos como estaban a las {offline}.</p>
      )}
    </div>
  );
}

export function Form({
  onSubmit,
  className = "",
  children,
}: {
  onSubmit: () => void;
  className?: string;
  children: ReactNode;
}) {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit();
  };
  return (
    <form className={`stack ${className}`} onSubmit={submit}>
      {children}
    </form>
  );
}

export function Alert({ children }: { children: ReactNode }) {
  return children ? (
    <p className="alert" role="alert">
      {children}
    </p>
  ) : null;
}

export function Status({ children }: { children: ReactNode }) {
  return (
    <p className="status" role="status">
      {children}
    </p>
  );
}

export function Tag({ tone = "", children }: { tone?: string; children: ReactNode }) {
  return <span className={`tag ${tone}`}>{children}</span>;
}

export function Loading() {
  return (
    <p className="status loading" role="status">
      Cargando…
    </p>
  );
}

export function Empty({
  icon,
  title,
  children,
}: {
  icon?: IconName;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="notice">
      <Title icon={icon}>{title}</Title>
      {children}
    </div>
  );
}

export function QrCode({ value, label }: { value: string; label: string }) {
  const { size, path } = useMemo(() => {
    const { modules } = QRCode.create(value, { errorCorrectionLevel: "M" });
    let result = "";
    for (let row = 0; row < modules.size; row++)
      for (let column = 0; column < modules.size; column++)
        if (modules.get(row, column)) result += `M${column + 4} ${row + 4}h1v1h-1z`;
    return { size: modules.size + 8, path: result };
  }, [value]);
  return (
    <svg className="qr" viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label}>
      <rect width={size} height={size} fill="#fff" />
      <path d={path} fill="#1e1726" shapeRendering="crispEdges" />
    </svg>
  );
}

export function TokenQr({
  issue,
  label,
}: {
  issue: () => Promise<{ token: string; expires_at: string }>;
  label: string;
}) {
  const { data, error, reload } = useLoad(issue);
  const [now, setNow] = useState(() => Date.now());
  useInterval(() => setNow(Date.now()), 1000);
  const left = data ? Math.floor((Date.parse(data.expires_at) - now) / 1000) : 0;
  const due = data !== null && left <= 3;
  useEffect(() => {
    if (due) void reload();
  }, [due, reload]);
  if (error)
    return (
      <>
        <Alert>{error}</Alert>
        <Button tone="plain" onClick={() => void reload()}>
          Volver a intentar
        </Button>
      </>
    );
  if (!data) return <Loading />;
  return (
    <figure className="token-qr">
      <QrCode value={data.token} label={label} />
      <figcaption>
        Se renueva solo en <strong>{Math.max(left, 0)} s</strong>
      </figcaption>
    </figure>
  );
}

export function Sheet({
  icon,
  title,
  onClose,
  closeText,
  wide = false,
  children,
}: {
  icon?: IconName;
  title: string;
  onClose: () => void;
  closeText?: string;
  wide?: boolean;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    ref.current?.showModal();
    return () => opener?.focus?.({ preventScroll: true });
  }, []);
  return (
    <dialog
      ref={ref}
      className={wide ? "sheet wide-sheet" : "sheet"}
      aria-labelledby={id}
      onClose={onClose}
    >
      <header>
        <Title id={id} icon={icon}>
          {title}
        </Title>
        <Button
          tone="text"
          aria-label={closeText ? undefined : "Cerrar"}
          onClick={() => ref.current?.close()}
        >
          {closeText ?? <Icon name="cross" />}
        </Button>
      </header>
      {children}
    </dialog>
  );
}

interface TurnstileApi {
  render: (target: HTMLElement, options: Record<string, unknown>) => string;
  remove: (id: string) => void;
}

export function HumanCheck({
  siteKey,
  attempt,
  onToken,
}: {
  siteKey: string;
  attempt: number;
  onToken: (token: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const latest = useRef(onToken);
  latest.current = onToken;
  useEffect(() => {
    if (!siteKey) return;
    const scope = window as unknown as { turnstile?: TurnstileApi };
    let widget: string | undefined;
    let active = true;
    const draw = () => {
      if (!active || !ref.current || !scope.turnstile) return;
      widget = scope.turnstile.render(ref.current, {
        sitekey: siteKey,
        language: "es",
        callback: (token: string) => latest.current(token),
        "expired-callback": () => latest.current(""),
      });
    };
    const id = "turnstile-script";
    let script = document.getElementById(id) as HTMLScriptElement | null;
    if (scope.turnstile) draw();
    else {
      if (!script) {
        script = document.createElement("script");
        script.id = id;
        script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
        document.head.append(script);
      }
      script.addEventListener("load", draw);
    }
    return () => {
      active = false;
      script?.removeEventListener("load", draw);
      if (widget) scope.turnstile?.remove(widget);
    };
  }, [siteKey, attempt]);
  return siteKey ? <div ref={ref} /> : null;
}
