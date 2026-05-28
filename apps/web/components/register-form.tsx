"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";

export function RegisterForm() {
  const [url, setUrl] = useState<string>("");

  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    // W3에서 registerVideo 연결
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="bg-card border-border flex w-full items-center gap-2 rounded-full border p-1.5 shadow-sm"
    >
      <input
        type="url"
        name="url"
        placeholder="https://youtube.com/..."
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        className="text-foreground placeholder:text-muted-foreground flex-1 bg-transparent px-3 py-2 text-sm outline-none"
        aria-label="유튜브 URL"
      />
      <Button type="submit" disabled className="rounded-full">
        노트 만들기
      </Button>
    </form>
  );
}
