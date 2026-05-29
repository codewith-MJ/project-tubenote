"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import {
  SidebarContext,
  type SidebarState,
} from "@/lib/hooks/use-sidebar-state";

const STORAGE_KEY = "tubenote.sidebar.open";
const MOBILE_BREAKPOINT_PX = 1024;

function readStored(): boolean | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(STORAGE_KEY);
  if (raw === "true") return true;
  if (raw === "false") return false;
  return null;
}

function persist(value: boolean): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(STORAGE_KEY, String(value));
}

export function SidebarProvider({ children }: { children: React.ReactNode }) {
  const [isOpen, setIsOpen] = useState<boolean>(true);
  const [isMobile, setIsMobile] = useState<boolean>(false);
  const [userToggledOnMobile, setUserToggledOnMobile] =
    useState<boolean>(false);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const mql = window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT_PX - 1}px)`);
    const mobile = mql.matches;
    // SSR에서 읽을 수 없는 localStorage·matchMedia를 mount 직후 1회 동기화
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setIsMobile(mobile);
    const stored = readStored();
    setIsOpen(mobile ? false : (stored ?? true));

    function onChange(e: MediaQueryListEvent) {
      setIsMobile(e.matches);
      if (e.matches) {
        if (!userToggledOnMobile) setIsOpen(false);
      } else {
        setIsOpen(readStored() ?? true);
      }
    }

    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, [userToggledOnMobile]);

  const toggle = useCallback(() => {
    setIsOpen((prev) => {
      const next = !prev;
      if (isMobile) setUserToggledOnMobile(true);
      else persist(next);
      return next;
    });
  }, [isMobile]);

  const open = useCallback(() => {
    setIsOpen(true);
    if (isMobile) setUserToggledOnMobile(true);
    else persist(true);
  }, [isMobile]);

  const close = useCallback(() => {
    setIsOpen(false);
    if (isMobile) setUserToggledOnMobile(true);
    else persist(false);
  }, [isMobile]);

  const value = useMemo<SidebarState>(
    () => ({ isOpen, isMobile, toggle, open, close }),
    [isOpen, isMobile, toggle, open, close],
  );

  return (
    <SidebarContext.Provider value={value}>{children}</SidebarContext.Provider>
  );
}
