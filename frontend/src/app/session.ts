import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { forgetUploads } from "../features/batch/uploads";
import { type Me, fetchMe, logout } from "../lib/api";

export const ME = ["me"] as const;

/** Who is signed in. The backend decides every permission: this only shapes the interface. */
export function useMe() {
  return useQuery({
    queryKey: ME,
    queryFn: async ({ client }) => {
      const me = await fetchMe();
      dropOthers(client, me);
      return me;
    },
    staleTime: 5 * 60_000,
  });
}

export const personKey = (me: Me | null | undefined) => (me ? `${me.id} ${me.role}` : "");

/** Everything that was loaded belongs to one person. Nobody else on this computer may see it. */
function dropOthers(client: QueryClient, next: Me | null) {
  if (personKey(client.getQueryData<Me | null>(ME)) === personKey(next)) return;
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== ME[0] });
  client.getMutationCache().clear();
  forgetUploads();
}

/** Someone signed in, or the session ended (null). */
export function setPerson(client: QueryClient, me: Me | null) {
  dropOthers(client, me);
  client.setQueryData(ME, me);
}

const tabs = new BroadcastChannel("phishguard-session");

/** The tabs of a browser share one session, so the others must ask again who is signed in. */
export const tellOtherTabs = () => tabs.postMessage("changed");

export function followOtherTabs(client: QueryClient) {
  tabs.onmessage = () => void client.invalidateQueries({ queryKey: ME });
}

export function useSignOut() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: logout,
    // Drop everything that was loaded, so the next person on this computer cannot see it.
    onSuccess: () => {
      tellOtherTabs();
      client.clear();
      window.location.assign("/");
    },
  });
}
