// A theme's picture: the theme on a living room, with the house front in its corner (``inset``), or either one on its
// own. It shows the path-traced picture made ahead of time (public/3d/themes, see themePictures.ts), loaded lazily;
// where that is missing it draws the theme live, and where that cannot be done either (no WebGL) it shows the theme's
// swatches, so a card is never empty.

import { useEffect, useState } from "react";
import { cx } from "../../../components/ui";
import { THEME_BY_ID } from "../design/catalog";
import { Swatch } from "./Swatches";
import { livePicture, type PictureKind, pictureUrl } from "./themePictures";

/** One picture: the pre-rendered one, else live, else none. */
function usePicture(themeId: string, kind: PictureKind) {
  const [src, setSrc] = useState<string>(() => pictureUrl(themeId, kind));
  const [none, setNone] = useState(false);
  useEffect(() => { setSrc(pictureUrl(themeId, kind)); setNone(false); }, [themeId, kind]);
  const failed = () => {
    if (src !== pictureUrl(themeId, kind)) { setNone(true); return; }
    livePicture(themeId, kind).then((url) => { if (url) setSrc(url); else setNone(true); });
  };
  return { src, none, failed };
}

export function ThemePicture({ themeId, name, kind = "room", inset = true, className, rounded = false }: {
  themeId: string;
  name: string;
  kind?: PictureKind;
  /** the house front small in the corner of the room */
  inset?: boolean;
  className?: string;
  rounded?: boolean;
}) {
  const main = usePicture(themeId, kind);
  const front = usePicture(themeId, "front");
  const [loaded, setLoaded] = useState(false);
  const theme = THEME_BY_ID.get(themeId);
  const words = kind === "room" ? "a living room" : "the house front";
  return (
    <div className={cx("relative w-full overflow-hidden bg-sunken", rounded && "rounded-lg", className)} style={{ aspectRatio: "8 / 5" }}>
      {main.none ? (
        // no picture at all: the theme's finishes as a mosaic
        <div className="grid h-full w-full grid-cols-3 grid-rows-2" role="img" aria-label={`${name}: its finishes`}>
          {(theme?.swatch ?? []).slice(0, 6).map((s, i) => <Swatch key={i} id={s} size="sm" className="!h-full !w-full !rounded-none" />)}
        </div>
      ) : (
        <>
          {!loaded && <div className="absolute inset-0 animate-pulse bg-gradient-to-br from-sunken to-line/60" aria-hidden />}
          <img src={main.src} alt={`${name}: ${words} in this theme`} loading="lazy" decoding="async"
            onLoad={() => setLoaded(true)} onError={main.failed}
            className={cx("h-full w-full object-cover transition duration-500 group-hover:scale-[1.03]", loaded ? "opacity-100" : "opacity-0")} />
        </>
      )}
      {inset && kind === "room" && !front.none && !main.none && (
        <img src={front.src} alt={`${name}: the house front in this theme`} loading="lazy" decoding="async" onError={front.failed}
          className="absolute bottom-1.5 right-1.5 aspect-[8/5] w-[36%] rounded-md border-2 border-white object-cover shadow-md" />
      )}
    </div>
  );
}
