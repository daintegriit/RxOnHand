import { useEffect, useState } from "react";

/** Palettes drawn from the project's design references.
 *
 *  Each redefines the same semantic tokens in theme.css, so switching is a
 *  palette swap rather than a different stylesheet. `swatch` is the colour
 *  shown in the picker — the theme's brand hue, since that is what actually
 *  changes how a screen feels. */
export const THEMES = [
  { id: "counter", label: "Counter", swatch: "#2e6f5e" },
  { id: "care", label: "Care", swatch: "#12b8b0" },
  { id: "caribbean", label: "Caribbean", swatch: "#489fb5" },
  { id: "violet", label: "Violet", swatch: "#413074" },
] as const;

export type ThemeId = (typeof THEMES)[number]["id"];

const STORAGE_KEY = "rxonhand_theme";
const DEFAULT: ThemeId = "care";

function isTheme(value: string | null): value is ThemeId {
  return THEMES.some((t) => t.id === value);
}

/** localStorage can throw in a private window or with site data blocked, and
 *  the page has to render regardless — a theme preference is a convenience,
 *  never a precondition. */
function storedTheme(): ThemeId {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return isTheme(saved) ? saved : DEFAULT;
  } catch {
    return DEFAULT;
  }
}

/** Called before React mounts so the first paint is already themed, rather
 *  than flashing the default and correcting itself. */
export function applyStoredTheme() {
  document.documentElement.dataset.theme = storedTheme();
}

export default function ThemePicker({ compact = false }: { compact?: boolean }) {
  const [theme, setTheme] = useState<ThemeId>(storedTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      // Per-viewer convenience only. Failing to persist is not worth surfacing.
    }
  }, [theme]);

  return (
    <div className="theme-picker" role="group" aria-label="Colour theme">
      {!compact && (
        <span className="muted" style={{ fontSize: 12, marginRight: 2 }}>
          Theme
        </span>
      )}
      {THEMES.map((option) => (
        <button
          key={option.id}
          className="theme-swatch"
          style={{ background: option.swatch }}
          aria-pressed={theme === option.id}
          aria-label={option.label}
          title={option.label}
          onClick={() => setTheme(option.id)}
        />
      ))}
    </div>
  );
}
