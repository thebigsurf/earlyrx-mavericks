import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { isNo, isYes, playSequence, readBackText, speechChunks, speechTag, wantsHold, yesNo } from "./speech";

describe("speech helpers", () => {
  it("maps languages to Indian speech tags", () => {
    expect(speechTag("hi")).toBe("hi-IN");
    expect(speechTag("mr")).toBe("mr-IN");
    expect(speechTag("en")).toBe("en-IN");
    expect(speechTag(undefined)).toBe("hi-IN");
  });

  it("reads an order back in the speaker's language", () => {
    const lines = [{ brand: "Dolo 650", raw_text: "dolo", qty: 10, unit: "strip" }, { brand: null, raw_text: "ors", qty: 5, unit: "sachet" }];
    expect(readBackText(lines, "hi")).toBe("Aapka order: Dolo 650, 10 patte. ors, 5 packet. Kul 2 cheezein.");
    expect(readBackText(lines, "en")).toBe("Your order: Dolo 650, 10 strips. ors, 5 sachets. 2 items in all.");
    expect(readBackText(lines, "mr")).toContain("एकूण 2 वस्तू");
  });

  it("uses the singular unit for a quantity of one", () => {
    const one = [{ brand: "Crocin Advance", raw_text: "crocin", qty: 1, unit: "box" }];
    expect(readBackText(one, "hi")).toBe("Aapka order: Crocin Advance, 1 dabba. Kul 1 cheez.");
    expect(readBackText(one, "en")).toBe("Your order: Crocin Advance, 1 box. 1 item in all.");
  });

  it("hears yes and no in Hindi, Marathi and English", () => {
    for (const y of ["haan bhej do", "हाँ", "yes", "theek hai", "हो"]) expect(isYes(y)).toBe(true);
    for (const n of ["nahi", "नहीं", "no wait", "नको"]) expect(isNo(n)).toBe(true);
    expect(isYes("line 3 hatao")).toBe(false);
    for (const n of ["नाही हो", "don't send", "nako", "थांबा", "abhi nahi"]) {
      expect(isNo(n)).toBe(true);
      expect(isYes(n)).toBe(false);
    }
    for (const notYes of ["aur Crocin bhi bhej do", "हाँ, लेकिन एक और चीज़ होगी", "Dolo 650 das patta"]) expect(isYes(notYes)).toBe(false);
    for (const y of ["haan bhej do ji", "हो पाठवा", "ok send it", "bilkul"]) expect(isYes(y)).toBe(y !== "bilkul");
  });

  it("hears 'abhi bhejo' as a yes and 'ruko' or 'baad mein' as a hold, not a no that drops the order", () => {
    for (const y of ["haan abhi bhejo", "abhi bhejo", "haan turant bhej do", "हाँ अभी भेजो"]) expect(yesNo(y)).toBe("yes");
    for (const y of ["होय", "hoy", "हो"]) expect(yesNo(y)).toBe("yes"); // a Marathi yes, as the mr-IN recogniser writes it
    // English words said in Hindi mode come back in Devanagari.
    for (const y of ["ओके", "यस", "यस कर दो", "सेंड करो"]) expect(yesNo(y)).toBe("yes");
    for (const n of ["नो", "कैंसल", "स्टॉप"]) expect(yesNo(n)).toBe("no");
    for (const h of ["ruko", "ruko ek minute", "wait", "baad mein bhejna", "abhi mat bhejo", "abhi nahi", "थांबा", "रुको"]) {
      expect(yesNo(h)).toBe("no");
      expect(wantsHold(h)).toBe(true);
    }
    for (const n of ["nahi", "cancel", "galat hai", "nahi rehne do", "नहीं"]) expect(wantsHold(n)).toBe(false);
  });
});

it("a fragment of a command cannot confirm an order", () => {
  expect(yesNo("it")).toBeNull();
  expect(yesNo("it please")).toBeNull();
  expect(yesNo("send it")).toBe("yes");
});

