import { Component, type ReactNode } from "react";
import { EmptyState } from "./Feedback";

/**
 * Whether `error` says a page's code could not be loaded. After a release the build has removed the old files, so a
 * tab left open asks for chunks that are gone. Browsers word it differently; Vite adds its own for CSS.
 */
export function isStaleCode(error: unknown): boolean {
  return (
    error instanceof Error &&
    /dynamically imported module|Importing a module script failed|Unable to preload CSS/i.test(error.message)
  );
}

interface Props {
  children: ReactNode;
  /** A value that changes with the page, such as the path: a new value clears the error. */
  resetKey?: unknown;
  /** Shown for a render error, instead of the error state. */
  fallback?: ReactNode;
}

interface State {
  error: unknown;
  resetKey: unknown;
}

/**
 * The shared error boundary: a render error shows the error state with Retry; code that cannot be loaded
 * offers to reload the app.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null, resetKey: this.props.resetKey };

  static getDerivedStateFromError(error: unknown): Partial<State> {
    return { error };
  }

  static getDerivedStateFromProps(props: Props, state: State): Partial<State> | null {
    return props.resetKey === state.resetKey ? null : { error: null, resetKey: props.resetKey };
  }

  render() {
    const { error } = this.state;
    if (error === null) return this.props.children;
    if (isStaleCode(error)) {
      return (
        <EmptyState
          icon="alert"
          title="A new version is available"
          message="This page changed since the app was opened. Reload to get the new version."
          action={
            <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
              Reload to get the new version
            </button>
          }
        />
      );
    }
    if (this.props.fallback !== undefined) return this.props.fallback;
    return (
      <EmptyState
        icon="alert"
        title="Something went wrong"
        message="This part of the page could not be shown."
        action={
          <button type="button" className="btn btn-primary" onClick={() => this.setState({ error: null })}>
            Retry
          </button>
        }
      />
    );
  }
}
