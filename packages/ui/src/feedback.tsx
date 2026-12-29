"use client";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Button, Sheet } from "./components";

interface Question {
  title: string;
  detail?: string;
  action: string;
  danger?: boolean;
}

interface Value {
  ask: (question: Question) => Promise<boolean>;
  tell: (text: string) => void;
}

const Context = createContext<Value | null>(null);

export function useFeedback(): Value {
  const value = useContext(Context);
  if (!value) throw new Error("FeedbackProvider");
  return value;
}

function Toast({ text, onDone }: { text: string; onDone: () => void }) {
  const [held, setHeld] = useState(false);
  useEffect(() => {
    if (held) return;
    const timer = setTimeout(onDone, 8000);
    return () => clearTimeout(timer);
  }, [held, onDone]);
  return (
    <div
      className="toast"
      onPointerEnter={() => setHeld(true)}
      onPointerLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={() => setHeld(false)}
    >
      <span>{text}</span>
      <Button tone="text" onClick={onDone}>
        Entendido
      </Button>
    </div>
  );
}

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [question, setQuestion] = useState<Question | null>(null);
  const [toast, setToast] = useState<{ id: number; text: string } | null>(null);
  const answer = useRef<((value: boolean) => void) | null>(null);
  const settle = useCallback((value: boolean) => {
    answer.current?.(value);
    answer.current = null;
    setQuestion(null);
  }, []);
  const ask = useCallback((next: Question) => {
    answer.current?.(false);
    setQuestion(next);
    return new Promise<boolean>((resolve) => {
      answer.current = resolve;
    });
  }, []);
  const tell = useCallback(
    (text: string) => setToast((last) => ({ id: (last?.id ?? 0) + 1, text })),
    [],
  );
  const hide = useCallback(() => setToast(null), []);
  const value = useMemo(() => ({ ask, tell }), [ask, tell]);
  return (
    <Context value={value}>
      {children}
      <div role="status">{toast && <Toast key={toast.id} text={toast.text} onDone={hide} />}</div>
      {question && (
        <Sheet title={question.title} closeText="Volver" onClose={() => settle(false)}>
          <div className="stack">
            {question.detail && <p>{question.detail}</p>}
            <Button tone={question.danger ? "danger" : "main"} onClick={() => settle(true)}>
              {question.action}
            </Button>
          </div>
        </Sheet>
      )}
    </Context>
  );
}
