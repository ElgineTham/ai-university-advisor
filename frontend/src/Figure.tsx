import { Component, lazy, Suspense } from "react";
import type { ReactNode } from "react";

// Loaded on its own, after the page: the page doesn't wait for it or need it.
const Steps = lazy(() => import("./hairline/Steps"));

class Quiet extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

export default function Figure() {
  return (
    <div className="figure-box" aria-hidden="true">
      <Quiet>
        <Suspense fallback={null}>
          <Steps />
        </Suspense>
      </Quiet>
    </div>
  );
}
