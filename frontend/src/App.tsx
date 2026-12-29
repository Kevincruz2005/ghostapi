import { useCallback, useEffect, useState } from "react";
import * as api from "./api.ts";
import { ApiView } from "./ApiView.tsx";
import { DeskView, type Program } from "./DeskView.tsx";
import { DocsView } from "./DocsView.tsx";
import { EnterView } from "./EnterView.tsx";
import { HomeView } from "./HomeView.tsx";
import { LayoutsView } from "./LayoutsView.tsx";
import type { Version } from "./old/medibill.ts";
import { placeIn } from "./place.ts";
import { useDesk } from "./useDesk.ts";
import { WaitingView } from "./WaitingView.tsx";

export function App() {
  const [{ view, part }, setPlace] = useState(() => placeIn(location.hash));
  const reading = view === "home" || view === "docs";
  const { desk, error, watch, start } = useDesk(!reading);
  const [open, setOpen] = useState<number | null>(null);
  const [program, setProgram] = useState<Program>("medibill");
  const [version, setVersion] = useState<Version>("3.1");
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState("");

  useEffect(() => {
    const change = (event: HashChangeEvent) => {
      // A link to another desk starts everything anew, and so does leaving one that did not open.
      if (api.tokenIn(location.hash) || api.tokenIn(new URL(event.oldURL).hash)) location.reload();
      const place = placeIn(location.hash);
      setPlace(place);
      if (!place.part) window.scrollTo({ top: 0, behavior: "instant" });
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  const act = useCallback(
    async (work: () => Promise<unknown>) => {
      setBusy(true);
      setRefusal("");
      try {
        await work();
      } catch (problem) {
        setRefusal(problem instanceof Error ? problem.message : "Something went wrong.");
      } finally {
        await watch();
        setBusy(false);
      }
    },
    [watch],
  );

  const show = (page: number) => {
    setOpen(page);
    location.hash = "#/desk";
  };
  const waiting =
    desk?.pages.filter((p) => p.status === "held" || p.status === "proposed" || p.status === "learning").length ?? 0;

  return (
    <>
      <a
        className="skip"
        href="#main"
        onClick={(event) => {
          event.preventDefault(); // the part after # says which view is open
          document.getElementById("main")?.focus();
        }}
      >
        Skip to content
      </a>
      <header className="top">
        <a className="name" href="#/">
          <img src="/icon.svg" alt="" width="26" height="26" /> GhostAPI
        </a>
        <nav aria-label="Main">
          <a href="#/desk" aria-current={view === "desk" ? "page" : undefined}>
            Desk
          </a>
          {!reading && (
            <>
              {desk?.way && (
                <a href="#/enter" aria-current={view === "enter" ? "page" : undefined}>
                  Enter
                </a>
              )}
              <a href="#/waiting" aria-current={view === "waiting" ? "page" : undefined}>
                Waiting{waiting > 0 && <span className="badge">{waiting}</span>}
              </a>
              <a href="#/layouts" aria-current={view === "layouts" ? "page" : undefined}>
                What it learned
              </a>
              <a href="#/api" aria-current={view === "api" ? "page" : undefined}>
                API
              </a>
            </>
          )}
          <a href="#/docs" aria-current={view === "docs" ? "page" : undefined}>
            Docs
          </a>
        </nav>
      </header>
      {!reading && (refusal || error) && (
        <p className="refusal" role="alert">
          {refusal || error}
          {refusal && (
            <button className="quiet" onClick={() => setRefusal("")}>
              Close
            </button>
          )}
        </p>
      )}
      <main id="main" tabIndex={-1}>
        {view === "home" ? (
          <HomeView />
        ) : view === "docs" ? (
          <DocsView part={part} />
        ) : !desk ? (
          <p className="loading">{error ? "Trying again in a moment." : "Setting up a desk for you."}</p>
        ) : view === "enter" ? (
          <EnterView desk={desk} act={act} busy={busy} onOpen={show} />
        ) : view === "waiting" ? (
          <WaitingView desk={desk} onOpen={show} act={act} busy={busy} />
        ) : view === "layouts" ? (
          <LayoutsView
            desk={desk}
            act={act}
            busy={busy}
            onEmpty={() => void start("empty")}
            onFurnished={() => void start("furnished")}
          />
        ) : view === "api" ? (
          <ApiView desk={desk} />
        ) : (
          <DeskView
            desk={desk}
            open={open}
            onOpen={setOpen}
            program={program}
            onProgram={setProgram}
            version={version}
            onUpdate={setVersion}
            act={act}
            watch={watch}
            busy={busy}
          />
        )}
      </main>
    </>
  );
}
