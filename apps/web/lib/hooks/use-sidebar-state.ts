"use client";

import { createContext, useContext } from "react";

export type SidebarState = {
  isOpen: boolean;
  isMobile: boolean;
  toggle: () => void;
  open: () => void;
  close: () => void;
};

export const SidebarContext = createContext<SidebarState | null>(null);

export function useSidebarState(): SidebarState {
  const ctx = useContext(SidebarContext);
  if (!ctx) {
    throw new Error("useSidebarState must be used within <SidebarProvider>");
  }
  return ctx;
}
