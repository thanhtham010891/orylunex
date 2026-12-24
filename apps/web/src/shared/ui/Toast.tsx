import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { describeError } from "../api/errors";
import { Icon } from "./Icon";

interface ToastAction {
  label: string;
  onClick: () => void;
}

export interface ToastOptions {
  type?: "success" | "error";
  action?: ToastAction;
  /** Milliseconds before the toast disappears; `null`: it stays until dismissed (the default for errors). */
  duration?: number | null;
  /** Takes the place of the last toast of the same group, if it still shows. */
  group?: string;
}

interface ToastItem extends Required<Pick<ToastOptions, "type">> {
  id: number;
  message: string;
  action?: ToastAction;
  group?: string;
  duration: number | null;
}

type ShowToast = (message: string, options?: ToastOptions) => void;

/** At most this many toasts at once: a burst of failures (the server gone) must not cover the page. */
export const MAX_TOASTS = 4;

const ToastContext = createContext<ShowToast>(() => {});

/** One toast. Its time starts again after the pointer or the focus leaves it, so its action can be reached. */
function ToastCard({ toast, onDismiss }: { toast: ToastItem; onDismiss: (id: number) => void }) {
  const { id, message, type, action, duration } = toast;
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const held = hovered || focused;

  useEffect(() => {
    if (held || duration === null) return;
    const timer = setTimeout(() => onDismiss(id), duration);
    return () => clearTimeout(timer);
  }, [held, id, duration, onDismiss]);

  return (
    <div
      // An error is said at once; the others wait in the polite region of the provider.
      role={type === "error" ? "alert" : undefined}
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      className={`flex max-w-[420px] animate-toast-in items-center gap-2.5 rounded-lg py-2.5 pr-2 pl-3.5 text-[13px] font-medium text-white shadow-lg ${
        type === "error" ? "bg-red-700" : "bg-zinc-900 ring-1 ring-white/10"
      }`}
    >
      <Icon name={type === "error" ? "alert" : "check"} className="size-4" />
      <span className="min-w-0 break-words">{message}</span>
      {action && (
        <button
          type="button"
          className="ml-2 cursor-pointer rounded-md px-2 py-1 font-semibold text-indigo-300 hover:bg-white/10"
          onClick={() => {
            onDismiss(id);
            action.onClick();
          }}
        >
          {action.label}
        </button>
      )}
      <button
        type="button"
        aria-label="Dismiss"
        className="ml-auto grid size-6 shrink-0 cursor-pointer place-items-center rounded-md text-white/80 hover:bg-white/10 hover:text-white"
        onClick={() => onDismiss(id)}
      >
        <Icon name="x" className="size-3.5" />
      </button>
    </div>
  );
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => setToasts((all) => all.filter((t) => t.id !== id)), []);

  const show = useCallback<ShowToast>((message, { type = "success", action, duration, group } = {}) => {
    const id = nextId.current++;
    // An error stays until it is dismissed: it says what to do next, and must not go before it is read.
    const shown = duration !== undefined ? duration : type === "error" ? null : action ? 6000 : 3000;
    setToasts((all) => {
      // The same error again (a retry failing the same way) is not stacked: the one shown says it already. Other
      // toasts are, as each may carry its own action (the undo of each item moved to the trash).
      if (type === "error" && all.some((t) => t.type === "error" && t.message === message)) return all;
      return [
        ...all.filter((t) => !group || t.group !== group),
        { id, message, type, action, group, duration: shown },
      ].slice(-MAX_TOASTS);
    });
  }, []);

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className="fixed right-6 bottom-6 z-50 max-sm:right-4 max-sm:left-4 flex flex-col gap-2">
        {toasts
          .filter((t) => t.type === "error")
          .map((t) => (
            <ToastCard key={t.id} toast={t} onDismiss={dismiss} />
          ))}
        {/* Always there: a live region must exist before what it announces. */}
        <div role="status" aria-live="polite" className="flex flex-col gap-2">
          {toasts
            .filter((t) => t.type !== "error")
            .map((t) => (
              <ToastCard key={t.id} toast={t} onDismiss={dismiss} />
            ))}
        </div>
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);

/**
 * Toasts for actions: `fail` shows the text of `describeError`, and `run`
 * awaits an action, then shows its success text or its error. `run` resolves to whether the action succeeded.
 */
export function useActionToast() {
  const toast = useToast();
  const fail = (err: unknown) => toast(describeError(err), { type: "error" });
  async function run<T>(
    action: () => Promise<T>,
    success: string | ((result: T) => string),
    options?: ToastOptions,
  ): Promise<boolean> {
    let result: T;
    try {
      result = await action();
    } catch (err) {
      fail(err);
      return false;
    }
    toast(typeof success === "string" ? success : success(result), options);
    return true;
  }
  return { toast, fail, run };
}
