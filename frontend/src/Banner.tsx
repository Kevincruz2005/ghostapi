import type { ReactNode } from "react";
import { Papers } from "./Papers.tsx";

/** The coloured top of every view. What the view is for lies on its lower edge. */
export function Banner({
  colour,
  children,
}: {
  colour: "canary" | "pink" | "mint" | "blue" | "lilac";
  children: ReactNode;
}) {
  return (
    <header className={`banner banner-${colour}`}>
      <Papers />
      <div className="banner-text">{children}</div>
    </header>
  );
}
