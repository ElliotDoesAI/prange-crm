import { useCallback, useEffect, useState } from "react";

import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { teamApi } from "@/lib/team";
import type { TeamChannel } from "@/lib/types";

export interface TeamAccess {
  /** null = still resolving; true = workspace staff (show tab); false = client (hide tab). */
  allowed: boolean | null;
  unread: number;
  refresh: () => void;
}

const POLL_MS = 20000;

export function useTeamAccess(): TeamAccess {
  const { session, orgEpoch } = useAuth();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [unread, setUnread] = useState(0);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (!session) {
        setAllowed(null);
        setUnread(0);
        return;
      }
      try {
        const channels = await teamApi.listChannels();
        if (signal?.aborted) return;
        setAllowed(true);
        // DMs are a second call; tolerate failure (still show the tab on channels alone).
        let dms: TeamChannel[] = [];
        try {
          dms = await teamApi.listDms();
        } catch {
          dms = [];
        }
        if (signal?.aborted) return;
        const total =
          channels.reduce((n, c) => n + (c.unread ?? 0), 0) +
          dms.reduce((n, c) => n + (c.unread ?? 0), 0);
        setUnread(total);
      } catch (err) {
        if (signal?.aborted) return;
        // 403 = client → definitively hide. Any other error → keep the prior decision.
        if (err instanceof ApiError && err.status === 403) {
          setAllowed(false);
          setUnread(0);
        }
      }
    },
    [session]
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const t = setInterval(() => void load(controller.signal), POLL_MS);
    return () => {
      controller.abort();
      clearInterval(t);
    };
  }, [load, orgEpoch]);

  const refresh = useCallback(() => void load(), [load]);

  return { allowed, unread, refresh };
}
