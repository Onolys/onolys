/**
 * Live status listener: Firestore `onSnapshot` on the PHI-free
 * `session_status/{id}` doc. Firestore is initialised with a memory cache (no IndexedDB),
 * the default database and, in dev, the emulator from
 * `VITE_FIRESTORE_EMULATOR` (`host:port`). `firebase/firestore` loads lazily.
 */
import { SESSION_STATUS_COLLECTION } from "../constants";
import { normalizeStatusDoc, type SessionStatusDoc, type StatusListener } from "./statusListener";

export interface FirestoreListenerConfig {
  /** `host:port` of the Firestore emulator; omit in deployed builds. */
  emulator?: string;
}

type Firestore = import("firebase/firestore").Firestore;
let dbPromise: Promise<Firestore> | null = null;

/** Initialize Firestore on first use with an in-memory cache and an optional emulator connection. */
function getDb(config: FirestoreListenerConfig): Promise<Firestore> {
  dbPromise ??= (async () => {
    const [{ getApp }, fs] = await Promise.all([import("firebase/app"), import("firebase/firestore")]);
    const db = fs.initializeFirestore(getApp(), { localCache: fs.memoryLocalCache() });
    if (config.emulator) {
      const [host, port] = config.emulator.split(":");
      fs.connectFirestoreEmulator(db, host, Number(port));
    }
    return db;
  })();
  dbPromise.catch(() => {
    dbPromise = null; // allow a retry on the next subscribe
  });
  return dbPromise;
}

/** Watch the session status document and normalize each snapshot for the session page. */
export function createFirestoreStatusListener(config: FirestoreListenerConfig = {}): StatusListener {
  return {
    subscribe(sessionId, onStatus, onError) {
      let cancelled = false;
      let off: (() => void) | undefined;
      void (async () => {
        try {
          const db = await getDb(config);
          if (cancelled) return;
          const { doc, onSnapshot } = await import("firebase/firestore");
          if (cancelled) return;
          off = onSnapshot(
            doc(db, SESSION_STATUS_COLLECTION, sessionId),
            (snap) => {
              let status: SessionStatusDoc | null;
              try {
                status = snap.exists() ? normalizeStatusDoc(snap.data()) : null;
              } catch (err) {
                onError(err instanceof Error ? err : new Error("Could not read live session status."));
                return;
              }
              onStatus(status);
            },
            (err) => onError(err),
          );
        } catch (e) {
          if (!cancelled) onError(e instanceof Error ? e : new Error(String(e)));
        }
      })();
      return () => {
        cancelled = true;
        off?.();
      };
    },
  };
}
