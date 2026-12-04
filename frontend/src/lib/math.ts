import katex from "katex";

/** True when text contains ordinary English prose (e.g. "Given ... find the value of ..."). */
export function hasProseWords(input: string): boolean {
  const words = input.match(/\b[A-Za-z]{4,}\b/g) ?? [];
  const mathWords = new Set([
    "sqrt", "theta", "cosec", "frac", "left", "right", "times", "cdot", "circ", "text", "boxed",
    "therefore", "perp", "base",
  ]);
  return words.some((word) => !mathWords.has(word.toLowerCase()));
}

/**
 * Convert Redpen's plain-text notebook grammar into KaTeX-ready LaTeX.
 * Display only: mathematical parsing and verification happen solely in SymPy.
 */
export function plainToLatex(input: string): string {
  let text = input.trim();
  if (!text) return "";

  // Normalise unicode math characters before formatting.
  text = text
    .replace(/^\s*∴\s*/, "\\therefore\\; ")
    .replace(/\s*\/\/\s*$/, "")
    .replace(/²/g, "^2")
    .replace(/³/g, "^3")
    .replace(/−/g, "-")
    .replace(/[×·∙]/g, " \\cdot ")
    .replace(/÷/g, " \\div ")
    .replace(/±/g, " \\pm ")
    .replace(/π/g, "\\pi ")
    .replace(/\bpi\b/gi, "\\pi ")
    .replace(/θ/g, "\\theta ")
    .replace(/\btheta\b/gi, "\\theta ")
    .replace(/[°∘]/g, "^{\\circ}")
    .replace(/\b(sin|cos|tan|sec|csc|cot)\b/gi, "\\$1")
    .replace(/\bcosec\b/gi, "\\csc")
    .replace(/\*\*/g, "^");

  // Convert sqrt(...) and √x into \sqrt{...}.
  text = text.replace(/√\s*\(([^()]+)\)/g, "\\sqrt{$1}");
  text = text.replace(/√\s*(\d+(?:\.\d+)?|[A-Za-z])/g, "\\sqrt{$1}");
  text = text.replace(/\bsqrt\s*\(([^()]+)\)/gi, "\\sqrt{$1}");

  // Wrap parenthesised or multi-char exponents: x^(2) or x^12 -> x^{2}, x^{12}.
  text = text.replace(/\^\(([^()]+)\)/g, "^{$1}");
  text = text.replace(/\^(-?\d+(?:\.\d+)?|[A-Za-z])/g, "^{$1}");

  // Render simple parenthesised or numeric fractions (including // stacked division) nicely.
  text = text.replace(/\(([^()]+)\)\s*\/{1,2}\s*\(([^()]+)\)/g, "\\frac{$1}{$2}");
  text = text.replace(/\(([^()]+)\)\s*\/{1,2}\s*(\d+|[A-Za-z])/g, "\\frac{$1}{$2}");
  text = text.replace(/(-?\d+)\s*\/\s*(\d+)/g, "\\frac{$1}{$2}");

  // Clean explicit multiplication between a number and a variable or bracket: 6*x -> 6x.
  text = text.replace(/(\d)\s*\*\s*([A-Za-z(])/g, "$1$2");
  text = text.replace(/\)\s*\*\s*\(/g, ")(");
  text = text.replace(/\*/g, " \\cdot ");

  // Format logical connectors between roots/branches cleanly in upright text.
  text = text.replace(/\b(or|and)\b/gi, "\\;\\text{$1}\\;");

  return text;
}

export function renderKatex(input: string, displayMode = false): { html: string; ok: boolean } {
  const latex = plainToLatex(input);
  if (!latex) return { html: "", ok: true };
  try {
    const html = katex.renderToString(latex, {
      displayMode,
      throwOnError: true,
      strict: "ignore",
      output: "htmlAndMathml",
    });
    return { html, ok: true };
  } catch {
    return { html: "", ok: false };
  }
}
