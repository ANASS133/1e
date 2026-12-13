import { createRoot } from "react-dom/client";
import { lazy, Suspense } from "react";
import Public from "./Public";
import "@fontsource-variable/dm-sans";
import "@fontsource-variable/source-serif-4";
import "@fontsource-variable/source-serif-4/wght-italic.css";
import "@fontsource-variable/noto-sans-arabic";
import "./style.css";

const Admin = lazy(() => import("./Admin"));
createRoot(document.getElementById("root")!).render(
  location.pathname === "/admin" ? (
    <Suspense>
      <Admin />
    </Suspense>
  ) : (
    <Public />
  ),
);
