"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { mapApiError } from "@/lib/api/error-messages";
import { registerVideo } from "@/lib/api/videos";
import { useLibraryContext } from "@/lib/hooks/library-context";
import { useSession } from "@/lib/hooks/use-session";
import { createClient } from "@/lib/supabase/client";

export function RegisterForm() {
  const router = useRouter();
  const { session } = useSession();
  const { refetch } = useLibraryContext();
  const [url, setUrl] = useState<string>("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (isSubmitting) return;

    setIsSubmitting(true);
    setErrorMessage(null);

    const token = session?.access_token;
    if (!token) {
      setErrorMessage("다시 로그인이 필요해요.");
      setIsSubmitting(false);
      return;
    }

    try {
      const result = await registerVideo(token, url);
      if (result.status === 200 && result.body.newly_added) {
        toast.success("노트가 바로 준비됐어요", {
          description: "영상 내용을 지금 바로 물어볼 수 있어요.",
        });
      } else if (result.status === 200) {
        toast.info("이미 노트에 있는 영상이에요", {
          description: "노트에서 바로 이어서 질문할 수 있어요.",
        });
      } else {
        toast.success(
          <div className="flex flex-col gap-1">
            <p className="text-sm font-semibold leading-tight">
              영상을 분석하고 있어요
            </p>
            <p className="text-muted-foreground text-xs leading-relaxed">
              노트가 준비되면 사용 가능해요.
            </p>
          </div>,
        );
      }
      setUrl("");
      await refetch();
    } catch (err) {
      const mapped = mapApiError(err);
      setErrorMessage(mapped.message);
      if (mapped.action === "redirect-login") {
        const supabase = createClient();
        await supabase.auth.signOut();
        router.replace("/login");
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  const isDisabled = isSubmitting || url.trim().length === 0;

  return (
    <div className="w-full">
      <form
        onSubmit={handleSubmit}
        noValidate
        className="bg-card border-border flex w-full items-center gap-2 rounded-full border p-1.5 shadow-sm"
      >
        <input
          type="url"
          name="url"
          placeholder="https://youtube.com/..."
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          disabled={isSubmitting}
          className="text-foreground placeholder:text-muted-foreground flex-1 bg-transparent px-3 py-2 text-sm outline-none disabled:opacity-60"
          aria-label="유튜브 URL"
        />
        <Button type="submit" disabled={isDisabled} className="rounded-full">
          {isSubmitting ? (
            <>
              <Loader2 className="size-4 animate-spin" />
              만드는 중...
            </>
          ) : (
            "노트 만들기"
          )}
        </Button>
      </form>
      {errorMessage && (
        <p
          role="alert"
          aria-live="polite"
          className="text-destructive mt-2 px-3 text-xs"
        >
          {errorMessage}
        </p>
      )}
    </div>
  );
}
