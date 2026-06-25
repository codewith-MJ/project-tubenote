"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Menu } from "lucide-react";

import { Logo } from "@/components/logo";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useSession } from "@/lib/hooks/use-session";
import { useSidebarState } from "@/lib/hooks/use-sidebar-state";
import { createClient } from "@/lib/supabase/client";

export function AppHeader() {
  const { toggle } = useSidebarState();
  const { user } = useSession();
  const router = useRouter();

  async function handleLogout() {
    const supabase = createClient();
    await supabase.auth.signOut();
    router.replace("/login");
  }

  const email = user?.email ?? "";
  const avatarUrl =
    typeof user?.user_metadata?.avatar_url === "string"
      ? user.user_metadata.avatar_url
      : undefined;
  const initial = email ? email[0]?.toUpperCase() : "?";

  return (
    <header className="bg-background border-border fixed inset-x-0 top-0 z-50 flex h-14 items-center justify-between border-b px-3">
      <div className="flex items-center gap-2">
        <Button
          variant="ghost"
          size="icon"
          aria-label="사이드바 토글"
          onClick={toggle}
        >
          <Menu className="size-5" />
        </Button>
        <Link href="/" aria-label="TubeNote 홈" className="flex items-center">
          <Logo size="md" />
        </Link>
      </div>

      <DropdownMenu>
        <DropdownMenuTrigger
          aria-label="프로필 메뉴"
          className="rounded-full outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Avatar>
            {avatarUrl && <AvatarImage src={avatarUrl} alt="" />}
            <AvatarFallback>{initial}</AvatarFallback>
          </Avatar>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-56">
          <DropdownMenuGroup>
            <DropdownMenuLabel className="text-muted-foreground truncate text-xs font-normal">
              {email || "(이메일 없음)"}
            </DropdownMenuLabel>
          </DropdownMenuGroup>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={handleLogout}>로그아웃</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}
