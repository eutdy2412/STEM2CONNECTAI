import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";
import "katex/dist/katex.min.css";

function savedLanguage() {
  try {
    const saved = JSON.parse(localStorage.getItem("textbook-tutor:state:v1") ?? "null");
    return saved?.language === "en" ? "en" : "mn";
  } catch {
    return "mn";
  }
}

class AppErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false, language: savedLanguage() };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    const english = this.state.language === "en";
    return (
      <main className="fatal-error" role="alert">
        <h1>{english ? "Something broke. Reload the page to continue." : "Ямар нэг зүйл эвдэрлээ. Үргэлжлүүлэхийн тулд хуудсаа дахин ачаална уу."}</h1>
        <button type="button" className="primary-button" onClick={() => window.location.reload()}>
          {english ? "Reload" : "Дахин ачаалах"}
        </button>
      </main>
    );
  }
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <AppErrorBoundary>
      <App />
    </AppErrorBoundary>
  </React.StrictMode>,
);
