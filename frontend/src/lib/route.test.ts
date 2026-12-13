import { describe, expect, it } from "vitest";
import { isBackOfficeTab } from "../components/chemist/BackOfficeTabs";
import { answerSay, awaitingSay, goToTool, helpReply, orderAsked, isHelp, routeReply, routeSaid, SAY_EVENT, setAwaitingSay, TOOL_EVENT, TOOL_TAB } from "./route";

describe("routeSaid", () => {
  it("opens a tool when asked to show it", () => {
    expect(routeSaid("udhaar dikhao")).toEqual({ tool: "ledger", handoff: false });
    expect(routeSaid("udhaar ka khata kholo")).toEqual({ tool: "ledger", handoff: false });
    expect(routeSaid("उधार दिखाओ")).toEqual({ tool: "ledger", handoff: false });
    expect(routeSaid("expiry batao")).toEqual({ tool: "expiry", handoff: false });
    expect(routeSaid("refill")).toEqual({ tool: "refill", handoff: false });
    expect(routeSaid("reorder dikhao")).toEqual({ tool: "reorder", handoff: false });
  });

  it("hands a credit entry or a payment to the udhaar book", () => {
    expect(routeSaid("Rao ji ka Dolo 650 aur ORS, 120 rupaye udhaar likh do")).toEqual({ tool: "ledger", handoff: true });
    expect(routeSaid("Rao ji ne 50 de diye")).toEqual({ tool: "ledger", handoff: true });
    expect(routeSaid("Sharma ji 200 udhaar")).toEqual({ tool: "ledger", handoff: true });
  });

  it("keeps an order an order, even when it mentions credit", () => {
    expect(routeSaid("Dolo 650 das patta udhaar pe bhej do")).toBeNull();
    expect(routeSaid("Dolo 650 das patta aur ORS pachaas")).toBeNull();
    expect(routeSaid("pichli baar wala, bas Dolo 650 paanch patta")).toBeNull();
    expect(routeSaid("Azithral 500 do patta")).toBeNull();
  });

  it("says what it did in the shop's language", () => {
    expect(routeReply("hi", { tool: "ledger", handoff: false })).toBe("Udhaar khata khol diya.");
    expect(routeReply("en", { tool: "ledger", handoff: true })).toBe("Writing that in the udhaar book.");
  });
});

describe("isHelp", () => {
  it("hears greetings, mic checks and 'what can you do'", () => {
    for (const s of ["hello", "Hello, can you hear me?", "help", "what can you do", "kya kya kar sakte ho", "हेलो, सुनो", "mic check one two", "how does this work?"])
      expect(isHelp(s), s).toBe(true);
  });
  it("leaves anything with a medicine or a word it doesn't know alone", () => {
    for (const s of ["hello Dolo 650 das patta", "Zincovit", "udhaar dikhao", "", "haan bhej do"]) expect(isHelp(s), s).toBe(false);
  });
  it("answers in the language picked on the card", () => {
    expect(helpReply("en")).toMatch(/Say the medicine and how many/);
    expect(helpReply("mr")).toMatch(/औषधाचे नाव/);
  });
});

describe("tools behind tabs", () => {
  it("names the back-office tab each tool lives under, so opening a tool can open its tab", () => {
    expect(TOOL_TAB).toEqual({ ledger: "udhaar", refill: "refills", expiry: "expiry", reorder: "reorder" });
    for (const tab of Object.values(TOOL_TAB)) expect(isBackOfficeTab(tab)).toBe(true);
  });

  it("remembers the say box that waits for yes or no, and forgets only when that box stops waiting", () => {
    expect(awaitingSay()).toBeNull();
    setAwaitingSay("ledger-say", true);
    expect(awaitingSay()).toBe("ledger-say");
    setAwaitingSay("refill-say", false); // another box unmounting must not clear the one that waits
    expect(awaitingSay()).toBe("ledger-say");
    setAwaitingSay("ledger-say", false);
    expect(awaitingSay()).toBeNull();
  });

  it("gives a yes to whichever asked last when an order waits too", () => {
    orderAsked(); // the order was read back first
    setAwaitingSay("ledger-say", true); // then a credit line was read back
    expect(awaitingSay(true)).toBe("ledger-say"); // "haan" is for the udhaar book, and must not send the order
    orderAsked(); // the order is read back again after an edit
    expect(awaitingSay(true)).toBeNull(); // now "haan" sends the order
    expect(awaitingSay(false)).toBe("ledger-say"); // with no order open the box still gets it
    setAwaitingSay("ledger-say", false);
  });

  it("opens the tab, hands the words over, and passes a later yes to the same box", () => {
    const events: { type: string; detail: unknown }[] = [];
    const g = globalThis as unknown as Record<string, unknown>;
    const before = { window: g.window, document: g.document, CustomEvent: g.CustomEvent };
    g.CustomEvent = class {
      constructor(public type: string, public init: { detail: unknown }) {}
    };
    g.document = { getElementById: () => null };
    g.window = { dispatchEvent: (e: { type: string; init: { detail: unknown } }) => events.push({ type: e.type, detail: e.init.detail }), setTimeout: () => 0 };
    try {
      goToTool({ tool: "ledger", handoff: true }, "Rao ji ka 120 udhaar likh do");
      answerSay("ledger-say", "haan");
    } finally {
      Object.assign(g, before);
    }
    expect(events).toEqual([
      { type: TOOL_EVENT, detail: { tool: "ledger" } },
      { type: SAY_EVENT, detail: { id: "ledger-say", text: "Rao ji ka 120 udhaar likh do" } },
      { type: SAY_EVENT, detail: { id: "ledger-say", text: "haan" } },
    ]);
  });
});
