import { StrictMode, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import { LangProvider } from "./lang";
import { ROUTES } from "./routes";
import "./style.css";
import "./phone.css";
import "./shop.css";
import "./stage.css";
import "./pages.css";

const read = () => window.location.hash.replace(/^#\/?/, "");
const listen = (f: () => void) => {
  window.addEventListener("hashchange", f);
  return () => window.removeEventListener("hashchange", f);
};

function App() {
  const [name = "", ...args] = useSyncExternalStore(listen, read).split("/"); // Room codes, tokens and case ids need no decoding
  const Page = ROUTES[name] ?? ROUTES[""]!;
  return <Page key={name} args={args} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <LangProvider>
      <App />
    </LangProvider>
  </StrictMode>,
);
