import { fireEvent, render, screen } from "@testing-library/react";
import { App } from "./App";
import { messages } from "./i18n";

describe("App", () => {
  it("renders in Arabic, right to left, by default", () => {
    render(<App />);
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("نظرة عامة على القطيع");
    expect(screen.getByRole("status")).toHaveTextContent("بيانات محاكاة");
  });

  it("switches to English and flips dir to ltr", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "تغيير اللغة" }));
    expect(document.documentElement.dir).toBe("ltr");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Herd overview");
  });

  it("has the same message keys in en and ar", () => {
    expect(Object.keys(messages.ar).sort()).toEqual(Object.keys(messages.en).sort());
  });
});
