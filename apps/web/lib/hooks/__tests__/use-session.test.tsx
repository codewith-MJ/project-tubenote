import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useSession } from "@/lib/hooks/use-session";

type AuthChangeHandler = (event: string, session: unknown) => void;

const getSession = vi.fn();
const onAuthStateChange = vi.fn();
const unsubscribe = vi.fn();

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({
    auth: {
      getSession,
      onAuthStateChange,
    },
  }),
}));

describe("useSession", () => {
  let authChangeHandler: AuthChangeHandler | null = null;

  beforeEach(() => {
    authChangeHandler = null;
    getSession.mockReset();
    onAuthStateChange.mockReset();
    unsubscribe.mockReset();

    getSession.mockResolvedValue({ data: { session: null } });
    onAuthStateChange.mockImplementation((handler: AuthChangeHandler) => {
      authChangeHandler = handler;
      return { data: { subscription: { unsubscribe } } };
    });
  });

  it("초기 세션이 없으면 user=null, isLoading=false로 안착한다", async () => {
    const { result } = renderHook(() => useSession());

    expect(result.current.isLoading).toBe(true);

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });
    expect(result.current.user).toBeNull();
  });

  it("onAuthStateChange로 SIGNED_IN 이벤트가 오면 user를 세팅한다", async () => {
    const { result } = renderHook(() => useSession());

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    const fakeSession = {
      access_token: "tok",
      user: { id: "u-1", email: "x@example.com" },
    };

    act(() => {
      authChangeHandler?.("SIGNED_IN", fakeSession);
    });

    await waitFor(() => {
      expect(result.current.user?.id).toBe("u-1");
    });
    expect(result.current.session).toEqual(fakeSession);
  });

  it("언마운트 시 onAuthStateChange 구독을 해제한다", async () => {
    const { unmount, result } = renderHook(() => useSession());
    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });
    unmount();
    expect(unsubscribe).toHaveBeenCalled();
  });
});
