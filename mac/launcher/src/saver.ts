/** Debounced saving: calls within `ms` make one save. Every callback given since the last save runs
 *  after it; a later call without one does not drop them. */
export function createSaver(save: () => Promise<unknown>, saved: () => void, ms = 250): (after?: () => void) => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let pending: (() => void)[] = [];
  return (after) => {
    if (after) pending.push(after);
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const run = pending;
      pending = [];
      await save();
      saved();
      run.forEach((f) => f());
    }, ms);
  };
}
