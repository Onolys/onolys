import { Button } from "@ds";
import { Link } from "react-router";
import { messageForCode } from "../../api/errors";
import type { UploadLimits } from "../../api/types";
import { ErrorCard } from "../../api/ErrorCard";
import { ROUTES } from "../../constants";

/**
 * A file that failed validation is an upload failure, not a session: the session is gone,
 * only a data-free status stub remains. The reason is the existing per-code copy.
 */
export function UploadFailedView({ code, reference, limits }: { code: string | null | undefined; reference: string; limits?: UploadLimits }) {
  const reason = messageForCode(code ?? undefined, { limits }).replace(/\.$/, "");
  return (
    <ErrorCard code={code ?? undefined} message={`Upload failed: ${reason}. Choose a different file.`} reference={reference}>
      <Button asChild>
        <Link to={ROUTES.sessionNew} data-track="upload_different">Choose a different file</Link>
      </Button>
    </ErrorCard>
  );
}
