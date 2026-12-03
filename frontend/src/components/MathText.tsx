import { useMemo } from "react";
import { renderKatex } from "../lib/math";

interface MathTextProps {
  value: string;
  className?: string;
  displayMode?: boolean;
}

/** Render a single maths expression with KaTeX, falling back cleanly while typing. */
export function MathText({ value, className = "", displayMode = false }: MathTextProps) {
  const rendered = useMemo(() => renderKatex(value, displayMode), [value, displayMode]);

  if (!value.trim()) {
    return <span className={`font-mono text-graphite ${className}`}>—</span>;
  }

  if (!rendered.ok) {
    return <span className={`font-mono text-ink ${className}`}>{value}</span>;
  }

  return (
    <span className={`inline-block max-w-full overflow-x-auto overflow-y-hidden align-middle ${className}`}>
      {/* Horizontal padding keeps italic overhang and radical bars from triggering phantom scrollbars. */}
      <span
        className="inline-block px-1.5 py-1.5 leading-normal whitespace-nowrap"
        aria-label={value}
        dangerouslySetInnerHTML={{ __html: rendered.html }}
      />
    </span>
  );
}
