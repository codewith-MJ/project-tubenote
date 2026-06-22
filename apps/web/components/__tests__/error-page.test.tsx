import { render, screen } from "@testing-library/react";
import { SearchX } from "lucide-react";
import { describe, expect, it } from "vitest";

import { ErrorPage } from "@/components/error-page";

describe("ErrorPage", () => {
  it("제목을 렌더한다", () => {
    render(<ErrorPage title="문제가 생겼어요" />);
    expect(screen.getByText("문제가 생겼어요")).toBeInTheDocument();
  });

  it("description 을 주입하면 렌더하고, 없으면 렌더하지 않는다", () => {
    const { rerender } = render(
      <ErrorPage title="제목" description="잠시 후 다시 시도해주세요." />,
    );
    expect(
      screen.getByText("잠시 후 다시 시도해주세요."),
    ).toBeInTheDocument();

    rerender(<ErrorPage title="제목" />);
    expect(
      screen.queryByText("잠시 후 다시 시도해주세요."),
    ).not.toBeInTheDocument();
  });

  it("role=alert 영역으로 노출한다", () => {
    render(<ErrorPage title="제목" />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });

  it("children(액션 슬롯)을 렌더한다", () => {
    render(
      <ErrorPage title="제목">
        <button type="button">다시 시도</button>
      </ErrorPage>,
    );
    expect(
      screen.getByRole("button", { name: "다시 시도" }),
    ).toBeInTheDocument();
  });

  it("기본 아이콘은 AlertCircle(circle-alert) 이다", () => {
    const { container } = render(<ErrorPage title="제목" />);
    expect(container.querySelector(".lucide-circle-alert")).not.toBeNull();
  });

  it("icon 을 주입하면 그 아이콘을 렌더한다", () => {
    const { container } = render(<ErrorPage icon={SearchX} title="제목" />);
    expect(container.querySelector(".lucide-search-x")).not.toBeNull();
    expect(container.querySelector(".lucide-circle-alert")).toBeNull();
  });
});
