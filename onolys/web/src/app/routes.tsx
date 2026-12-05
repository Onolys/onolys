import { Navigate, type RouteObject } from "react-router";
import {
  AuthAction,
  ForgotPassword,
  Login,
  PublicOnly,
  RequireUnverified,
  RequireVerified,
  Signup,
  VerifyEmail,
} from "@ds/auth";
import { appHosts } from "../config";
import { ROUTES } from "../constants";
import { NewSessionChooser } from "../features/dashboard/NewSessionChooser";
import { SessionsPage } from "../features/dashboard/SessionsPage";
import { SampleReportPage } from "../features/report/SampleReportPage";
import { ReportPage } from "../features/report/ReportPage";
import { RequireAccess } from "../features/flags/RequireAccess";
import { RequireFlag } from "../features/flags/RequireFlag";
import { InterviewPage } from "../features/interview/InterviewPage";
import { NewInterviewPage } from "../features/interview/NewInterviewPage";
import { NewSessionPage } from "../features/upload/NewSessionPage";
import { SessionPage } from "../features/session/SessionPage";
import { PrivacyPolicy } from "../features/legal/PrivacyPolicy";
import { Terms } from "../features/legal/Terms";
import { Layout } from "./Layout";
import { RouteError } from "./RouteError";
import { Settings } from "../features/settings/Settings";
import { NotFound } from "./NotFound";

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    errorElement: <RouteError standalone />,
    children: [
      {
        errorElement: <RouteError />,
        children: [
          { path: ROUTES.home, element: <Navigate to={ROUTES.new} replace /> },
          {
            element: <PublicOnly />,
            children: [
              { path: ROUTES.signup, element: <Signup /> },
              { path: ROUTES.login, element: <Login /> },
              { path: ROUTES.forgotPassword, element: <ForgotPassword /> },
            ],
          },
          {
            element: <RequireUnverified />,
            children: [{ path: ROUTES.verifyEmail, element: <VerifyEmail /> }],
          },
          {
            element: <RequireVerified />,
            children: [
              {
                element: <RequireAccess />,
                children: [
                  { path: ROUTES.new, element: <NewSessionChooser /> },
                  { path: ROUTES.sessions, element: <SessionsPage /> },
                  {
                    path: ROUTES.sessionNew,
                    element: (
                      <RequireFlag flag="coding_miti">
                        <NewSessionPage />
                      </RequireFlag>
                    ),
                  },
                  {
                    path: ROUTES.interviewNew,
                    element: (
                      <RequireFlag flag="ai_interview">
                        <NewInterviewPage />
                      </RequireFlag>
                    ),
                  },
                  { path: ROUTES.interview, element: <InterviewPage /> },
                  { path: ROUTES.session, element: <SessionPage /> },
                  { path: ROUTES.report, element: <ReportPage /> },
                  { path: ROUTES.settings, element: <Settings /> },
                ],
              },
            ],
          },
          // Email action links (verify email, reset password): reachable in every auth state, so no guard.
          {
            path: ROUTES.authAction,
            element: <AuthAction allowedHosts={appHosts()} />,
          },
          { path: ROUTES.privacy, element: <PrivacyPolicy /> },
          { path: ROUTES.terms, element: <Terms /> },
          { path: ROUTES.sample, element: <SampleReportPage /> },
          { path: ROUTES.notFound, element: <NotFound /> },
        ],
      },
    ],
  },
];
