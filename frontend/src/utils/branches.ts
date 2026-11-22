import { useEffect, useState } from "react";

import { api, type Store } from "@/src/api";

let cache: Store[] | null = null;

/** Active official PGS branches (Sidoarjo first). Includes branches the Super Admin opened later. */
export function useOfficialBranches(): Store[] | null {
  const [list, setList] = useState<Store[] | null>(cache);
  useEffect(() => {
    api.officialStores().then((l) => { cache = l; setList(l); }).catch(() => setList((x) => x ?? []));
  }, []);
  return list;
}

/** Branch = official store other than the Sidoarjo master. */
export const isBranch = (s?: { store_id: string; official?: boolean } | null) => !!s?.official && s.store_id !== "pgs-official";
