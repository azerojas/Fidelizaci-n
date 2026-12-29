"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { messageOf } from "./api";
import { mayPoll, spread } from "./pressure";

export function useLoad<T>(load: () => Promise<T>, watch: readonly unknown[] = []) {
  const key = JSON.stringify(watch);
  const [state, setState] = useState<{ key: string; data: T | null; error: string | null }>({
    key,
    data: null,
    error: null,
  });
  const latest = useRef({ load, key });
  const turn = useRef(0);
  latest.current = { load, key };
  const reload = useCallback(async () => {
    const mine = ++turn.current;
    const current = latest.current;
    try {
      const data = await current.load();
      if (mine === turn.current) setState({ key: current.key, data, error: null });
    } catch (problem) {
      if (mine === turn.current)
        setState((previous) => ({
          key: current.key,
          data: previous.key === current.key ? previous.data : null,
          error: messageOf(problem),
        }));
    }
  }, []);
  useEffect(() => {
    void reload();
  }, [reload, key]);
  const fresh = state.key === key;
  return { data: fresh ? state.data : null, error: fresh ? state.error : null, reload };
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const running = useRef(false);
  const run = useCallback(async (operation: () => Promise<unknown>): Promise<boolean> => {
    if (running.current) return false;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      await operation();
      return true;
    } catch (problem) {
      setError(messageOf(problem));
      return false;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}

export function useWide(): boolean {
  const [wide, setWide] = useState(false);
  useEffect(() => {
    const query = matchMedia("(min-width: 64rem)");
    const update = () => setWide(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return wide;
}

export function useInterval(callback: () => void, delay: number | null) {
  const latest = useRef(callback);
  latest.current = callback;
  useEffect(() => {
    if (delay === null) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") latest.current();
    }, delay);
    return () => clearInterval(timer);
  }, [delay]);
}

export function usePolling(load: () => unknown, delay: number | null) {
  const latest = useRef(load);
  latest.current = load;
  useEffect(() => {
    if (delay === null) return;
    let timer: ReturnType<typeof setTimeout>;
    let last = Date.now();
    let running = false;
    let stopped = false;
    const plan = () => {
      clearTimeout(timer);
      if (!stopped) timer = setTimeout(tick, spread(delay));
    };
    const tick = async () => {
      if (running) return;
      running = true;
      try {
        if (document.visibilityState === "visible" && mayPoll()) {
          last = Date.now();
          await latest.current();
        }
      } finally {
        running = false;
        plan();
      }
    };
    const back = () => {
      if (document.visibilityState === "visible" && Date.now() - last >= delay) void tick();
    };
    plan();
    document.addEventListener("visibilitychange", back);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", back);
    };
  }, [delay]);
}
