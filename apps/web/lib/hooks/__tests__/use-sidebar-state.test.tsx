import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SidebarProvider } from "@/components/sidebar-provider";
import { useSidebarState } from "@/lib/hooks/use-sidebar-state";

const STORAGE_KEY = "tubenote.sidebar.open";

function installMemoryStorage() {
  const store = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, String(v)),
      removeItem: (k: string) => void store.delete(k),
      clear: () => store.clear(),
      key: (i: number) => Array.from(store.keys())[i] ?? null,
      get length() {
        return store.size;
      },
    },
  });
}

function setMatchMedia(matches: boolean) {
  const listeners = new Set<(e: MediaQueryListEvent) => void>();
  const mql = {
    matches,
    media: "",
    onchange: null,
    addEventListener: (_: string, cb: (e: MediaQueryListEvent) => void) =>
      listeners.add(cb),
    removeEventListener: (_: string, cb: (e: MediaQueryListEvent) => void) =>
      listeners.delete(cb),
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  } as unknown as MediaQueryList;

  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: vi.fn().mockReturnValue(mql),
  });
  return mql;
}

const wrapper = ({ children }: { children: React.ReactNode }) => (
  <SidebarProvider>{children}</SidebarProvider>
);

describe("SidebarProvider / useSidebarState", () => {
  beforeEach(() => {
    installMemoryStorage();
    setMatchMedia(false);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("desktop: 저장된 값 없으면 기본 펼침", () => {
    const { result } = renderHook(() => useSidebarState(), { wrapper });
    expect(result.current.isOpen).toBe(true);
    expect(result.current.isMobile).toBe(false);
  });

  it("desktop: localStorage false 복원", () => {
    window.localStorage.setItem(STORAGE_KEY, "false");
    const { result } = renderHook(() => useSidebarState(), { wrapper });
    expect(result.current.isOpen).toBe(false);
  });

  it("toggle 시 localStorage 저장 (desktop)", () => {
    const { result } = renderHook(() => useSidebarState(), { wrapper });
    act(() => result.current.toggle());
    expect(result.current.isOpen).toBe(false);
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("false");
    act(() => result.current.toggle());
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("true");
  });

  it("mobile: 기본 접힘 (localStorage true여도)", () => {
    window.localStorage.setItem(STORAGE_KEY, "true");
    setMatchMedia(true);
    const { result } = renderHook(() => useSidebarState(), { wrapper });
    expect(result.current.isMobile).toBe(true);
    expect(result.current.isOpen).toBe(false);
  });

  it("Provider 밖에서 호출 시 throw", () => {
    expect(() => renderHook(() => useSidebarState())).toThrow(
      /SidebarProvider/,
    );
  });
});
