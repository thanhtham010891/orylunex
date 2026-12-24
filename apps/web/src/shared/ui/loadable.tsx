import { type ComponentType, lazy, useState } from "react";

/** Code that is loaded on its own when it is first needed: `load` it any time before, once or more. */
export interface Code<M> {
  load: () => Promise<M>;
  /** The module, once it is here. */
  loaded: () => M | null;
}

export function code<M>(importIt: () => Promise<M>): Code<M> {
  let module: M | null = null;
  return {
    load: async () => (module ??= await importIt()),
    loaded: () => module,
  };
}

/**
 * A component of `from`. When its code is here already it is rendered directly: through `lazy` it would suspend all
 * the same, and React then shows it, and starts its requests, about 300 ms late. Chosen once for as long as it is
 * shown: changing from one to the other would mount it again, and empty its forms.
 */
export function loadable<M, P extends object = object>(from: Code<M>, pick: (module: M) => ComponentType<P>) {
  const Lazy = lazy(() => from.load().then((module) => ({ default: pick(module) })));
  return function Loadable(props: P) {
    const [Shown] = useState<ComponentType<P>>(() => {
      const module = from.loaded();
      return module ? pick(module) : (Lazy as unknown as ComponentType<P>);
    });
    return <Shown {...props} />;
  };
}

/** Starts loading `from` before it is needed. A failure shows when it is. */
export function preload(from: Code<unknown> | undefined) {
  from?.load().catch(() => undefined);
}
