"use client";
import { type ReactNode, useState } from "react";
import { Field, Tabs } from "./components";
import {
  type CardDesign,
  CELLS,
  COLORS,
  DEFAULT_DESIGN,
  FINISHES,
  ICONS,
  MAX_PHRASE,
  SHAPES,
} from "./design";
import { balanceText } from "./format";
import { categoryIcon, Icon, type IconName } from "./icons";
import {
  type CardData,
  extraStamps,
  MAX_SLOTS,
  missingFor,
  nextGoal,
  progressText,
} from "./progress";

const METER = 12;

function shortProgress(card: CardData): string {
  const missing = missingFor(card);
  if (!nextGoal(card)) return "";
  if (missing === 0) return "Premio listo";
  if (card.kind !== "STAMPS") return `Faltan ${balanceText(card.kind, missing)}`;
  return missing === 1 ? "Falta 1" : `Faltan ${missing}`;
}

function countText(card: CardData): string {
  const goal = nextGoal(card);
  if (card.kind !== "STAMPS" || !goal) return balanceText(card.kind, card.balance);
  return `${Math.min(card.balance, goal.cost)} de ${goal.cost} sellos`;
}

function Cell({
  shape = "chip",
  className,
  children,
}: {
  shape?: CardDesign["shape"];
  className?: string;
  children?: ReactNode;
}) {
  return (
    <span className={`cell ${className ?? ""}`}>
      <svg viewBox="0 0 48 48" aria-hidden="true">
        <path d={CELLS[shape]} />
      </svg>
      <span>{children}</span>
    </span>
  );
}

const logoUrl = (id: string) => `/api/c/v1/public/logos/${id}`;

export function Logo({ id }: { id: string }) {
  return (
    <span className="logo">
      <img src={logoUrl(id)} alt="" width={256} height={256} />
    </span>
  );
}

function iconOf(design: CardDesign, category?: string): IconName {
  return design.icon === "rubro" || design.icon === "logo" ? categoryIcon(category) : design.icon;
}

function Seal({
  design,
  category,
  logo,
  className,
}: {
  design: CardDesign;
  category?: string;
  logo?: string | null;
  className: string;
}) {
  const own = design.icon === "logo" && logo;
  return (
    <Cell shape={design.shape} className={`${className} ${own ? "own" : ""}`}>
      {own ? (
        <img src={logoUrl(own)} alt="" width={256} height={256} />
      ) : (
        <Icon name={iconOf(design, category)} />
      )}
    </Cell>
  );
}

export function Mark({ icon = "check" }: { icon?: IconName }) {
  return (
    <span className="mark" aria-hidden="true">
      <Cell className="on ignite">
        <Icon name={icon} />
      </Cell>
    </span>
  );
}

export function EmptyMark({ icon }: { icon: IconName }) {
  return (
    <span className="mark" aria-hidden="true">
      <Cell className="gift">
        <Icon name={icon} />
      </Cell>
    </span>
  );
}

export function StampCard({
  card,
  business,
  category,
  previous,
}: {
  card: CardData;
  business: string;
  category?: string;
  previous?: number;
}) {
  const design = card.design ?? DEFAULT_DESIGN;
  const { shape, color, finish, phrase } = design;
  const goal = nextGoal(card);
  const total = goal?.cost ?? 0;
  const asSlots = card.kind === "STAMPS" && total > 0 && total <= MAX_SLOTS;
  const extra = extraStamps(card);
  const isNew = (index: number) => previous !== undefined && index >= previous;
  const lit = total > 0 ? Math.floor((Math.min(card.balance, total) / total) * METER) : 0;
  return (
    <article className={`stamp-card shape-${shape} color-${color}`}>
      <div className={`face finish-${finish}`}>
        <header>
          <div className="who">
            {card.logo_id && <Logo id={card.logo_id} />}
            <div>
              <h2>{business}</h2>
              {phrase && <p>{phrase}</p>}
            </div>
          </div>
          {asSlots && (
            <span className="count" aria-hidden="true">
              {Math.min(card.balance, total)}
              <small>/{total}</small>
            </span>
          )}
        </header>
        {asSlots ? (
          <div
            className={`slots ${total === 6 ? "by-six" : total % 4 === 0 && total <= 12 ? "by-four" : ""}`}
            role="img"
            aria-label={countText(card)}
          >
            {Array.from({ length: total }, (_, index) =>
              index < card.balance ? (
                <Seal
                  key={index}
                  design={design}
                  category={category}
                  logo={card.logo_id}
                  className={isNew(index) ? "on ignite" : "on"}
                />
              ) : (
                <Cell key={index} shape={shape} className={index === total - 1 ? "gift" : ""}>
                  {index === total - 1 ? <Icon name="gift" /> : index + 1}
                </Cell>
              ),
            )}
          </div>
        ) : (
          goal && (
            <>
              <p className="amount">{balanceText(card.kind, card.balance)}</p>
              <div className="meter" aria-hidden="true">
                {Array.from({ length: METER }, (_, index) => (
                  <span key={index} className={index < lit ? "on" : ""} />
                ))}
              </div>
            </>
          )
        )}
        <p className="goal">{progressText(card)}</p>
        {extra > 0 && <p>Ya llevas {extra} para tu próxima tarjeta.</p>}
      </div>
    </article>
  );
}