describe("speechChunks", () => {
  const spaced = (text: string) => text.replace(/\s+/g, " ").trim();

  it("cuts an order read-back into its sentences and keeps the closing question whole", () => {
    const reply = "Aapka order: Dolo 650, 10 patte. ORS Sachet, 50 packet. Zinc Dispersible Tablet, 20 patte. Kul 3 cheezein. Bhej doon? Haan ya nahi boliye.";
    expect(speechChunks(reply)).toEqual([
      "Aapka order: Dolo 650, 10 patte.",
      "ORS Sachet, 50 packet.",
      "Zinc Dispersible Tablet, 20 patte.",
      "Kul 3 cheezein.",
      "Bhej doon? Haan ya nahi boliye.", // the same in every order: spoken by the server once, then always from its disk
    ]);
  });

  it("keeps a text under 90 characters as one chunk", () => {
    expect(speechChunks("Bhej doon? Haan ya nahi boliye.")).toEqual(["Bhej doon? Haan ya nahi boliye."]);
    expect(speechChunks("Order approve kar doon?")).toEqual(["Order approve kar doon?"]);
    expect(speechChunks("  Dolo 650,\n 10 patte.  ")).toEqual(["Dolo 650, 10 patte."]);
    const almost = "Aapka order: Dolo 650, 10 patte. ORS Sachets, 50 packet. Kul 2 cheezein. Bhej doon? Haan.";
    expect(almost).toHaveLength(89);
    expect(speechChunks(almost)).toEqual([almost]);
    expect(speechChunks(`${almost}.`)).toHaveLength(4);
    expect(speechChunks("")).toEqual([]);
    expect(speechChunks(" \n ")).toEqual([]);
  });

  it("does not cut inside a number", () => {
    const reply = "Paracetamol 2.5 ml har 6 ghante mein dena hai. ORS ka 21.8 g wala packet ek litre paani mein gholna hai. Kul 2 cheezein.";
    expect(speechChunks(reply)).toEqual([
      "Paracetamol 2.5 ml har 6 ghante mein dena hai.",
      "ORS ka 21.8 g wala packet ek litre paani mein gholna hai.",
      "Kul 2 cheezein.",
    ]);
    // A number that ends a sentence still ends it.
    expect(speechChunks("Pehle yeh wali dawai likhi hai: Dolo 650. Uske baad doosri dawai likhi hai: Crocin 500. Theek hai na?")).toEqual([
      "Pehle yeh wali dawai likhi hai: Dolo 650.",
      "Uske baad doosri dawai likhi hai: Crocin 500.",
      "Theek hai na?",
    ]);
  });

  it("does not cut after an abbreviation or a single letter", () => {
    const reply = "Dr. Rao ne Tab. Dolo 650 likhi hai, parchi No. 2 par. Vitamin B. Complex bhi usi parchi mein likha hai. Rs. 120 ka bill banega, approx. itna hi. Theek hai na ji?";
    expect(speechChunks(reply)).toEqual([
      "Dr. Rao ne Tab. Dolo 650 likhi hai, parchi No. 2 par.",
      "Vitamin B. Complex bhi usi parchi mein likha hai.",
      "Rs. 120 ka bill banega, approx. itna hi.",
      "Theek hai na ji?",
    ]);
    expect(speechChunks("डॉ. राव यांनी डोलो 650 लिहिली आहे. तुमची ऑर्डर उद्या सकाळी दुकानात पोहोचेल, काळजी करू नका. पाठवू का?")).toEqual([
      "डॉ. राव यांनी डोलो 650 लिहिली आहे.",
      "तुमची ऑर्डर उद्या सकाळी दुकानात पोहोचेल, काळजी करू नका. पाठवू का?",
    ]);
  });

  it("cuts Devanagari at the danda as well as at the full stop", () => {
    const hindi = "आपका ऑर्डर: डोलो 650, 10 पत्ते। ओआरएस, 5 पैकेट। ज़िंक की गोली, 20 पत्ते। कुल 3 चीज़ें। भेज दूँ? हाँ या नहीं बोलिए।";
    expect(speechChunks(hindi)).toEqual([
      "आपका ऑर्डर: डोलो 650, 10 पत्ते।",
      "ओआरएस, 5 पैकेट।",
      "ज़िंक की गोली, 20 पत्ते।",
      "कुल 3 चीज़ें।",
      "भेज दूँ? हाँ या नहीं बोलिए।",
    ]);
    const marathi = "तुमची ऑर्डर: डोलो 650, 10 पट्ट्या. ओआरएस सॅशे, 50 पाकिटे. झिंक डिस्पर्सिबल टॅब्लेट, 20 पट्ट्या. एकूण 3 वस्तू. पाठवू का? हो किंवा नाही म्हणा.";
    expect(speechChunks(marathi)).toEqual([
      "तुमची ऑर्डर: डोलो 650, 10 पट्ट्या.",
      "ओआरएस सॅशे, 50 पाकिटे.",
      "झिंक डिस्पर्सिबल टॅब्लेट, 20 पट्ट्या.",
      "एकूण 3 वस्तू.",
      "पाठवू का? हो किंवा नाही म्हणा.",
    ]);
  });

  it("cuts at line breaks, question marks, exclamation marks and a closing quote", () => {
    const reply = "Yeh dawai abhi stock mein nahi hai\nKya iski jagah doosri company ki chalegi? Bahut badhiya! Usne kaha “kal subah bhej do.” Theek hai, likh liya";
    expect(speechChunks(reply)).toEqual([
      "Yeh dawai abhi stock mein nahi hai",
      "Kya iski jagah doosri company ki chalegi?",
      "Bahut badhiya!",
      "Usne kaha “kal subah bhej do.”",
      "Theek hai, likh liya",
    ]);
  });

  it("joins a piece under 12 characters to the one after it, and the last one to the one before", () => {
    const reply = "Haan ji. Aapka order likh liya hai, kal subah tak pahunch jayega. Kul 1 cheez. Aur kuch chahiye to boliye. Theek hai.";
    expect(speechChunks(reply)).toEqual([
      "Haan ji. Aapka order likh liya hai, kal subah tak pahunch jayega.",
      "Kul 1 cheez.", // exactly 12 characters: it stands alone
      "Aur kuch chahiye to boliye. Theek hai.",
    ]);
    expect(speechChunks(`${"Ek. Do. ".repeat(12)}Bas.`)).toEqual(Array(7).fill("Ek. Do. Ek. Do.").slice(0, 5).concat("Ek. Do. Ek. Do. Bas."));
  });

  it("gives at most 6 chunks, the tail joined into the last", () => {
    const items = ["Dolo 650, 10 patte.", "ORS Sachet, 50 packet.", "Zinc Dispersible, 20 patte.", "Crocin Advance, 5 patte.", "Azithral 500, 3 patte.",
      "Pan 40, 15 patte.", "Becosules, 2 dabbe.", "Volini Gel, 4 tube."];
    const reply = `Aapka order: ${items.join(" ")} Kul 8 cheezein. Bhej doon? Haan ya nahi boliye.`;
    const chunks = speechChunks(reply);
    expect(chunks).toHaveLength(6);
    expect(chunks.slice(0, 5)).toEqual([`Aapka order: ${items[0]}`, ...items.slice(1, 5)]);
    expect(chunks[5]).toBe(`${items.slice(5).join(" ")} Kul 8 cheezein. Bhej doon? Haan ya nahi boliye.`);
  });

  it("gives back every word, in order, whatever the text", () => {
    const replies = [
      "Aapka order: Dolo 650, 10 patte. ORS Sachet, 50 packet. Zinc Dispersible Tablet, 20 patte. Kul 3 cheezein. Bhej doon? Haan ya nahi boliye.",
      "Your order: Dolo 650, 10 strips. ORS Sachet, 50 sachets. Zinc Dispersible Tablet, 20 strips. 3 items in all. Shall I send it? Say yes or no.",
      "Wait... kya?!  Dr. Rao ne 2.5 ml kaha tha.\n\nA. B. C. yeh sab alag alag likhna hai kya, ya ek saath?  Rs. 21.8 hi hua. OK",
      "No full stop anywhere in this reply, only commas, and it still has to come back whole, as one single chunk of text",
    ];
    for (const reply of replies) expect(speechChunks(reply).join(" ")).toBe(spaced(reply));
  });

  it("leaves the English closing question as two sentences, each the same in every order", () => {
    const reply = "Your order: Dolo 650, 10 strips. ORS Sachet, 50 sachets. Zinc Dispersible Tablet, 20 strips. 3 items in all. Shall I send it? Say yes or no.";
    expect(speechChunks(reply).slice(-3)).toEqual(["3 items in all.", "Shall I send it?", "Say yes or no."]);
  });
});

