import { redirect } from "next/navigation";

import { AppHeader } from "@/components/app-header";
import { AppSidebar } from "@/components/app-sidebar";
import { JobWatcherProvider } from "@/components/job-watcher-provider";
import { SidebarProvider } from "@/components/sidebar-provider";
import { Toaster } from "@/components/ui/sonner";
import { LibraryProvider } from "@/lib/hooks/library-context";
import { createClient } from "@/lib/supabase/server";

export default async function AuthedLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();

  if (!user) {
    redirect("/login");
  }

  return (
    <SidebarProvider>
      <LibraryProvider>
        <JobWatcherProvider>
          <div className="flex min-h-screen flex-col pt-14">
            <AppHeader />
            <div className="flex flex-1">
              <AppSidebar />
              <main className="flex-1">{children}</main>
            </div>
          </div>
          <Toaster position="bottom-right" />
        </JobWatcherProvider>
      </LibraryProvider>
    </SidebarProvider>
  );
}
