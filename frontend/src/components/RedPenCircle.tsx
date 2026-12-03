import { motion, useReducedMotion } from "framer-motion";

interface RedPenCircleProps {
  /** Changing this key restarts the stroke when a new line is flagged. */
  strokeKey: string;
}

/**
 * Signature moment: a hand-drawn red-pen loop draws itself around the flagged line.
 * Uses preserveAspectRatio="none" so the loop hugs any line width cleanly.
 */
export function RedPenCircle({ strokeKey }: RedPenCircleProps) {
  const reduced = useReducedMotion();

  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 320 68"
      preserveAspectRatio="none"
      className="pointer-events-none absolute -inset-x-2 -inset-y-1.5 h-[calc(100%+12px)] w-[calc(100%+16px)] overflow-visible"
    >
      <motion.path
        key={strokeKey}
        d="M 28 11 C 95 2, 245 3, 298 13 C 318 18, 319 48, 296 57 C 240 67, 76 66, 20 55 C 2 49, 2 20, 22 12 C 36 7, 58 6, 76 6"
        fill="none"
        stroke="#D7263D"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
        initial={reduced ? { pathLength: 1, opacity: 0.95 } : { pathLength: 0, opacity: 0.35 }}
        animate={{ pathLength: 1, opacity: 0.95 }}
        transition={reduced ? { duration: 0 } : { duration: 0.72, ease: [0.22, 1, 0.36, 1] }}
      />
    </svg>
  );
}
