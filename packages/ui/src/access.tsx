"use client";
import { useState } from "react";
import { Field, HumanCheck } from "./components";

interface Written {
  value: string;
  onChange: (value: string) => void;
}

export function CodeField({
  digits = 6,
  label = "Código",
  autoFocus,
  value,
  onChange,
}: Written & { digits?: number; label?: string; autoFocus?: boolean }) {
  return (
    <Field
      label={label}
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern={`[0-9]{${digits}}`}
      maxLength={digits}
      required
      autoFocus={autoFocus}
      value={value}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

export function NewPassword({
  label = "Crea una contraseña",
  value,
  onChange,
}: Written & { label?: string }) {
  return (
    <Field
      label={label}
      type="password"
      autoComplete="new-password"
      minLength={12}
      maxLength={128}
      required
      hint="Mínimo 12 caracteres. Una frase larga funciona bien."
      value={value}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

export function useHuman(siteKey: string) {
  const [token, setToken] = useState("");
  const [attempt, setAttempt] = useState(0);
  const renew = () => {
    setToken("");
    setAttempt((value) => value + 1);
  };
  return {
    token,
    ready: !siteKey || Boolean(token),
    renew,
    box: <HumanCheck siteKey={siteKey} attempt={attempt} onToken={setToken} />,
  };
}