export function MiniCard({
  card,
  business,
  category,
  onOpen,
}: {
  card: CardData;
  business: string;
  category?: string;
  onOpen: () => void;
}) {
  const design = card.design ?? DEFAULT_DESIGN;
  return (
    <button type="button" className="mini-card" onClick={onOpen}>
      <span className={`badge color-${design.color}`}>
        {card.logo_id ? (
          <Logo id={card.logo_id} />
        ) : (
          <Seal design={design} category={category} className="on" />
        )}
      </span>
      <span>
        <strong>{business}</strong>
        <small>{countText(card)}</small>
      </span>
      <small>{shortProgress(card)}</small>
    </button>
  );
}

function Swatch({ design }: { design: CardDesign }) {
  return (
    <span className={`swatch shape-${design.shape} color-${design.color}`} aria-hidden="true">
      <span className={`face finish-${design.finish}`} />
    </span>
  );
}

const PARTS = [
  ["shape", "Forma"],
  ["color", "Color"],
  ["finish", "Acabado"],
  ["icon", "Iconos"],
  ["brand", "Logo y frase"],
] as const;

export function DesignPicker({
  value,
  category,
  logo,
  onChange,
  children,
}: {
  value: CardDesign;
  category?: string;
  logo: string | null;
  onChange: (value: CardDesign) => void;
  children: ReactNode;
}) {
  const [part, setPart] = useState<string>("shape");
  const parts = [
    { key: "shape", label: "Forma", options: SHAPES },
    { key: "color", label: "Color", options: COLORS },
    { key: "finish", label: "Acabado", options: FINISHES },
  ] as const;
  return (
    <>
      <Tabs pills label="Qué cambiar" value={part} onChange={setPart} options={PARTS} />
      {parts
        .filter(({ key }) => key === part)
        .map(({ key, label, options }) => (
          <fieldset key={key} className="choices visual">
            <legend className="legend">{label}</legend>
            <div className="options">
              {options.map((option) => {
                const next = { ...value, [key]: option.value } as CardDesign;
                return (
                  <label key={option.value}>
                    <input
                      type="radio"
                      name={key}
                      value={option.value}
                      checked={value[key] === option.value}
                      onChange={() => onChange(next)}
                    />
                    <Swatch design={next} />
                    <span>{option.text}</span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        ))}
      {part === "icon" && (
        <fieldset className="choices icons">
          <legend className="legend">Icono de los sellos</legend>
          <div className="options">
            {ICONS.filter((item) => item.value !== "logo" || logo).map((item) => (
              <label key={item.value}>
                <input
                  type="radio"
                  name="icon"
                  value={item.value}
                  checked={value.icon === item.value}
                  onChange={() => onChange({ ...value, icon: item.value })}
                />
                {item.value === "logo" && logo ? (
                  <Logo id={logo} />
                ) : (
                  <Icon name={iconOf({ ...value, icon: item.value }, category)} />
                )}
                <span>{item.text}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {part === "brand" && (
        <>
          {children}
          <Field
            label="Frase de tu tarjeta"
            hint="Opcional. Sale debajo del nombre de tu negocio."
            placeholder="El mejor café del barrio"
            maxLength={MAX_PHRASE}
            value={value.phrase}
            onChange={(event) => onChange({ ...value, phrase: event.target.value })}
          />
        </>
      )}
    </>
  );
}
