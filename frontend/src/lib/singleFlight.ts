export type SingleFlight<A extends unknown[], R> = ((...args: A) => Promise<R>) & {
  /** True while a call is running; buttons use it for `disabled` (Requirement 17.8). */
  readonly pending: boolean;
};

/**
 * Wraps an async action so that calls made while one is pending return that
 * same promise and do not run the action again (Requirement 17.8). Once it
 * settles, the next call runs the action again. Arguments of the repeated
 * calls are ignored.
 */
export function singleFlight<A extends unknown[], R>(fn: (...args: A) => Promise<R>): SingleFlight<A, R> {
  let current: Promise<R> | null = null;
  const run = (...args: A): Promise<R> => {
    if (current !== null) return current;
    let started: Promise<R>;
    try {
      started = Promise.resolve(fn(...args));
    } catch (error) {
      started = Promise.reject(error);
    }
    const flight = started.finally(() => {
      if (current === flight) current = null;
    });
    current = flight;
    return flight;
  };
  Object.defineProperty(run, "pending", { get: () => current !== null });
  return run as SingleFlight<A, R>;
}
