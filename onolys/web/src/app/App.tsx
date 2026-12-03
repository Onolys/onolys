import { QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";
import { AuthProvider, type AuthService } from "@ds/auth";
import { clearJobs } from "../features/upload/uploader";
import { makeQueryClient } from "./queryClient";
import { routes } from "./routes";

/** Set up routing, query caching, and authentication, and clear upload jobs when the user signs out. */
export function App({ authService }: { authService: AuthService }) {
  const [queryClient] = useState(makeQueryClient);
  const [router] = useState(() => createBrowserRouter(routes));
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider service={authService} onSignOut={clearJobs}>
        <RouterProvider router={router} />
      </AuthProvider>
    </QueryClientProvider>
  );
}
