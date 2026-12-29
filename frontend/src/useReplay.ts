import { useEffect, useRef, useState } from "react";
import * as api from "./api.ts";
import type { Frame } from "./api.ts";

const ASK = 500;
const SCREEN = 110; // an entry takes seconds, so its screens are shown slower than they were
const NOTE = 1500;
const THOUGHT = 250; // agents who practise say something about every field
const LATE = 80; // so many screens waiting are shown twice as fast

export type Shown = Extract<Frame, { lines: string[] }>;

/** Plays what the program showed during one request, while it goes on or afterwards. Another `turn` starts anew. */
export function useReplay(request: number | null, turn: number, over: boolean) {
  const [screen, setScreen] = useState<Shown | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [caughtUp, setCaughtUp] = useState(false);
  const isOver = useRef(over);
  useEffect(() => {
    isOver.current = over;
  }, [over]);

  useEffect(() => {
    if (request === null) return;
    const queue: Frame[] = [];
    let last = 0;
    let current = true;
    let timer: number | undefined;
    let asking: number | undefined;
    const begin = () => {
      setScreen(null);
      setNotes([]);
      setCaughtUp(false);
    };
    const ask = async () => {
      const wasOver = isOver.current; // read before asking, so that nothing that came later is missed
      const found = await api.screens(request, last).catch(() => null);
      if (!current) return;
      if (found) {
        queue.push(...found);
        last = found.at(-1)?.at ?? last;
        if (wasOver && last && !found.length) return play(true);
      }
      asking = window.setTimeout(() => void ask(), ASK);
    };
    let ended = false;
    const play = (end = false) => {
      ended ||= end;
      window.clearTimeout(timer);
      const next = queue.shift();
      if (!next) {
        if (ended) setCaughtUp(true);
        else timer = window.setTimeout(play, SCREEN);
        return;
      }
      if ("note" in next) setNotes((before) => [...before, next.note]);
      else setScreen(next);
      timer = window.setTimeout(
        play,
        "note" in next ? (request ? NOTE : THOUGHT) : queue.length > LATE ? SCREEN / 2 : SCREEN,
      );
    };
    begin();
    void ask();
    play();
    return () => {
      current = false;
      window.clearTimeout(timer);
      window.clearTimeout(asking);
    };
  }, [request, turn]);

  return { screen, notes, caughtUp };
}