describe("playSequence", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  /** Fakes for the server, the audio element and the device voice, each finished by hand. */
  function stage(chunks: string[]) {
    const log: string[] = [];
    const asked: string[] = [];
    const answer = new Map<string, (audio: string | null) => void>();
    const finishPlay = new Map<string, (ok: boolean) => void>();
    let finishRest: (() => void) | undefined;
    let current = true;
    let inFlight = 0;
    let mostInFlight = 0;
    let playingNow = 0;
    let mostPlaying = 0;
    let finished = false;
    const run = playSequence<string>(chunks, {
      fetchChunk: (chunk) => {
        asked.push(chunk);
        mostInFlight = Math.max(mostInFlight, ++inFlight);
        return new Promise((resolve) => answer.set(chunk, (audio) => {
          inFlight -= 1;
          resolve(audio);
        }));
      },
      play: (audio) => {
        log.push(`play ${audio}`);
        mostPlaying = Math.max(mostPlaying, ++playingNow);
        return new Promise((resolve) => finishPlay.set(audio, (ok) => {
          playingNow -= 1;
          resolve(ok);
        }));
      },
      speakRest: (from) => {
        log.push(`device voice from ${from}`);
        return new Promise((resolve) => (finishRest = resolve));
      },
      isCurrent: () => current,
      abandon: () => log.push("abandon"),
      firstWaitMs: 6000,
      nextWaitMs: 4000,
    }).then(() => {
      finished = true;
    });
    const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
    return {
      log, asked, run, tick,
      /** The server answers for a chunk: audio named after it, or null for a 204 or an error. */
      answer: async (chunk: string, ok = true) => {
        answer.get(chunk)?.(ok ? chunk : null);
        await tick();
      },
      endPlay: async (chunk: string, ok = true) => {
        finishPlay.get(chunk)?.(ok);
        await tick();
      },
      endRest: async () => {
        finishRest?.();
        await tick();
      },
      interrupt: () => {
        current = false;
      },
      get inFlight() { return inFlight; },
      get mostInFlight() { return mostInFlight; },
      get mostPlaying() { return mostPlaying; },
      get finished() { return finished; },
    };
  }

  it("plays the chunks in order, one at a time, and resolves after the last", async () => {
    const s = stage(["a", "b", "c"]);
    await s.tick();
    expect(s.asked).toEqual(["a", "b"]); // the first two at once
    await s.answer("b"); // the second comes back first: it waits its turn
    expect(s.log).toEqual([]);
    expect(s.asked).toEqual(["a", "b", "c"]);
    await s.answer("a");
    expect(s.log).toEqual(["play a"]);
    await s.answer("c");
    expect(s.log).toEqual(["play a"]); // nothing overlaps the clip that is playing
    await s.endPlay("a");
    expect(s.log).toEqual(["play a", "play b"]);
    await s.endPlay("b");
    expect(s.log).toEqual(["play a", "play b", "play c"]);
    expect(s.finished).toBe(false); // the mic must not open while the last sentence is still playing
    await s.endPlay("c");
    expect(s.finished).toBe(true);
    expect(s.mostPlaying).toBe(1);
    expect(s.log).toEqual(["play a", "play b", "play c"]); // no device voice, nothing to abandon
  });

  it("never has more than 2 requests in flight, and starts the next when one finishes", async () => {
    const s = stage(["a", "b", "c", "d", "e"]);
    await s.tick();
    expect(s.asked).toEqual(["a", "b"]);
    await s.tick(3000);
    expect(s.asked).toEqual(["a", "b"]); // not on a timer: only when one comes back
    await s.answer("a");
    expect(s.asked).toEqual(["a", "b", "c"]);
    await s.answer("c");
    expect(s.asked).toEqual(["a", "b", "c", "d"]);
    await s.answer("b");
    await s.answer("d");
    expect(s.asked).toEqual(["a", "b", "c", "d", "e"]);
    await s.answer("e");
    for (const chunk of ["a", "b", "c", "d", "e"]) await s.endPlay(chunk);
    expect(s.finished).toBe(true);
    expect(s.mostInFlight).toBe(2);
    expect(s.log).toEqual(["play a", "play b", "play c", "play d", "play e"]);
  });

  it("gives the whole text to the device voice when the first chunk is not ready in time", async () => {
    const s = stage(["a", "b", "c"]);
    await s.tick(5999);
    expect(s.log).toEqual([]);
    await s.tick(1);
    expect(s.log).toEqual(["abandon", "device voice from 0"]);
    await s.answer("a"); // too late: it must not play over the device voice, and nothing more is asked for
    await s.answer("b");
    expect(s.log).toEqual(["abandon", "device voice from 0"]);
    expect(s.asked).toEqual(["a", "b"]);
    expect(s.finished).toBe(false);
    await s.endRest();
    expect(s.finished).toBe(true);
  });

  it("goes to the device voice at once, with no wait and no further request, when the server has no audio", async () => {
    const s = stage(["a", "b", "c", "d"]);
    await s.answer("a", false); // 204: no key and not warmed
    expect(s.log).toEqual(["abandon", "device voice from 0"]);
    await s.answer("b", false);
    await s.tick(10_000);
    expect(s.asked).toEqual(["a", "b"]);
    expect(s.log).toEqual(["abandon", "device voice from 0"]);
    await s.endRest();
    expect(s.finished).toBe(true);
  });

  it("gives the rest to the device voice once when a later chunk fails, after the clip before it has ended", async () => {
    const s = stage(["a", "b", "c", "d", "e"]);
    await s.answer("a");
    await s.answer("b");
    await s.answer("c", false);
    await s.answer("d");
    expect(s.asked).toEqual(["a", "b", "c", "d"]); // nothing is asked for after a failure
    expect(s.log).toEqual(["play a"]);
    await s.endPlay("a");
    expect(s.log).toEqual(["play a", "play b"]); // the clip before the failed one plays to its end
    await s.tick(10_000);
    expect(s.log).toEqual(["play a", "play b"]);
    await s.endPlay("b");
    expect(s.log).toEqual(["play a", "play b", "abandon", "device voice from 2"]);
    expect(s.finished).toBe(false);
    await s.endRest();
    expect(s.finished).toBe(true);
    expect(s.log.filter((entry) => entry.startsWith("device voice"))).toHaveLength(1); // "d" came back, and is not played
    expect(s.mostPlaying).toBe(1);
  });

  it("waits 4 seconds for a later chunk from the end of the clip before it, then gives the rest to the device voice", async () => {
    const s = stage(["a", "b", "c"]);
    await s.answer("a");
    await s.tick(20_000); // however long the first clip plays, the wait for the second has not begun
    expect(s.log).toEqual(["play a"]);
    await s.endPlay("a");
    await s.tick(3999);
    expect(s.log).toEqual(["play a"]);
    await s.tick(1);
    expect(s.log).toEqual(["play a", "abandon", "device voice from 1"]);
    await s.answer("b");
    expect(s.log).toEqual(["play a", "abandon", "device voice from 1"]);
    expect(s.asked).toEqual(["a", "b", "c"]);
    await s.endRest();
    expect(s.finished).toBe(true);
  });

  it("gives a clip that will not play, and the rest, to the device voice", async () => {
    const s = stage(["a", "b", "c"]);
    await s.answer("a");
    await s.answer("b");
    await s.answer("c");
    await s.endPlay("a");
    await s.endPlay("b", false); // the phone refused to start it
    expect(s.log).toEqual(["play a", "play b", "abandon", "device voice from 1"]);
    await s.endRest();
    expect(s.finished).toBe(true);
  });

  it("stops everything when interrupted while a clip plays", async () => {
    const s = stage(["a", "b", "c", "d"]);
    await s.answer("a");
    await s.answer("b");
    expect(s.asked).toEqual(["a", "b", "c", "d"]);
    s.interrupt(); // stopSpeaking(): the mic was tapped
    await s.endPlay("a"); // the clip was paused
    expect(s.finished).toBe(true);
    expect(s.log).toEqual(["play a", "abandon"]);
    await s.answer("c");
    await s.answer("d");
    await s.tick(10_000);
    expect(s.log).toEqual(["play a", "abandon"]); // no later sentence, no device voice
  });

  it("asks for nothing more and plays nothing when interrupted while the first chunk is fetched", async () => {
    const s = stage(["a", "b", "c", "d"]);
    await s.tick();
    s.interrupt();
    await s.answer("a", false); // the stopped request comes back empty
    expect(s.finished).toBe(true);
    await s.answer("b");
    await s.tick(10_000);
    expect(s.asked).toEqual(["a", "b"]);
    expect(s.log).toEqual(["abandon"]);
  });

  it("does not play a chunk that arrives after an interruption", async () => {
    const s = stage(["a", "b"]);
    await s.tick();
    s.interrupt();
    await s.answer("a");
    expect(s.finished).toBe(true);
    expect(s.log).toEqual(["abandon"]);
  });

  it("treats a request that throws as one with no audio", async () => {
    const said: number[] = [];
    await playSequence<string>(["a", "b"], {
      fetchChunk: () => Promise.reject(new Error("offline")),
      play: () => Promise.resolve(true),
      speakRest: (from) => {
        said.push(from);
        return Promise.resolve();
      },
      isCurrent: () => true,
      abandon: () => {},
    });
    expect(said).toEqual([0]);
  });
});
