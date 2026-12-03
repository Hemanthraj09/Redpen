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
    <span
      className={`inline-block max-w-full overflow-x-auto align-middle ${className}`}
      aria-label={value}
      dangerouslySetInnerHTML={{ __html: rendered.html }}
    />
  );
}
