export interface SkeletonProps {
  /** Text announced to assistive technology, for example t("components.loading"). */
  label: string;
  /** Number of placeholder lines. */
  lines?: number;
  className?: string;
}

/**
 * Loading placeholder. The bars are decoration: hidden from assistive
 * technology, never capture input, and the lantern sweep stops under
 * Reduced_Motion (Requirements 5.11, 5.13, 5.15).
 */
export function Skeleton({ label, lines = 3, className = "" }: SkeletonProps) {
  const count = Number.isInteger(lines) && lines > 0 ? lines : 1;
  return (
    <div role="status" className={`flex flex-col gap-3 ${className}`.trim()}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: count }, (_, i) => (
        <div
          key={i}
          aria-hidden="true"
          data-decor="skeleton"
          className={`gk-decor pointer-events-none relative h-6 overflow-hidden rounded-md bg-night-700 ${
            i === count - 1 && count > 1 ? "w-2/3" : "w-full"
          }`}
        >
          <div className="absolute inset-y-0 start-0 w-full animate-gk-sweep bg-gradient-to-r from-transparent via-lantern-400/15 to-transparent motion-reduce:animate-none" />
        </div>
      ))}
    </div>
  );
}
