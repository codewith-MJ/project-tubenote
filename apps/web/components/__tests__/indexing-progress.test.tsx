import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { IndexingProgress } from "@/components/indexing-progress";

describe("IndexingProgress", () => {
  it("알려진 stage는 한국어 라벨로 표시", () => {
    render(
      <IndexingProgress stage="transcript_fetch" stageIndex={1} totalStages={7} />,
    );
    expect(screen.getByText("자막을 가져오고 있어요")).toBeInTheDocument();
  });

  it("미지의 stage는 폴백 라벨로 표시", () => {
    render(<IndexingProgress stage="unknown_stage" stageIndex={3} totalStages={7} />);
    expect(screen.getByText("준비 중이에요")).toBeInTheDocument();
  });

  it("진행 바는 progressbar role과 valuenow/valuemax 보유", () => {
    render(<IndexingProgress stage="chunking" stageIndex={3} totalStages={7} />);
    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuenow", "3");
    expect(bar).toHaveAttribute("aria-valuemax", "7");
    expect(bar).toHaveAttribute("aria-valuemin", "0");
  });

  it("채움 폭은 stageIndex/totalStages 비율(%)", () => {
    render(<IndexingProgress stage="chunking" stageIndex={3} totalStages={6} />);
    const bar = screen.getByRole("progressbar");
    const fill = bar.querySelector("[data-progress-fill]") as HTMLElement;
    expect(fill).toHaveStyle({ width: "50%" });
  });

  it("pending(stageIndex 0)은 폭 0% + 폴백 라벨", () => {
    render(<IndexingProgress stage="pending" stageIndex={0} totalStages={7} />);
    expect(screen.getByText("준비 중이에요")).toBeInTheDocument();
    const bar = screen.getByRole("progressbar");
    const fill = bar.querySelector("[data-progress-fill]") as HTMLElement;
    expect(fill).toHaveStyle({ width: "0%" });
  });

  it("분모(총 단계 수) 숫자를 화면 텍스트로 노출하지 않음", () => {
    render(<IndexingProgress stage="chunking" stageIndex={3} totalStages={7} />);
    expect(screen.queryByText(/7/)).not.toBeInTheDocument();
    expect(screen.queryByText(/3\s*\/\s*7/)).not.toBeInTheDocument();
  });
});
