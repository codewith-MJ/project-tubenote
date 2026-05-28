import { Logo } from "@/components/logo";
import { RegisterForm } from "@/components/register-form";

export default function Home() {
  return (
    <section className="mx-auto flex w-full max-w-2xl flex-col items-center gap-6 px-6 py-16 text-center">
      <Logo size="lg" />

      <div className="space-y-2">
        <h1 className="text-xl font-bold tracking-tight sm:text-2xl">
          영상으로 공부하는{" "}
          <span className="text-brand-red">가장 빠른 방법</span>
        </h1>
        <p className="text-muted-foreground text-sm">
          보지 않고도 핵심을 찾고, 검색·요약·질문할 수 있는 학습 노트를
          만들어보세요.
        </p>
      </div>

      <div className="w-full max-w-xl">
        <RegisterForm />
      </div>
    </section>
  );
}
