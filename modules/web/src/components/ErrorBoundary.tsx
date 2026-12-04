import { Component, type ErrorInfo, type ReactNode } from "react";
import { FormattedMessage } from "react-intl";

type State = { failed: boolean };

/** Last line of defence: a render error shows a message and a reload button, not a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("render error", error, info.componentStack);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="page" role="alert">
        <h1>
          <FormattedMessage id="error.boundary.title" />
        </h1>
        <p>
          <FormattedMessage id="error.boundary.body" />
        </p>
        <button type="button" className="primary" onClick={() => window.location.reload()}>
          <FormattedMessage id="error.boundary.reload" />
        </button>
      </main>
    );
  }
}
