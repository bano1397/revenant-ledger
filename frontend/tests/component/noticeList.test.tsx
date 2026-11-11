import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { Notice } from "../../src/api/schemas";
import { AppShell } from "../../src/components/AppShell";
import { renderErrorText } from "../../src/i18n/errorCatalog";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider, useNotices } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { fixtures } from "../mock-backend/fixtures";

function renderShell() {
  let push: ((n: Notice) => string) | undefined;
  function Probe() {
    push = useNotices().push;
    return <h1>Screen</h1>;
  }
  render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter>
              <AppShell>
                <Probe />
              </AppShell>
            </MemoryRouter>
          </NoticeProvider>
        </OnlineProvider>
      </DemoProvider>
    </LanguageProvider>,
  );
  return (n: Notice) => act(() => void push?.(n));
}

describe("notice list in the app shell", () => {
  it("is always mounted before the main region and shows each notice until it is dismissed", async () => {
    const user = userEvent.setup();
    const push = renderShell();
    const list = screen.getByTestId("notice-list");
    expect(list).toBeEmptyDOMElement();
    expect(list.compareDocumentPosition(screen.getByRole("main")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    const notice = fixtures.notices.CORRECTION_LOG_FAILED;
    push(notice);
    push(notice);
    const banners = within(list).getAllByRole("status");
    expect(banners).toHaveLength(2);
    expect(banners[0]).toHaveTextContent(renderErrorText(notice.code, "en", {}));

    await user.click(within(list).getAllByRole("button")[0]);
    expect(within(list).getAllByRole("status")).toHaveLength(1);
    await user.click(within(list).getByRole("button"));
    expect(screen.getByTestId("notice-list")).toBeEmptyDOMElement();
  });
});
