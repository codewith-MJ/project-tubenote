"use client";

import { createContext, useContext } from "react";

import { useLibrary } from "@/lib/hooks/use-library";

type LibraryContextValue = ReturnType<typeof useLibrary>;

const LibraryContext = createContext<LibraryContextValue | null>(null);

export function LibraryProvider({ children }: { children: React.ReactNode }) {
  const value = useLibrary();
  return (
    <LibraryContext.Provider value={value}>{children}</LibraryContext.Provider>
  );
}

export function useLibraryContext(): LibraryContextValue {
  const ctx = useContext(LibraryContext);
  if (!ctx) {
    throw new Error("useLibraryContext는 LibraryProvider 안에서만 사용 가능");
  }
  return ctx;
}
