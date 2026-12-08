// Is a server speech-to-text provider set up? Decides whether to record or use the phone's recogniser.
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

export function useServerAsr(online: boolean): boolean {
  const q = useQuery({ queryKey: ["voice-status"], queryFn: api.voiceStatus, enabled: online, retry: false, staleTime: 300_000 });
  // until the answer arrives, try the server: it replies use_browser if nothing is configured
  return online && (q.data ? q.data.asr_order.some((p) => !p.client_side && p.configured) : true);
}
