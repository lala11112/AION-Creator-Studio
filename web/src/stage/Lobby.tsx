import { useEffect, useRef } from "react";
import type { Cut } from "./cut";
import { mountLobby, type LobbyApi, type LobbyHandle, type LobbyState } from "./lobbyScene";
import "./lobby.css";

/** The lobby (lobbyScene.ts runs it): the title, 별바람's studio and the guide. The app says what it knows in `state` and does
 *  what the menu asks through `api`; `cut` is the "딸깍!" overlay shared with the work screen. */
export default function Lobby({ state, api, cut }: { state: LobbyState; api: LobbyApi; cut: () => Cut | null }) {
  const host = useRef<HTMLDivElement>(null);
  const handle = useRef<LobbyHandle | null>(null);
  // The lobby is mounted once; it always calls the app's newest functions and reads its newest state.
  const latest = useRef({ state, api });
  latest.current = { state, api };
  useEffect(() => {
    const now = () => latest.current.api;
    const lobby = mountLobby(host.current!, {
      primary: () => now().primary(),
      pick: (id) => now().pick(id),
      connect: () => now().connect(),
      plain: () => now().plain(),
      simple: () => now().simple(),
      past: () => now().past(),
      settings: () => now().settings(),
      setup: () => now().setup(),
      book: () => now().book(),
      play: () => now().play(),
      shoot: (next) => now().shoot(next),
      unityOptions: () => now().unityOptions(),
      unityCreate: (ask) => now().unityCreate(ask),
      unityStop: () => now().unityStop(),
      unityFolder: () => now().unityFolder(),
    }, cut);
    handle.current = lobby;
    lobby.update(latest.current.state);
    return () => {
      handle.current = null;
      lobby.destroy();
    };
  }, [cut]);
  useEffect(() => {
    handle.current?.update(state);
  });
  return <div className="lobby-host" ref={host} />;
}
