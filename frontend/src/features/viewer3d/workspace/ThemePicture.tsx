// A theme card's pictures: the theme on a room, with the house front in its corner (see themePictures.ts). Drawn
// when the card first scrolls into view; until then, and where WebGL is not available, the card shows no picture.

import { useEffect, useRef, useState } from "react";
import { PICTURE_SIZE, themePicture } from "./themePictures";

export function ThemePicture({ themeId, name }: { themeId: string; name: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(false);
  const [room, setRoom] = useState<string | null>(null);
  const [front, setFront] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") { setSeen(true); return; }
    const io = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) { setSeen(true); io.disconnect(); } }, { rootMargin: "200px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  useEffect(() => {
    if (!seen) return;
    let live = true;
    themePicture(themeId, "room").then((url) => { if (!live) return; if (url) setRoom(url); else setFailed(true); });
    themePicture(themeId, "front").then((url) => { if (live && url) setFront(url); });
    return () => { live = false; };
  }, [seen, themeId]);
  if (failed) return null;
  return (
    <div ref={box} className="relative w-full overflow-hidden bg-sunken" style={{ aspectRatio: `${PICTURE_SIZE.width} / ${PICTURE_SIZE.height}` }}>
      {room ? (
        <img src={room} alt={`${name}: a living room in this theme`} className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.03]" />
      ) : (
        <div className="h-full w-full animate-pulse bg-gradient-to-br from-sunken to-line/60" aria-hidden />
      )}
      {front && (
        <img src={front} alt={`${name}: the house front in this theme`}
          className="absolute bottom-1.5 right-1.5 w-[38%] rounded border-2 border-white object-cover shadow-md" />
      )}
    </div>
  );
}
