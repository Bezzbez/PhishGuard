import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { ApiError } from "../lib/api";
import { App } from "./App";
import { ME, followOtherTabs, setPerson } from "./session";
import "./styles.css";

const root = document.getElementById("root");
if (!root) throw new Error("The page has no root element");

const client: QueryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: (count, error) => !(error instanceof ApiError && error.status) && count < 2 },
  },
  // When a session ends, every page should return to the sign-in form.
  queryCache: new QueryCache({ onError: (error) => signedOut(error) }),
  mutationCache: new MutationCache({
    onError: (error, _input, _result, mutation) => {
      if (mutation.options.mutationKey?.[0] !== "login") signedOut(error);
    },
  }),
});

function signedOut(error: Error) {
  if (!(error instanceof ApiError)) return;
  if (error.status === 401) setPerson(client, null);
  // An administrator has just made it a requirement.
  if (error.code === "second_step_required") void client.invalidateQueries({ queryKey: ME });
}

followOtherTabs(client);

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
